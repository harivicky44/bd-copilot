import datetime
from typing import List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session, contains_eager, joinedload

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import (
    ensure_can_delete_record,
    ensure_can_update_record,
    ensure_permission,
    require_permission,
)
from backend.app.auth.roles import CRM_CREATE, CRM_DELETE
from backend.app.crm_constants import (
    OPPORTUNITY_OUTCOME_STAGES,
    OPPORTUNITY_OUTCOME_STATUSES,
    OPPORTUNITY_STAGES,
    OPPORTUNITY_STATUSES,
    SUPPORTED_CURRENCIES,
    clean_optional_text,
    is_valid_stage_transition,
    normalize_currency,
    normalize_currency_pair,
)
from backend.app.database import get_db
from backend.app.models.models import Activity, Company, Lead, Opportunity, Task, utcnow
from backend.app.schemas.schemas import (
    PaginatedResponse,
    ActivityOut,
    DeletionImpact,
    OpportunityCreate,
    OpportunityDetailOut,
    OpportunityHistoryOut,
    OpportunityOut,
    OpportunityUpdate,
    OutcomeRequest,
    StageTransitionRequest,
    TaskOut,
)
from backend.app.schemas.team import AuditEventOut
from backend.app.services.archive_service import (
    get_archived_or_404,
    require_active_company,
    require_active_lead,
    restore_fields,
)
from backend.app.services.concurrency import ensure_expected_version
from backend.app.services.pagination import (
    LEGACY_PAGE_CAP,
    is_paginated_request,
    normalize_page,
    paginated_response,
    set_pagination_headers,
    tie_breaker_order,
    set_legacy_cap_headers,
)
from backend.app.services.audit_service import (
    audit_changes,
    audit_event_dict,
    list_entity_audit_events,
    record_crm_audit,
    schema_value_snapshot,
)
from backend.app.services.opportunity_workflow import history_out_dict, record_history
from backend.app.services.provenance_service import (
    SOURCE_USER_ENTERED,
    get_provenance,
    get_provenance_many,
    set_provenance,
)
from backend.app.services.workspace_scope import (
    get_opportunity_or_404,
    scoped_query,
    validate_assignee,
    validate_opportunity_relations,
)
from backend.app.time_utils import (
    ensure_utc,
    naive_utc,
    normalize_datetime_fields,
    task_due_state,
)

router = APIRouter(prefix="/opportunities", tags=["Opportunities"])

AUDIT_OPPORTUNITY_FIELDS = (
    "opportunity_type",
    "subtype",
    "title",
    "estimated_value",
    "currency",
    "probability",
    "stage",
    "status",
    "fit_score",
    "confidence",
    "expected_close_date",
    "company_id",
    "lead_id",
    "owner_id",
)

OPPORTUNITY_SORT_FIELDS = {
    "updated_at": Opportunity.updated_at,
    "created_at": Opportunity.created_at,
    "title": Opportunity.title,
    "estimated_value": Opportunity.estimated_value,
    "expected_close_date": Opportunity.expected_close_date,
    "probability": Opportunity.probability,
    "stage": Opportunity.stage,
    "status": Opportunity.status,
    "owner_id": Opportunity.owner_id,
}


def _validate_commercial_pair(value: Optional[float], currency: Optional[str]):
    try:
        return normalize_currency_pair(value, currency)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _populate_related_names(
    opp_out: OpportunityOut,
    opp: Opportunity,
    workspace_id: int,
) -> OpportunityOut:
    opp_out.company_name = (
        opp.company.company_name
        if opp.company and opp.company.workspace_id == workspace_id
        else None
    )
    opp_out.lead_name = (
        opp.lead.full_name
        if opp.lead
        and opp.lead.workspace_id == workspace_id
        and opp.lead.deleted_at is None
        else None
    )
    opp_out.owner_name = opp.owner.name if opp.owner else None
    opp_out.created_by_name = (
        opp.created_by_user.name if opp.created_by_user else None
    )
    opp_out.outcome_by_name = opp.outcome_by.name if opp.outcome_by else None
    return opp_out


def _opportunity_out(
    opp: Opportunity,
    workspace_id: int,
    provenance: Optional[dict[str, str]] = None,
) -> OpportunityOut:
    out = OpportunityOut.model_validate(opp)
    _populate_related_names(out, opp, workspace_id)
    out.provenance = provenance or {}
    return out


