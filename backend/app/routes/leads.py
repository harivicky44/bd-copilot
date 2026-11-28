from typing import List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import asc, desc, func, or_
from sqlalchemy.orm import Session, contains_eager, joinedload

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import (
    ensure_can_delete_record,
    ensure_can_update_record,
    ensure_permission,
    require_permission,
)
from backend.app.auth.roles import CRM_CREATE, CRM_DELETE
from backend.app.crm_constants import LEAD_STAGES, clean_optional_text
from backend.app.database import get_db
from backend.app.models.models import Activity, Company, Lead, Opportunity, Task
from backend.app.schemas.schemas import (
    LeadSummaryOut,
    PaginatedResponse,
    ActivityOut,
    DeletionImpact,
    DuplicateCheckResponse,
    LeadCreate,
    LeadDetailOut,
    LeadOut,
    LeadUpdate,
    NoteCreate,
    OpportunityOut,
    TaskOut,
)
from backend.app.schemas.team import AuditEventOut
from backend.app.services.archive_service import (
    get_archived_or_404,
    require_active_company,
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
from backend.app.services.duplicate_service import find_lead_duplicates
from backend.app.services.lifecycle_service import (
    lead_deletion_impact,
    soft_delete_lead,
)
from backend.app.services.linkedin_url_service import (
    LinkedInUrlValidationError,
    normalize_linkedin_url,
)
from backend.app.services.provenance_service import (
    SOURCE_USER_ENTERED,
    get_provenance,
    get_provenance_many,
    set_provenance,
)
from backend.app.services.workspace_scope import (
    ensure_no_foreign_lead_children,
    get_company_or_404,
    get_lead_or_404,
    scoped_query,
    validate_assignee,
)
from backend.app.time_utils import normalize_datetime_fields

router = APIRouter(prefix="/leads", tags=["Leads & Relationships"])

AUDIT_LEAD_FIELDS = (
    "first_name",
    "last_name",
    "designation",
    "department",
    "relationship_stage",
    "priority",
    "company_id",
    "owner_id",
    "next_follow_up_at",
    "linkedin_url",
)

LEAD_SORT_FIELDS = {
    "updated_at": Lead.updated_at,
    "created_at": Lead.created_at,
    "full_name": Lead.full_name,
    "next_follow_up_at": Lead.next_follow_up_at,
    "relationship_stage": Lead.relationship_stage,
    "priority": Lead.priority,
}

STAGE_BY_KEY = {stage.casefold(): stage for stage in LEAD_STAGES}


def _canonical_stage(value: str) -> str:
    cleaned = clean_optional_text(value)
    if not cleaned:
        raise HTTPException(status_code=422, detail="Stage cannot be blank.")
    raw = cleaned.replace("_", " ").strip()
    if raw.casefold() == "follow up":
        raw = "Follow-up"
    canonical = STAGE_BY_KEY.get(raw.casefold())
    if canonical is None:
        raise HTTPException(status_code=422, detail="Unsupported lead stage.")
    return canonical


def _lead_out(
    lead: Lead,
    company: Optional[Company],
    provenance: Optional[dict[str, str]] = None,
) -> LeadOut:
    out = LeadOut.model_validate(lead)
    out.company_name = company.company_name if company else None
    out.company_code = company.company_code if company else None
    out.owner_name = lead.owner.name if lead.owner else None
    out.created_by_name = lead.created_by_user.name if lead.created_by_user else None
    out.provenance = provenance if provenance is not None else {}
    return out


def _normalize_lead_linkedin_url(value: Optional[str]) -> Optional[str]:
    try:
        return normalize_linkedin_url(value, expected_kind="lead")
    except LinkedInUrlValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"linkedin_url: {exc.message}",
        ) from exc


def _lead_duplicate_conflict(check: dict) -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={
            "message": (
                "An exact lead duplicate already exists in this workspace. "
                "Review the match or resubmit with allow_duplicate=true after confirming."
            ),
            "duplicate_check": check,
        },
    )


