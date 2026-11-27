from typing import List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session, joinedload

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import (
    ensure_can_delete_record,
    ensure_can_update_record,
    ensure_permission,
    require_permission,
)
from backend.app.auth.roles import CRM_CREATE, CRM_DELETE
from backend.app.crm_constants import ACTIVITY_TYPES
from backend.app.database import get_db
from backend.app.models.models import Activity, Lead, utcnow
from backend.app.schemas.schemas import (
    PaginatedResponse,
    ActivityCreate,
    ActivityDetailOut,
    ActivityOut,
    ActivityUpdate,
)
from backend.app.schemas.team import AuditEventOut
from backend.app.services.archive_service import (
    get_archived_or_404,
    require_active_company,
    require_active_lead,
    require_active_opportunity,
    restore_fields,
)
from backend.app.services.concurrency import ensure_expected_version
from backend.app.services.pagination import (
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
from backend.app.services.provenance_service import (
    SOURCE_USER_ENTERED,
    get_provenance,
    get_provenance_many,
    set_provenance,
)
from backend.app.services.workspace_scope import (
    exclude_archived_parents,
    get_scoped_or_404,
    scoped_query,
    validate_activity_relations,
)
from backend.app.time_utils import normalize_datetime_fields

router = APIRouter(prefix="/activities", tags=["Activities"])


def _active_activity_or_404(
    db: Session,
    ctx: RequestContext,
    activity_id: int,
) -> Activity:
    activity = get_scoped_or_404(
        db,
        Activity,
        ctx,
        activity_id,
        detail="Activity not found",
    )
    if (
        (activity.company and activity.company.deleted_at is not None)
        or (activity.lead and activity.lead.deleted_at is not None)
        or (activity.opportunity and activity.opportunity.deleted_at is not None)
    ):
        raise HTTPException(status_code=404, detail="Activity not found")
    return activity


def _activity_out(
    activity: Activity,
    workspace_id: int,
    provenance: Optional[dict[str, str]] = None,
) -> ActivityOut:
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
        and activity.opportunity.deleted_at is None
        else None
    )
    out.provenance = provenance or {}
    return out


@router.get(
    "",
    response_model=Union[List[ActivityOut], PaginatedResponse[ActivityOut]],
)
def get_activities(
    response: Response,
    lead_id: Optional[int] = Query(None),
    company_id: Optional[int] = Query(None),
    opportunity_id: Optional[int] = Query(None),
    activity_type: Optional[str] = Query(None),
    channel: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("activity_date"),
    sort_dir: str = Query("desc"),
    limit: int = Query(50, ge=1, le=500),
    page: Optional[int] = Query(None, ge=1),
    page_size: Optional[int] = Query(None, ge=1, le=100),
    archived_only: bool = Query(False),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    eager = (
        joinedload(Activity.company),
        joinedload(Activity.lead),
        joinedload(Activity.opportunity),
    )
    if archived_only:
        ensure_permission(ctx, CRM_DELETE)
        query = (
            db.query(Activity)
            .outerjoin(Company, Activity.company_id == Company.id)
            .outerjoin(Lead, Activity.lead_id == Lead.id)
            .outerjoin(Opportunity, Activity.opportunity_id == Opportunity.id)
            .filter(
                Activity.workspace_id == ctx.workspace.id,
                Activity.deleted_at.is_not(None),
            )
            .options(*eager)
        )
    else:
        query = exclude_archived_parents(
            scoped_query(db, Activity, ctx), Activity
        ).options(*eager)
    if lead_id:
        query = query.filter(Activity.lead_id == lead_id)
    if company_id:
        query = query.filter(Activity.company_id == company_id)
    if opportunity_id:
        query = query.filter(Activity.opportunity_id == opportunity_id)
    if activity_type:
        query = query.filter(Activity.activity_type == activity_type)
    if channel:
        query = query.filter(Activity.channel.ilike(f"%{channel}%"))
    if search:
        term = f"%{search}%"
        query = query.filter(
            or_(
                Activity.subject.ilike(term),
                Activity.description.ilike(term),
                Activity.activity_type.ilike(term),
                Lead.full_name.ilike(term),
            )
        )

    sort_fields = {
        "activity_date": Activity.activity_date,
        "activity_type": Activity.activity_type,
        "subject": Activity.subject,
    }
    sort_column = sort_fields.get(sort_by)
    if sort_column is None:
        raise HTTPException(status_code=422, detail="Unsupported activity sort field.")
    direction = sort_dir.lower()
    if direction not in {"asc", "desc"}:
        raise HTTPException(status_code=422, detail="sort_dir must be asc or desc.")
    ordering = asc(sort_column) if direction == "asc" else desc(sort_column)
    ordered_query = query.order_by(
        ordering, tie_breaker_order(Activity.id, direction)
    )
    paginated = is_paginated_request(page, page_size)
    if paginated:
        resolved_page, resolved_size = normalize_page(page, page_size)
        total = ordered_query.order_by(None).count()
        activities = (
            ordered_query.offset((resolved_page - 1) * resolved_size)
            .limit(resolved_size)
            .all()
        )
        set_pagination_headers(response, total, resolved_page, resolved_size)
    else:
        total = ordered_query.order_by(None).count()
        activities = ordered_query.limit(limit).all()
        set_legacy_cap_headers(response, total, len(activities))

    provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="activity",
        entity_ids=[activity.id for activity in activities],
    )
    results = [
        _activity_out(
            activity,
            ctx.workspace.id,
            provenance.get(activity.id, {}),
        )
        for activity in activities
    ]
    if paginated:
        return paginated_response(results, total, resolved_page, resolved_size)
    return results