def _activity_out(activity: Activity, workspace_id: int) -> ActivityOut:
    out = ActivityOut.model_validate(activity)
    out.company_name = (
        activity.company.company_name
        if activity.company and activity.company.workspace_id == workspace_id
        else None
    )
    out.lead_name = (
        activity.lead.full_name
        if activity.lead
        and activity.lead.workspace_id == workspace_id
        and activity.lead.deleted_at is None
        else None
    )
    out.opportunity_name = (
        activity.opportunity.title
        if activity.opportunity
        and activity.opportunity.workspace_id == workspace_id
        else None
    )
    return out


def _task_out(task: Task, workspace_id: int, timezone_name: str) -> TaskOut:
    out = TaskOut.model_validate(task)
    out.company_name = (
        task.company.company_name
        if task.company and task.company.workspace_id == workspace_id
        else None
    )
    out.lead_name = (
        task.lead.full_name
        if task.lead and task.lead.workspace_id == workspace_id
        else None
    )
    out.opportunity_name = (
        task.opportunity.title
        if task.opportunity and task.opportunity.workspace_id == workspace_id
        else None
    )
    out.owner_name = task.owner.name if task.owner else None
    out.created_by_name = (
        task.created_by_user.name if task.created_by_user else None
    )
    out.due_state = task_due_state(task.due_date, task.status, timezone_name)
    out.is_overdue = out.due_state == "overdue"
    return out


def _record_stage_transition(
    db: Session,
    opp: Opportunity,
    target_stage: str,
    request: Request,
    ctx: RequestContext,
    note: Optional[str] = None,
) -> bool:
    current_stage = opp.stage
    current_status = opp.status
    if target_stage == current_stage:
        return False
    if current_stage in OPPORTUNITY_OUTCOME_STAGES:
        raise HTTPException(
            status_code=422,
            detail="Closed opportunities cannot change stage. Record a new opportunity instead.",
        )
    if target_stage in OPPORTUNITY_OUTCOME_STAGES:
        raise HTTPException(
            status_code=422,
            detail="Use the outcome endpoint to record a Won or Lost outcome.",
        )
    if not is_valid_stage_transition(current_stage, target_stage):
        raise HTTPException(
            status_code=422,
            detail=(
                f"Invalid opportunity stage transition from {current_stage or 'Not recorded'} "
                f"to {target_stage}."
            ),
        )

    opp.stage = target_stage
    if opp.status in {None, "Paused"}:
        opp.status = "Active"
    record_history(
        db,
        opportunity=opp,
        event_type="stage_changed",
        actor_user_id=ctx.user.id,
        from_stage=current_stage,
        to_stage=target_stage,
        from_status=current_status,
        to_status=opp.status,
        note=note,
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="opportunity.stage_changed",
        entity_type="opportunity",
        entity_id=opp.id,
        changes={"stage": {"from": current_stage, "to": target_stage}},
        extra={"note": note} if note else None,
    )
    return True


def _record_outcome(
    db: Session,
    opp: Opportunity,
    *,
    status: str,
    outcome_reason: str,
    outcome_at: datetime.datetime,
    request: Request,
    ctx: RequestContext,
) -> bool:
    if status not in OPPORTUNITY_OUTCOME_STATUSES:
        raise HTTPException(status_code=422, detail="Outcome must be Won or Lost.")
    if opp.status in OPPORTUNITY_OUTCOME_STATUSES:
        if opp.status == status:
            return False
        raise HTTPException(
            status_code=422,
            detail="A closed opportunity cannot be changed to another outcome.",
        )

    current_stage = opp.stage
    current_status = opp.status
    opp.stage = status
    opp.status = status
    opp.outcome_at = naive_utc(outcome_at) or utcnow()
    opp.outcome_reason = clean_optional_text(outcome_reason)
    opp.outcome_by_user_id = ctx.user.id

    record_history(
        db,
        opportunity=opp,
        event_type="outcome",
        actor_user_id=ctx.user.id,
        from_stage=current_stage,
        to_stage=status,
        from_status=current_status,
        to_status=status,
        outcome_reason=opp.outcome_reason,
        occurred_at=outcome_at,
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="opportunity.won" if status == "Won" else "opportunity.lost",
        entity_type="opportunity",
        entity_id=opp.id,
        changes={
            "stage": {"from": current_stage, "to": status},
            "status": {"from": current_status, "to": status},
        },
        extra={"outcome_at": opp.outcome_at.isoformat() if opp.outcome_at else None},
    )
    return True