@router.get(
    "",
    response_model=Union[List[LeadOut], PaginatedResponse[LeadOut]],
)
def get_leads(
    response: Response,
    stage: Optional[str] = Query(None, description="Filter by relationship stage"),
    country: Optional[str] = Query(None, description="Filter by company country"),
    company_id: Optional[int] = Query(None, description="Filter by company ID"),
    priority: Optional[str] = Query(None, description="Filter by priority"),
    owner_id: Optional[int] = Query(None, description="Filter by owner"),
    search: Optional[str] = Query(None, description="Search by name, title, company"),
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
            db.query(Lead)
            .join(Company, Lead.company_id == Company.id)
            .filter(
                Lead.workspace_id == ctx.workspace.id,
                Lead.deleted_at.is_not(None),
            )
            .options(
                contains_eager(Lead.company),
                joinedload(Lead.owner),
                joinedload(Lead.created_by_user),
            )
        )
    else:
        query = (
            scoped_query(db, Lead, ctx)
            .join(Company, Lead.company_id == Company.id)
            .filter(
                Company.workspace_id == ctx.workspace.id,
                Company.deleted_at.is_(None),
            )
            .options(
                contains_eager(Lead.company),
                joinedload(Lead.owner),
                joinedload(Lead.created_by_user),
            )
        )

    if stage and stage.lower() != "all":
        query = query.filter(Lead.relationship_stage == _canonical_stage(stage))

    if company_id:
        query = query.filter(Lead.company_id == company_id)

    if country:
        query = query.filter(Company.country.ilike(f"%{country}%"))

    if priority:
        query = query.filter(Lead.priority.ilike(f"%{priority}%"))

    if owner_id is not None:
        query = query.filter(Lead.owner_id == owner_id)

    if search:
        s = f"%{search}%"
        query = query.filter(
            or_(
                Lead.full_name.ilike(s),
                Lead.first_name.ilike(s),
                Lead.last_name.ilike(s),
                Lead.designation.ilike(s),
                Lead.department.ilike(s),
                Lead.email.ilike(s),
                Company.company_name.ilike(s),
                Company.company_code.ilike(s),
            )
        )

    sort_column = LEAD_SORT_FIELDS.get(sort_by)
    if sort_column is None:
        raise HTTPException(status_code=422, detail="Unsupported lead sort field.")
    direction = sort_dir.lower()
    if direction not in {"asc", "desc"}:
        raise HTTPException(status_code=422, detail="sort_dir must be asc or desc.")
    ordering = asc(sort_column) if direction == "asc" else desc(sort_column)
    ordered_query = query.order_by(ordering, tie_breaker_order(Lead.id, direction))
    if is_paginated_request(page, page_size):
        resolved_page, resolved_size = normalize_page(page, page_size)
        total = ordered_query.order_by(None).count()
        leads = (
            ordered_query.offset((resolved_page - 1) * resolved_size)
            .limit(resolved_size)
            .all()
        )
        set_pagination_headers(response, total, resolved_page, resolved_size)
    else:
        total = ordered_query.order_by(None).count()
        leads = ordered_query.limit(LEGACY_PAGE_CAP).all()
        set_legacy_cap_headers(response, total, len(leads))

    lead_ids = [lead.id for lead in leads]
    activity_counts = {}
    task_counts = {}
    opportunity_counts = {}
    if lead_ids:
        activity_counts = dict(
            db.query(Activity.lead_id, func.count(Activity.id))
            .filter(
                Activity.workspace_id == ctx.workspace.id,
                Activity.lead_id.in_(lead_ids),
                Activity.deleted_at.is_(None),
            )
            .group_by(Activity.lead_id)
            .all()
        )
        task_counts = dict(
            db.query(Task.lead_id, func.count(Task.id))
            .filter(
                Task.workspace_id == ctx.workspace.id,
                Task.lead_id.in_(lead_ids),
                Task.deleted_at.is_(None),
            )
            .group_by(Task.lead_id)
            .all()
        )
        opportunity_counts = dict(
            db.query(Opportunity.lead_id, func.count(Opportunity.id))
            .filter(
                Opportunity.workspace_id == ctx.workspace.id,
                Opportunity.lead_id.in_(lead_ids),
                Opportunity.deleted_at.is_(None),
            )
            .group_by(Opportunity.lead_id)
            .all()
        )

    provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="lead",
        entity_ids=lead_ids,
    )
    results = []
    for lead in leads:
        company = (
            lead.company
            if lead.company and lead.company.workspace_id == ctx.workspace.id
            else None
        )
        lead_out = _lead_out(lead, company, provenance.get(lead.id, {}))
        lead_out.activities_count = activity_counts.get(lead.id, 0)
        lead_out.tasks_count = task_counts.get(lead.id, 0)
        lead_out.opportunities_count = opportunity_counts.get(lead.id, 0)
        results.append(lead_out)
    if is_paginated_request(page, page_size):
        resolved_page, resolved_size = normalize_page(page, page_size)
        return paginated_response(results, total, resolved_page, resolved_size)
    return results


