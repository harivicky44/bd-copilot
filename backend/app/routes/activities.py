from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.models import Activity, Lead, Company
from backend.app.schemas.schemas import ActivityOut, ActivityCreate

router = APIRouter(prefix="/activities", tags=["Activities"])

@router.get("", response_model=List[ActivityOut])
def get_activities(
    lead_id: Optional[int] = Query(None),
    company_id: Optional[int] = Query(None),
    channel: Optional[str] = Query(None),
    limit: int = Query(50),
    db: Session = Depends(get_db)
):
    query = db.query(Activity)
    if lead_id:
        query = query.filter(Activity.lead_id == lead_id)
    if company_id:
        query = query.filter(Activity.company_id == company_id)
    if channel:
        query = query.filter(Activity.channel.ilike(f"%{channel}%"))

    activities = query.order_by(Activity.activity_date.desc()).limit(limit).all()
    results = []
    for a in activities:
        ao = ActivityOut.model_validate(a)
        ao.lead_name = a.lead.full_name if a.lead else None
        ao.company_name = a.company.company_name if a.company else None
        results.append(ao)
    return results

@router.post("", response_model=ActivityOut)
def create_activity(act_in: ActivityCreate, db: Session = Depends(get_db)):
    new_act = Activity(**act_in.dict())
    db.add(new_act)

    # Update lead last_activity_at if lead_id present
    if act_in.lead_id:
        lead = db.query(Lead).filter(Lead.id == act_in.lead_id).first()
        if lead:
            lead.last_activity_at = new_act.activity_date

    db.commit()
    db.refresh(new_act)

    ao = ActivityOut.model_validate(new_act)
    ao.lead_name = new_act.lead.full_name if new_act.lead else None
    ao.company_name = new_act.company.company_name if new_act.company else None
    return ao