@router.get(
    "",
    response_model=Union[List[OpportunityOut], PaginatedResponse[OpportunityOut]],
)
def get_opportunities(
    response: Response,
    company_id: Optional[int] = Query(None),
    lead_id: Optional[int] = Query(None),
    owner_id: Optional[int] = Query(None),
    stage: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    currency: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("updated_at"),
    sort_dir: str = Query("desc"),
    page: Optional[int] = Query(None, ge=1),
    page_size: Optional[int] = Query(None, ge=1, le=100),
    archived_only: bool = Query(False),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    if archived_only:
        ensure_permission(ctx, CRM_DELETE)
        query = (
            db.query(Opportunity)
            .join(Company, Opportunity.company_id == Company.id)
            .outerjoin(Lead, Opportunity.lead_id == Lead.id)
            .filter(
                Opportunity.workspace_id == ctx.workspace.id,
                Opportunity.deleted_at.is_not(None),
            )
            .options(
                contains_eager(Opportunity.company),
                contains_eager(Opportunity.lead),
                joinedload(Opportunity.owner),
                joinedload(Opportunity.created_by_user),
                joinedload(Opportunity.outcome_by),
            )
        )
    else:
        query = (
            scoped_query(db, Opportunity, ctx)
            .join(Company, Opportunity.company_id == Company.id)
            .outerjoin(Lead, Opportunity.lead_id == Lead.id)
            .filter(
                Company.deleted_at.is_(None),
                or_(Opportunity.lead_id.is_(None), Lead.deleted_at.is_(None)),
            )
            .options(
                contains_eager(Opportunity.company),
                contains_eager(Opportunity.lead),
                joinedload(Opportunity.owner),
                joinedload(Opportunity.created_by_user),
                joinedload(Opportunity.outcome_by),
            )
        )
    if company_id:
        query = query.filter(Opportunity.company_id == company_id)
    if lead_id:
        query = query.filter(Opportunity.lead_id == lead_id)
    if owner_id is not None:
        query = query.filter(Opportunity.owner_id == owner_id)
    if stage and stage.lower() != "all":
        cleaned_stage = clean_optional_text(stage)
        if cleaned_stage not in OPPORTUNITY_STAGES:
            raise HTTPException(status_code=422, detail="Unsupported opportunity stage.")
        query = query.filter(Opportunity.stage == cleaned_stage)
    if status and status.lower() != "all":
        cleaned_status = clean_optional_text(status)
        if cleaned_status not in OPPORTUNITY_STATUSES:
            raise HTTPException(status_code=422, detail="Unsupported opportunity status.")
        query = query.filter(Opportunity.status == cleaned_status)
    if currency:
        cleaned_currency = normalize_currency(currency)
        if cleaned_currency not in SUPPORTED_CURRENCIES:
            raise HTTPException(status_code=422, detail="Unsupported currency code.")
        query = query.filter(Opportunity.currency == cleaned_currency)
    if search:
        term = f"%{search}%"
        query = query.filter(
            or_(
                Opportunity.title.ilike(term),
                Opportunity.opportunity_type.ilike(term),
                Opportunity.subtype.ilike(term),
                Company.company_name.ilike(term),
                Lead.full_name.ilike(term),
            )
        )

    sort_column = OPPORTUNITY_SORT_FIELDS.get(sort_by)
    if sort_column is None:
        raise HTTPException(status_code=422, detail="Unsupported opportunity sort field.")
    direction = sort_dir.lower()
    if direction not in {"asc", "desc"}:
        raise HTTPException(status_code=422, detail="sort_dir must be asc or desc.")
    ordering = asc(sort_column) if direction == "asc" else desc(sort_column)
    ordered_query = query.order_by(
        ordering, tie_breaker_order(Opportunity.id, direction)
    )
    paginated = is_paginated_request(page, page_size)
    if paginated:
        resolved_page, resolved_size = normalize_page(page, page_size)
        total = ordered_query.order_by(None).count()
        opps = (
            ordered_query.offset((resolved_page - 1) * resolved_size)
            .limit(resolved_size)
            .all()
        )
        set_pagination_headers(response, total, resolved_page, resolved_size)
    else:
        total = ordered_query.order_by(None).count()
        opps = ordered_query.limit(LEGACY_PAGE_CAP).all()
        set_legacy_cap_headers(response, total, len(opps))

    provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="opportunity",
        entity_ids=[opp.id for opp in opps],
    )
    results = [
        _opportunity_out(opp, ctx.workspace.id, provenance.get(opp.id, {}))
        for opp in opps
    ]
    if paginated:
        return paginated_response(results, total, resolved_page, resolved_size)
    return results