@router.get("/duplicates", response_model=DuplicateCheckResponse)
def check_lead_duplicates(
    email: Optional[str] = Query(None),
    linkedin_url: Optional[str] = Query(None),
    full_name: Optional[str] = Query(None),
    company_id: Optional[int] = Query(None),
    exclude_id: Optional[int] = Query(None),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    return DuplicateCheckResponse(
        **find_lead_duplicates(
            db,
            ctx.workspace.id,
            email=email,
            linkedin_url=linkedin_url,
            full_name=full_name,
            company_id=company_id,
            exclude_id=exclude_id,
        )
    )


@router.get("/summary", response_model=LeadSummaryOut)
def get_lead_summary(
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    base_query = (
        scoped_query(db, Lead, ctx)
        .join(Company, Lead.company_id == Company.id)
        .filter(
            Company.workspace_id == ctx.workspace.id,
            Company.deleted_at.is_(None),
        )
    )
    total = base_query.order_by(None).count()
    rows = (
        base_query.with_entities(Lead.relationship_stage, func.count(Lead.id))
        .group_by(Lead.relationship_stage)
        .all()
    )
    return LeadSummaryOut(
        total=total,
        stage_counts={
            _canonical_stage(stage): count
            for stage, count in rows
            if stage
        },
    )


@router.get("/{lead_id}", response_model=LeadDetailOut)
def get_lead_detail(
    lead_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    lead = get_lead_or_404(db, ctx, lead_id)
    company = (
        lead.company
        if lead.company
        and lead.company.workspace_id == ctx.workspace.id
        and lead.company.deleted_at is None
        else None
    )
    if company is None:
        raise HTTPException(status_code=404, detail="Lead not found")

    activities = (
        scoped_query(db, Activity, ctx)
        .filter(Activity.lead_id == lead_id)
        .order_by(Activity.activity_date.desc())
        .all()
    )
    tasks = (
        scoped_query(db, Task, ctx)
        .filter(Task.lead_id == lead_id)
        .order_by(Task.due_date.asc())
        .all()
    )
    opps = (
        scoped_query(db, Opportunity, ctx)
        .filter(Opportunity.lead_id == lead_id)
        .all()
    )

    lead_out = LeadDetailOut.model_validate(lead)
    lead_out.company_name = company.company_name
    lead_out.company_code = company.company_code
    lead_out.owner_name = lead.owner.name if lead.owner else None
    lead_out.created_by_name = (
        lead.created_by_user.name if lead.created_by_user else None
    )
    lead_out.provenance = get_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="lead",
        entity_id=lead.id,
    )
    lead_out.activities_count = len(activities)
    lead_out.tasks_count = len(tasks)
    lead_out.opportunities_count = len(opps)

    location = ", ".join(part for part in (company.city, company.country) if part)
    lead_out.company_details = {
        "id": company.id,
        "company_name": company.company_name,
        "company_code": company.company_code,
        "website": company.website,
        "linkedin_url": company.linkedin_url,
        "industry": company.industry,
        "location": location or None,
        "health_score": company.account_health_score,
        "ai_summary": company.ai_summary,
    }

    act_outs = []
    for activity in activities:
        act_out = ActivityOut.model_validate(activity)
        act_out.company_name = company.company_name
        act_out.lead_name = lead.full_name
        act_outs.append(act_out)

    task_outs = []
    for task in tasks:
        task_out = TaskOut.model_validate(task)
        task_out.lead_name = lead.full_name
        task_out.company_name = company.company_name
        task_outs.append(task_out)

    opp_outs = []
    for opp in opps:
        opp_out = OpportunityOut.model_validate(opp)
        opp_out.company_name = company.company_name
        opp_out.lead_name = lead.full_name
        opp_outs.append(opp_out)

    lead_out.recent_activities = act_outs
    lead_out.tasks = task_outs
    lead_out.opportunities = opp_outs
    lead_out.audit_events = [
        AuditEventOut(**audit_event_dict(event))
        for event in list_entity_audit_events(
            db,
            ctx.workspace.id,
            "lead",
            lead.id,
        )
    ]
    return lead_out


@router.get("/{lead_id}/deletion-impact", response_model=DeletionImpact)
def get_lead_deletion_impact(
    lead_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    lead = get_lead_or_404(db, ctx, lead_id)
    return DeletionImpact(**lead_deletion_impact(db, ctx.workspace.id, lead))


@router.post("/{lead_id}/notes", response_model=ActivityOut)
def add_lead_note(
    lead_id: int,
    note_in: NoteCreate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    lead = get_lead_or_404(db, ctx, lead_id)
    company = get_company_or_404(db, ctx, lead.company_id)
    activity = Activity(
        workspace_id=ctx.workspace.id,
        lead_id=lead.id,
        company_id=company.id,
        activity_type="Note",
        subject="Note",
        description=note_in.text,
        created_by=ctx.user.name,
        created_by_user_id=ctx.user.id,
    )
    db.add(activity)
    db.flush()
    set_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="activity",
        entity_id=activity.id,
        fields=["", "description"],
        source=SOURCE_USER_ENTERED,
        source_detail="Note added through the lead profile.",
        updated_by_user_id=ctx.user.id,
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="activity.created",
        entity_type="activity",
        entity_id=activity.id,
        changes={"activity_type": {"to": "Note"}, "lead_id": {"to": lead.id}},
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="lead.note_added",
        entity_type="lead",
        entity_id=lead.id,
        extra={"activity_id": activity.id},
    )
    db.commit()
    db.refresh(activity)

    out = ActivityOut.model_validate(activity)
    out.company_name = company.company_name
    out.lead_name = lead.full_name
    out.provenance = {
        "": SOURCE_USER_ENTERED,
        "description": SOURCE_USER_ENTERED,
    }
    return out


@router.post("", response_model=LeadOut)
def create_lead(
    lead_in: LeadCreate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    company = get_company_or_404(db, ctx, lead_in.company_id)
    data = normalize_datetime_fields(lead_in.model_dump(), ("next_follow_up_at",))
    data["linkedin_url"] = _normalize_lead_linkedin_url(data.get("linkedin_url"))
    allow_duplicate = bool(data.pop("allow_duplicate", False))
    requested_owner_id = data.pop("owner_id", None)
    data.pop("company_id", None)
    data.pop("full_name", None)
    owner_id = validate_assignee(db, ctx, requested_owner_id)

    full_name = f"{lead_in.first_name} {lead_in.last_name}"
    duplicate_check = find_lead_duplicates(
        db,
        ctx.workspace.id,
        email=data.get("email"),
        linkedin_url=data.get("linkedin_url"),
        full_name=full_name,
        company_id=company.id,
    )
    if duplicate_check["exact_matches"] and not allow_duplicate:
        raise _lead_duplicate_conflict(duplicate_check)

    new_lead = Lead(
        **data,
        company_id=company.id,
        full_name=full_name,
        owner_id=owner_id,
        workspace_id=ctx.workspace.id,
        created_by_user_id=ctx.user.id,
    )
    db.add(new_lead)
    db.flush()
    supplied_fields = [field for field, value in data.items() if value is not None]
    set_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="lead",
        entity_id=new_lead.id,
        fields=["", *supplied_fields, "owner_id"],
        source=SOURCE_USER_ENTERED,
        source_detail="Entered through the CRM lead form/API.",
        updated_by_user_id=ctx.user.id,
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="lead.created",
        entity_type="lead",
        entity_id=new_lead.id,
        changes={
            "full_name": {"to": new_lead.full_name},
            "owner_id": {"to": owner_id},
            "company_id": {"to": company.id},
            "relationship_stage": {"to": new_lead.relationship_stage},
            "priority": {"to": new_lead.priority},
            **(
                {"linkedin_url": {"to": new_lead.linkedin_url}}
                if new_lead.linkedin_url
                else {}
            ),
        },
    )
    db.commit()
    db.refresh(new_lead)

    return _lead_out(
        new_lead,
        company,
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="lead",
            entity_id=new_lead.id,
        ),
    )


@router.put("/{lead_id}", response_model=LeadOut)
def update_lead(
    lead_id: int,
    update_data: LeadUpdate,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    lead = get_lead_or_404(db, ctx, lead_id)
    ensure_can_update_record(ctx, lead)

    data = normalize_datetime_fields(
        update_data.model_dump(exclude_unset=True),
        ("next_follow_up_at",),
    )
    if "linkedin_url" in data:
        data["linkedin_url"] = _normalize_lead_linkedin_url(data["linkedin_url"])
    expected_version = data.pop("expected_version", None)
    if ensure_expected_version(lead, expected_version, entity_type="lead", changes=data):
        company = (
            lead.company
            if lead.company and lead.company.workspace_id == ctx.workspace.id
            else None
        )
        return _lead_out(
            lead,
            company,
            get_provenance(
                db,
                workspace_id=ctx.workspace.id,
                entity_type="lead",
                entity_id=lead.id,
            ),
        )
    allow_duplicate = bool(data.pop("allow_duplicate", False))
    if "owner_id" in data:
        data["owner_id"] = validate_assignee(db, ctx, data["owner_id"])
    if "company_id" in data:
        if data["company_id"] is None:
            raise HTTPException(
                status_code=422,
                detail="company_id cannot be null.",
            )
        get_company_or_404(db, ctx, data["company_id"])

    identifying_fields = {
        "first_name",
        "last_name",
        "email",
        "linkedin_url",
        "company_id",
    }
    if identifying_fields & set(data):
        merged_first = data.get("first_name", lead.first_name)
        merged_last = data.get("last_name", lead.last_name)
        merged_full_name = f"{merged_first} {merged_last}"
        merged_company_id = data.get("company_id", lead.company_id)
        duplicate_check = find_lead_duplicates(
            db,
            ctx.workspace.id,
            email=data.get("email", lead.email),
            linkedin_url=data.get("linkedin_url", lead.linkedin_url),
            full_name=merged_full_name,
            company_id=merged_company_id,
            exclude_id=lead.id,
        )
        if duplicate_check["exact_matches"] and not allow_duplicate:
            raise _lead_duplicate_conflict(duplicate_check)

    owner_before = lead.owner_id
    stage_before = lead.relationship_stage
    before = schema_value_snapshot(lead, sorted(data))
    if "first_name" in data or "last_name" in data:
        first_name = data.get("first_name", lead.first_name)
        last_name = data.get("last_name", lead.last_name)
        lead.full_name = f"{first_name} {last_name}"

    for key, value in data.items():
        setattr(lead, key, value)
    after = schema_value_snapshot(lead, sorted(data))
    changes = audit_changes(before, after)

    if changes:
        set_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="lead",
            entity_id=lead.id,
            fields=["", *changes.keys()],
            source=SOURCE_USER_ENTERED,
            source_detail="Updated through the CRM lead form/API.",
            updated_by_user_id=ctx.user.id,
        )
        record_crm_audit(
            db,
            request=request,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            action="lead.updated",
            entity_type="lead",
            entity_id=lead.id,
            changes={
                field: change
                for field, change in changes.items()
                if field in AUDIT_LEAD_FIELDS
            },
        )
        if lead.owner_id != owner_before:
            record_crm_audit(
                db,
                request=request,
                workspace_id=ctx.workspace.id,
                actor_user_id=ctx.user.id,
                action="lead.reassigned",
                entity_type="lead",
                entity_id=lead.id,
                changes={"owner_id": {"from": owner_before, "to": lead.owner_id}},
            )
        if lead.relationship_stage != stage_before:
            record_crm_audit(
                db,
                request=request,
                workspace_id=ctx.workspace.id,
                actor_user_id=ctx.user.id,
                action="lead.stage_changed",
                entity_type="lead",
                entity_id=lead.id,
                changes={
                    "relationship_stage": {
                        "from": stage_before,
                        "to": lead.relationship_stage,
                    }
                },
            )

    db.commit()
    db.refresh(lead)

    company = (
        lead.company
        if lead.company and lead.company.workspace_id == ctx.workspace.id
        else None
    )
    return _lead_out(
        lead,
        company,
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="lead",
            entity_id=lead.id,
        ),
    )


@router.post("/{lead_id}/restore")
def restore_lead(
    lead_id: int,
    request: Request,
    allow_duplicate: bool = Query(False),
    ctx: RequestContext = Depends(require_permission(CRM_DELETE)),
    db: Session = Depends(get_db),
):
    lead = get_archived_or_404(db, Lead, ctx.workspace.id, lead_id)
    require_active_company(db, ctx.workspace.id, lead.company_id)
    duplicate_check = find_lead_duplicates(
        db,
        ctx.workspace.id,
        email=lead.email,
        linkedin_url=lead.linkedin_url,
        full_name=lead.full_name,
        company_id=lead.company_id,
        exclude_id=lead.id,
    )
    if duplicate_check["exact_matches"] and not allow_duplicate:
        raise HTTPException(
            status_code=409,
            detail={
                "message": (
                    "An active lead now matches this archived record. "
                    "Review the duplicate or resubmit with allow_duplicate=true."
                ),
                "duplicate_check": duplicate_check,
            },
        )
    previous_deleted_at = lead.deleted_at
    restore_fields(lead, ctx.user.id)
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="lead.restored",
        entity_type="lead",
        entity_id=lead.id,
        changes={"deleted_at": {"from": previous_deleted_at, "to": None}},
        extra={"soft_delete_restore": True},
    )
    db.commit()
    db.refresh(lead)
    company = (
        lead.company
        if lead.company and lead.company.workspace_id == ctx.workspace.id
        else None
    )
    return {
        "status": "success",
        "message": f"Lead {lead_id} restored.",
        "restored": True,
        "record": _lead_out(
            lead,
            company,
            get_provenance(
                db,
                workspace_id=ctx.workspace.id,
                entity_type="lead",
                entity_id=lead.id,
            ),
        ).model_dump(mode="json"),
    }


@router.delete("/{lead_id}")
def delete_lead(
    lead_id: int,
    request: Request,
    confirm: bool = Query(False),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    lead = get_lead_or_404(db, ctx, lead_id)
    ensure_can_delete_record(ctx)
    ensure_no_foreign_lead_children(db, ctx, lead_id)

    impact = lead_deletion_impact(db, ctx.workspace.id, lead)
    if impact["requires_confirmation"] and not confirm:
        raise HTTPException(
            status_code=409,
            detail={
                "message": (
                    "This lead has related history. Review the impact and resubmit "
                    "with confirm=true. The lead will be archived; activities, tasks, "
                    "opportunities, notes and audit history will be preserved."
                ),
                "impact": impact,
            },
        )

    soft_delete_lead(db, lead, ctx.user.id)
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="lead.deleted",
        entity_type="lead",
        entity_id=lead.id,
        changes={"full_name": {"from": lead.full_name, "to": None}},
        extra={"soft_delete": True, "impact": impact["counts"]},
    )
    db.commit()
    return {
        "status": "success",
        "message": f"Lead {lead_id} archived. Related history was preserved.",
        "soft_delete": True,
        "impact": impact["counts"],
    }