@router.get("/{activity_id}", response_model=ActivityDetailOut)
def get_activity_detail(
    activity_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    activity = _active_activity_or_404(db, ctx, activity_id)
    detail = ActivityDetailOut.model_validate(activity)
    detail.company_name = (
        activity.company.company_name
        if activity.company and activity.company.workspace_id == ctx.workspace.id
        else None
    )
    detail.lead_name = (
        activity.lead.full_name
        if activity.lead and activity.lead.workspace_id == ctx.workspace.id
        else None
    )
    detail.opportunity_name = (
        activity.opportunity.title
        if activity.opportunity and activity.opportunity.workspace_id == ctx.workspace.id
        else None
    )
    detail.provenance = get_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="activity",
        entity_id=activity.id,
    )
    detail.audit_events = [
        AuditEventOut(**audit_event_dict(event))
        for event in list_entity_audit_events(
            db,
            ctx.workspace.id,
            "activity",
            activity.id,
        )
    ]
    return detail


@router.post("", response_model=ActivityOut)
def create_activity(
    act_in: ActivityCreate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    company, lead = validate_activity_relations(
        db,
        ctx,
        act_in.company_id,
        act_in.lead_id,
        act_in.opportunity_id,
    )
    data = normalize_datetime_fields(act_in.model_dump(), ("activity_date",))
    data.pop("company_id", None)
    data.pop("lead_id", None)
    data.pop("opportunity_id", None)
    data["created_by"] = ctx.user.name

    new_act = Activity(
        **data,
        lead_id=lead.id if lead else None,
        company_id=company.id,
        opportunity_id=act_in.opportunity_id,
        workspace_id=ctx.workspace.id,
        created_by_user_id=ctx.user.id,
    )
    if new_act.activity_date is None:
        new_act.activity_date = utcnow()
    db.add(new_act)
    db.flush()

    if lead is not None:
        lead.last_activity_at = new_act.activity_date

    supplied_fields = [
        field for field, value in data.items() if value is not None
    ]
    set_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="activity",
        entity_id=new_act.id,
        fields=["", *supplied_fields],
        source=SOURCE_USER_ENTERED,
        source_detail="Entered through the CRM activity form/API.",
    )
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="activity.created",
        entity_type="activity",
        entity_id=new_act.id,
        changes={
            "activity_type": {"to": new_act.activity_type},
            "channel": {"to": new_act.channel},
            "company_id": {"to": company.id},
            "lead_id": {"to": new_act.lead_id},
            "opportunity_id": {"to": new_act.opportunity_id},
            "activity_date": {"to": new_act.activity_date},
        },
    )
    db.commit()
    db.refresh(new_act)
    return _activity_out(
        new_act,
        ctx.workspace.id,
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="activity",
            entity_id=new_act.id,
        ),
    )