@router.get("/{opportunity_id}", response_model=OpportunityDetailOut)
def get_opportunity_detail(
    opportunity_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    opp = get_opportunity_or_404(db, ctx, opportunity_id)
    activities = (
        scoped_query(db, Activity, ctx)
        .filter(
            Activity.opportunity_id == opp.id,
            Activity.deleted_at.is_(None),
        )
        .order_by(Activity.activity_date.desc())
        .all()
    )
    tasks = (
        scoped_query(db, Task, ctx)
        .filter(Task.opportunity_id == opp.id, Task.deleted_at.is_(None))
        .order_by(Task.due_date.asc(), Task.id.asc())
        .all()
    )

    detail = OpportunityDetailOut.model_validate(opp)
    _populate_related_names(detail, opp, ctx.workspace.id)
    detail.provenance = get_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="opportunity",
        entity_id=opp.id,
    )
    detail.stage_history = [
        OpportunityHistoryOut(**history_out_dict(event))
        for event in opp.stage_history
    ]
    detail.activities = [_activity_out(activity, ctx.workspace.id) for activity in activities]
    detail.tasks = [
        _task_out(task, ctx.workspace.id, ctx.user.timezone or "UTC")
        for task in tasks
    ]
    detail.audit_events = [
        AuditEventOut(**audit_event_dict(event))
        for event in list_entity_audit_events(
            db,
            ctx.workspace.id,
            "opportunity",
            opp.id,
        )
    ]
    return detail


@router.get("/{opportunity_id}/deletion-impact", response_model=DeletionImpact)
def get_opportunity_deletion_impact(
    opportunity_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    opp = get_opportunity_or_404(db, ctx, opportunity_id)
    counts = {
        "activities": db.query(Activity)
        .filter(
            Activity.workspace_id == ctx.workspace.id,
            Activity.opportunity_id == opp.id,
            Activity.deleted_at.is_(None),
        )
        .count(),
        "tasks": db.query(Task)
        .filter(
            Task.workspace_id == ctx.workspace.id,
            Task.opportunity_id == opp.id,
            Task.deleted_at.is_(None),
        )
        .count(),
    }
    total = sum(counts.values())
    return DeletionImpact(
        record_type="opportunity",
        record_id=opp.id,
        record_name=opp.title,
        counts=counts,
        total_references=total,
        requires_confirmation=total > 0,
        soft_delete=True,
    )


@router.post("", response_model=OpportunityOut)
def create_opportunity(
    opp_in: OpportunityCreate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    company, lead = validate_opportunity_relations(
        db, ctx, opp_in.company_id, opp_in.lead_id
    )
    data = normalize_datetime_fields(
        opp_in.model_dump(),
        ("expected_close_date",),
    )
    data.pop("company_id", None)
    data.pop("lead_id", None)
    requested_owner_id = data.pop("owner_id", None)
    owner_id = validate_assignee(db, ctx, requested_owner_id)
    data["currency"] = normalize_currency(data.get("currency"))

    if data.get("status") in OPPORTUNITY_OUTCOME_STATUSES or data.get("stage") in OPPORTUNITY_OUTCOME_STAGES:
        raise HTTPException(
            status_code=422,
            detail=(
                "Create the opportunity in an active stage, then record a Won or Lost "
                "outcome through the outcome endpoint."
            ),
        )
    if data.get("stage") and data.get("stage") not in OPPORTUNITY_STAGES:
        raise HTTPException(status_code=422, detail="Unsupported opportunity stage.")
    if data.get("status") and data.get("status") not in OPPORTUNITY_STATUSES:
        raise HTTPException(status_code=422, detail="Unsupported opportunity status.")

    new_opp = Opportunity(
        **data,
        company_id=company.id,
        lead_id=lead.id if lead else None,
        workspace_id=ctx.workspace.id,
        owner_id=owner_id,
        created_by_user_id=ctx.user.id,
    )
    db.add(new_opp)
    db.flush()

    record_history(
        db,
        opportunity=new_opp,
        event_type="created",
        actor_user_id=ctx.user.id,
        to_stage=new_opp.stage,
        to_status=new_opp.status,
        note="Opportunity created.",
    )

    supplied_fields = [field for field, value in data.items() if value is not None]
    set_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="opportunity",
        entity_id=new_opp.id,
        fields=["", *supplied_fields, "owner_id"],
        source=SOURCE_USER_ENTERED,
        source_detail="Entered through the CRM opportunity form/API.",
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="opportunity.created",
        entity_type="opportunity",
        entity_id=new_opp.id,
        changes={
            "title": {"to": new_opp.title},
            "opportunity_type": {"to": new_opp.opportunity_type},
            "company_id": {"to": company.id},
            "lead_id": {"to": new_opp.lead_id},
            "owner_id": {"to": new_opp.owner_id},
            "stage": {"to": new_opp.stage},
            "status": {"to": new_opp.status},
            "estimated_value": {"to": new_opp.estimated_value},
            "currency": {"to": new_opp.currency},
            "probability": {"to": new_opp.probability},
            "expected_close_date": {"to": new_opp.expected_close_date},
        },
    )
    db.commit()
    db.refresh(new_opp)

    return _opportunity_out(
        new_opp,
        ctx.workspace.id,
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="opportunity",
            entity_id=new_opp.id,
        ),
    )


