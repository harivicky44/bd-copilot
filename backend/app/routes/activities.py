from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import require_permission
from backend.app.auth.roles import CRM_CREATE
from backend.app.database import get_db
from backend.app.models.models import Activity, utcnow
from backend.app.schemas.schemas import ActivityCreate, ActivityOut
from backend.app.services.workspace_scope import (
    scoped_query,
    validate_activity_relations,
)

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
    query = scoped_query(db, Activity, ctx)
    if lead_id:
        query = query.filter(Activity.lead_id == lead_id)
    if company_id:
        query = query.filter(Activity.company_id == company_id)
    if channel:
        query = query.filter(Activity.channel.ilike(f"%{channel}%"))

    activities = query.order_by(Activity.activity_date.desc()).limit(limit).all()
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
        results.append(act_out)
    return results


@router.post("", response_model=ActivityOut)
def create_activity(
    act_in: ActivityCreate,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    company, lead = validate_activity_relations(
        db, ctx, act_in.company_id, act_in.lead_id
    )

    data = act_in.model_dump()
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

    if lead is not None:
        lead.last_activity_at = new_act.activity_date

    db.commit()
    db.refresh(new_act)

    act_out = ActivityOut.model_validate(new_act)
    act_out.lead_name = lead.full_name if lead else None
    act_out.company_name = company.company_name
    return act_out