@router.put("/{activity_id}", response_model=ActivityOut)
def update_activity(
    activity_id: int,
    activity_update: ActivityUpdate,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    activity = _active_activity_or_404(db, ctx, activity_id)
    ensure_can_update_record(ctx, activity)

    data = normalize_datetime_fields(
        activity_update.model_dump(exclude_unset=True),
        ("activity_date",),
    )
    expected_version = data.pop("expected_version", None)
    if ensure_expected_version(
        activity,
        expected_version,
        entity_type="activity",
        changes=data,
    ):
        return _activity_out(
            activity,
            ctx.workspace.id,
            get_provenance(
                db,
                workspace_id=ctx.workspace.id,
                entity_type="activity",
                entity_id=activity.id,
            ),
        )
    relationship_fields = {"lead_id", "company_id", "opportunity_id"}
    if relationship_fields & set(data):
        merged_company_id = data.get("company_id", activity.company_id)
        if merged_company_id is None:
            raise HTTPException(status_code=422, detail="company_id cannot be null.")
        merged_lead_id = data.get("lead_id", activity.lead_id)
        merged_opportunity_id = data.get("opportunity_id", activity.opportunity_id)
        company, lead = validate_activity_relations(
            db,
            ctx,
            merged_company_id,
            merged_lead_id,
            merged_opportunity_id,
        )
        data["company_id"] = company.id
        data["lead_id"] = lead.id if lead else None
        data["opportunity_id"] = merged_opportunity_id

    if "activity_type" in data and data["activity_type"] not in ACTIVITY_TYPES:
        raise HTTPException(status_code=422, detail="Unsupported activity type.")

    before = schema_value_snapshot(activity, sorted(data))
    for key, value in data.items():
        setattr(activity, key, value)
    after = schema_value_snapshot(activity, sorted(data))
    changes = audit_changes(before, after)

    if changes:
        set_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="activity",
            entity_id=activity.id,
            fields=["", *changes.keys()],
            source=SOURCE_USER_ENTERED,
            source_detail="Updated through the CRM activity form/API.",
        )
        record_crm_audit(
            db,
            request=request,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            action="activity.updated",
            entity_type="activity",
            entity_id=activity.id,
            changes=changes,
        )
    db.commit()
    db.refresh(activity)
    return _activity_out(
        activity,
        ctx.workspace.id,
        get_provenance(
            db,
            workspace_id=ctx.workspace.id,
            entity_type="activity",
            entity_id=activity.id,
        ),
    )


@router.post("/{activity_id}/restore")
def restore_activity(
    activity_id: int,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_DELETE)),
    db: Session = Depends(get_db),
):
    activity = get_archived_or_404(db, Activity, ctx.workspace.id, activity_id)
    require_active_company(db, ctx.workspace.id, activity.company_id)
    require_active_lead(db, ctx.workspace.id, activity.lead_id)
    require_active_opportunity(db, ctx.workspace.id, activity.opportunity_id)
    previous_deleted_at = activity.deleted_at
    restore_fields(activity, ctx.user.id)
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="activity.restored",
        entity_type="activity",
        entity_id=activity.id,
        changes={"deleted_at": {"from": previous_deleted_at, "to": None}},
        extra={"soft_delete_restore": True},
    )
    db.commit()
    db.refresh(activity)
    return {
        "status": "success",
        "message": f"Activity {activity_id} restored.",
        "restored": True,
        "record": _activity_out(
            activity,
            ctx.workspace.id,
            get_provenance(
                db,
                workspace_id=ctx.workspace.id,
                entity_type="activity",
                entity_id=activity.id,
            ),
        ).model_dump(mode="json"),
    }


@router.delete("/{activity_id}")
def delete_activity(
    activity_id: int,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    activity = _active_activity_or_404(db, ctx, activity_id)
    ensure_can_delete_record(ctx)
    activity.deleted_at = utcnow()
    activity.deleted_by_user_id = ctx.user.id
    record_crm_audit(
        db,
        request=request,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="activity.deleted",
        entity_type="activity",
        entity_id=activity.id,
        changes={"activity_type": {"from": activity.activity_type, "to": None}},
        extra={"soft_delete": True},
    )
    db.commit()
    return {
        "status": "success",
        "message": f"Activity {activity_id} archived. History was preserved.",
        "soft_delete": True,
    }