@router.put("/{opportunity_id}", response_model=OpportunityOut)
def update_opportunity(
    opportunity_id: int,
    opp_update: OpportunityUpdate,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    opp = get_opportunity_or_404(db, ctx, opportunity_id)
    ensure_can_update_record(ctx, opp)

    data = normalize_datetime_fields(
        opp_update.model_dump(exclude_unset=True),
        ("expected_close_date", "outcome_at"),
    )
    expected_version = data.pop("expected_version", None)
    if ensure_expected_version(
        opp,
        expected_version,
        entity_type="opportunity",
        changes=data,
    ):
        return _opportunity_out(
            opp,
            ctx.workspace.id,
            get_provenance(
                db,
                workspace_id=ctx.workspace.id,
                entity_type="opportunity",
                entity_id=opp.id,
            ),
        )
    if "owner_id" in data:
        data["owner_id"] = validate_assignee(db, ctx, data["owner_id"])

    stage_provided = "stage" in data
    stage_value = data.pop("stage", None)
    status_provided = "status" in data
    status_value = data.pop("status", None)
    outcome_reason = data.pop("outcome_reason", None)
    outcome_at = data.pop("outcome_at", None)

    value_changed = (
        "estimated_value" in data and data["estimated_value"] != opp.estimated_value
    )
    currency_changed = "currency" in data and data["currency"] != opp.currency
    if value_changed or currency_changed:
        merged_value = data.get("estimated_value", opp.estimated_value)
        merged_currency = (
            data.get("currency", opp.currency)
            if "currency" in data
            else opp.currency
        )
        merged_value, merged_currency = _validate_commercial_pair(
            merged_value,
            merged_currency,
        )
        if "estimated_value" in data:
            data["estimated_value"] = merged_value
        if "currency" in data:
            data["currency"] = merged_currency
    if opp.status in OPPORTUNITY_OUTCOME_STATUSES and (value_changed or currency_changed):
        raise HTTPException(
            status_code=422,
            detail="Final opportunity value and currency cannot be changed after an outcome.",
        )

    owner_before = opp.owner_id
    before = schema_value_snapshot(opp, sorted(data))
    for key, value in data.items():
        setattr(opp, key, value)
    after = schema_value_snapshot(opp, sorted(data))
    changes = audit_changes(
        before,
        after,
        redacted_fields={"description", "why_it_fits", "suggested_approach"},
    )
    if changes:
        set_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="opportunity",
            entity_id=opp.id,
            fields=["", *changes.keys()],
            source=SOURCE_USER_ENTERED,
            source_detail="Updated through the CRM opportunity form/API.",
        )
        record_crm_audit(
            db,
            request=request,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            action="opportunity.updated",
            entity_type="opportunity",
            entity_id=opp.id,
            changes={
                field: change
                for field, change in changes.items()
                if field in AUDIT_OPPORTUNITY_FIELDS
            },
        )
    if opp.owner_id != owner_before:
        record_crm_audit(
            db,
            request=request,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            action="opportunity.reassigned",
            entity_type="opportunity",
            entity_id=opp.id,
            changes={"owner_id": {"from": owner_before, "to": opp.owner_id}},
        )

    if stage_provided or status_provided:
        target_status = status_value if status_provided else opp.status
        target_stage = stage_value if stage_provided else None
        if target_status in OPPORTUNITY_OUTCOME_STATUSES or target_stage in OPPORTUNITY_OUTCOME_STAGES:
            if not outcome_reason:
                raise HTTPException(
                    status_code=422,
                    detail="An outcome reason is required for Won or Lost outcomes.",
                )
            final_status = (
                target_stage
                if target_stage in OPPORTUNITY_OUTCOME_STAGES
                else target_status
            )
            if final_status not in OPPORTUNITY_OUTCOME_STATUSES:
                raise HTTPException(
                    status_code=422,
                    detail="Outcome status must be Won or Lost.",
                )
            if (
                target_stage in OPPORTUNITY_OUTCOME_STAGES
                and status_provided
                and target_status not in OPPORTUNITY_OUTCOME_STATUSES
            ):
                raise HTTPException(
                    status_code=422,
                    detail="Won/Lost stage and status must match.",
                )
            if (
                target_status in OPPORTUNITY_OUTCOME_STATUSES
                and stage_provided
                and target_stage not in OPPORTUNITY_OUTCOME_STAGES
            ):
                raise HTTPException(
                    status_code=422,
                    detail="Won/Lost stage and status must match.",
                )
            if (
                target_stage in OPPORTUNITY_OUTCOME_STAGES
                and target_status in OPPORTUNITY_OUTCOME_STATUSES
                and target_stage != target_status
            ):
                raise HTTPException(
                    status_code=422,
                    detail="Won/Lost stage and status must match.",
                )
            outcome_date = outcome_at or utcnow()
            outcome_aware = ensure_utc(outcome_date)
            if outcome_aware is None or outcome_aware > datetime.datetime.now(
                datetime.timezone.utc
            ) + datetime.timedelta(minutes=5):
                raise HTTPException(
                    status_code=422,
                    detail="Outcome date cannot be in the future.",
                )
            _record_outcome(
                db,
                opp,
                status=final_status,
                outcome_reason=outcome_reason,
                outcome_at=outcome_aware,
                request=request,
                ctx=ctx,
            )
        else:
            if opp.status in OPPORTUNITY_OUTCOME_STATUSES:
                raise HTTPException(
                    status_code=422,
                    detail="Closed opportunities cannot be reopened through the update endpoint.",
                )
            if target_stage is not None and target_stage != opp.stage:
                _record_stage_transition(db, opp, target_stage, request, ctx)
            if status_provided and target_status is not None and target_status != opp.status:
                previous_status = opp.status
                opp.status = target_status
                record_history(
                    db,
                    opportunity=opp,
                    event_type="status_changed",
                    actor_user_id=ctx.user.id,
                    from_stage=opp.stage,
                    to_stage=opp.stage,
                    from_status=previous_status,
                    to_status=target_status,
                )
                record_crm_audit(
                    db,
                    request=request,
                    workspace_id=ctx.workspace.id,
                    actor_user_id=ctx.user.id,
                    action="opportunity.status_changed",
                    entity_type="opportunity",
                    entity_id=opp.id,
                    changes={
                        "status": {"from": previous_status, "to": target_status}
                    },
                )
    elif outcome_reason is not None or outcome_at is not None:
        raise HTTPException(
            status_code=422,
            detail="Use the outcome endpoint to record outcome details.",
        )

    db.commit()
    db.refresh(opp)
    return _opportunity_out(
        opp,
        ctx.workspace.id,
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="opportunity",
            entity_id=opp.id,
        ),
    )


