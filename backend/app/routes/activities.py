from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import require_permission
from backend.app.auth.roles import CRM_CREATE
from backend.app.database import get_db
from backend.app.models.models import Activity, utcnow
from backend.app.schemas.schemas import ActivityCreate, ActivityOut
from backend.app.services.audit_service import record_crm_audit
from backend.app.services.provenance_service import (
    SOURCE_USER_ENTERED,
    get_provenance_many,
    set_provenance,
)
from backend.app.services.workspace_scope import (
    exclude_archived_parents,
    scoped_query,
    validate_activity_relations,
)
from backend.app.time_utils import normalize_datetime_fields

router = APIRouter(prefix="/activities", tags=["Activities"])


@router.get("", response_model=List[ActivityOut])
def get_activities(
    lead_id: Optional[int] = Query(None),
    company_id: Optional[int] = Query(None),
    channel: Optional[str] = Query(None),
    limit: int = Query(50),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    query = exclude_archived_parents(scoped_query(db, Activity, ctx), Activity)
    if lead_id:
        query = query.filter(Activity.lead_id == lead_id)
    if company_id:
        query = query.filter(Activity.company_id == company_id)
    if channel:
        query = query.filter(Activity.channel.ilike(f"%{channel}%"))

    activities = query.order_by(Activity.activity_date.desc()).limit(limit).all()
    provenance = get_provenance_many(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="activity",
        entity_ids=[activity.id for activity in activities],
    )
    results = []
    for activity in activities:
        act_out = ActivityOut.model_validate(activity)
        act_out.lead_name = (
            activity.lead.full_name
            if activity.lead and activity.lead.workspace_id == ctx.workspace.id
            else None
        )
        act_out.company_name = (
            activity.company.company_name
            if activity.company and activity.company.workspace_id == ctx.workspace.id
            else None
        )
        act_out.provenance = provenance.get(activity.id, {})
        results.append(act_out)
    return results


@router.post("", response_model=ActivityOut)
def create_activity(
    act_in: ActivityCreate,
    request: Request,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    company, lead = validate_activity_relations(
        db, ctx, act_in.company_id, act_in.lead_id
    )

    data = normalize_datetime_fields(act_in.model_dump(), ("activity_date",))
    data.pop("company_id", None)
    data.pop("lead_id", None)
    data["created_by"] = ctx.user.name

    new_act = Activity(
        **data,
        lead_id=lead.id if lead else None,
        company_id=company.id,
        workspace_id=ctx.workspace.id,
        created_by_user_id=ctx.user.id,
    )
    if new_act.activity_date is None:
        new_act.activity_date = utcnow()
    db.add(new_act)
    db.flush()

    if lead is not None:
        lead.last_activity_at = new_act.activity_date

    set_provenance(
        db,
        workspace_id=ctx.workspace.id,
        entity_type="activity",
        entity_id=new_act.id,
        fields=["", "activity_type", "channel", "subject", "description", "activity_date"],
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
            "activity_date": {"to": new_act.activity_date},
        },
    )
    db.commit()
    db.refresh(new_act)

    act_out = ActivityOut.model_validate(new_act)
    act_out.lead_name = lead.full_name if lead else None
    act_out.company_name = company.company_name
    act_out.provenance = {
        "": SOURCE_USER_ENTERED,
        "activity_type": SOURCE_USER_ENTERED,
        "description": SOURCE_USER_ENTERED,
    }
    return act_out