@router.post("/{opportunity_id}/stage", response_model=OpportunityOut)
def transition_opportunity_stage(
    opportunity_id: int,
    transition: StageTransitionRequest,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    opp = get_opportunity_or_404(db, ctx, opportunity_id)
    ensure_can_update_record(ctx, opp)
    ensure_expected_version(
        opp,
        transition.expected_version,
        entity_type="opportunity",
    )
    _record_stage_transition(
        db,
        opp,
        transition.stage,
        request,
        ctx,
        note=transition.note,
    )
    db.commit()
    db.refresh(opp)
    return _opportunity_out(
        opp,
        ctx.workspace.id,
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="opportunity",
            entity_id=opp.id,
        ),
    )


@router.post("/{opportunity_id}/outcome", response_model=OpportunityOut)
def record_opportunity_outcome(
    opportunity_id: int,
    outcome: OutcomeRequest,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    opp = get_opportunity_or_404(db, ctx, opportunity_id)
    ensure_can_update_record(ctx, opp)
    ensure_expected_version(
        opp,
        outcome.expected_version,
        entity_type="opportunity",
    )

    outcome_aware = ensure_utc(outcome.outcome_at)
    now = datetime.datetime.now(datetime.timezone.utc)
    if outcome_aware is None:
        raise HTTPException(status_code=422, detail="Outcome date is required.")
    if outcome_aware > now + datetime.timedelta(minutes=5):
        raise HTTPException(status_code=422, detail="Outcome date cannot be in the future.")

    if outcome.final_value is not None or outcome.currency is not None:
        value, currency = _validate_commercial_pair(
            outcome.final_value,
            outcome.currency,
        )
        opp.estimated_value = value
        opp.currency = currency
        set_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="opportunity",
            entity_id=opp.id,
            fields=["estimated_value", "currency"],
            source=SOURCE_USER_ENTERED,
            source_detail="Final value entered through the opportunity outcome form/API.",
        )

    if opp.estimated_value is not None and opp.currency is None:
        # Legacy values without currency are preserved; no default is invented.
        pass

    _record_outcome(
        db,
        opp,
        status=outcome.status,
        outcome_reason=outcome.outcome_reason,
        outcome_at=outcome_aware,
        request=request,
        ctx=ctx,
    )
    db.commit()
    db.refresh(opp)
    return _opportunity_out(
        opp,
        ctx.workspace.id,
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="opportunity",
            entity_id=opp.id,
        ),
    )


@router.post("/{opportunity_id}/restore")
def restore_opportunity(
    opportunity_id: int,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_DELETE)),
    db: Session = Depends(get_db),
):
    opp = get_archived_or_404(db, Opportunity, ctx.workspace.id, opportunity_id)
    require_active_company(db, ctx.workspace.id, opp.company_id)
    require_active_lead(db, ctx.workspace.id, opp.lead_id)
    previous_deleted_at = opp.deleted_at
    restore_fields(opp, ctx.user.id)
    record_history(
        db,
        opportunity=opp,
        event_type="restored",
        actor_user_id=ctx.user.id,
        from_stage=opp.stage,
        to_stage=opp.stage,
        from_status=opp.status,
        to_status=opp.status,
        note="Opportunity restored from the archive.",
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="opportunity.restored",
        entity_type="opportunity",
        entity_id=opp.id,
        changes={"deleted_at": {"from": previous_deleted_at, "to": None}},
        extra={"soft_delete_restore": True},
    )
    db.commit()
    db.refresh(opp)
    return {
        "status": "success",
        "message": f"Opportunity {opportunity_id} restored.",
        "restored": True,
        "record": _opportunity_out(
            opp,
            ctx.workspace.id,
            get_provenance(
                db,
                workspace_id=ctx.workspace.id,
                entity_type="opportunity",
                entity_id=opp.id,
            ),
        ).model_dump(mode="json"),
    }


@router.delete("/{opportunity_id}")
def archive_opportunity(
    opportunity_id: int,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    opp = get_opportunity_or_404(db, ctx, opportunity_id)
    ensure_can_delete_record(ctx)
    opp.deleted_at = utcnow()
    opp.deleted_by_user_id = ctx.user.id
    record_history(
        db,
        opportunity=opp,
        event_type="archived",
        actor_user_id=ctx.user.id,
        from_stage=opp.stage,
        to_stage=opp.stage,
        from_status=opp.status,
        to_status=opp.status,
        note="Opportunity archived; related history retained.",
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="opportunity.deleted",
        entity_type="opportunity",
        entity_id=opp.id,
        changes={"title": {"from": opp.title, "to": None}},
        extra={"soft_delete": True},
    )
    db.commit()
    return {
        "status": "success",
        "message": f"Opportunity {opportunity_id} archived. Related history was preserved.",
        "soft_delete": True,
    }
