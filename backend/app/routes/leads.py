from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_
from backend.app.database import get_db
from backend.app.models.models import Lead, Company, Activity, Task, Opportunity
from backend.app.schemas.schemas import LeadOut, LeadDetailOut, LeadCreate, LeadUpdate, ActivityOut, TaskOut, OpportunityOut

router = APIRouter(prefix="/leads", tags=["Leads & Relationships"])

@router.get("", response_model=List[LeadOut])
def get_leads(
    stage: Optional[str] = Query(None, description="Filter by relationship stage"),
    country: Optional[str] = Query(None, description="Filter by country"),
    company_id: Optional[int] = Query(None, description="Filter by company ID"),
    priority: Optional[str] = Query(None, description="Filter by priority"),
    search: Optional[str] = Query(None, description="Search by name, title, company"),
    db: Session = Depends(get_db)
):
    query = db.query(Lead)

    if stage and stage.lower() != "all":
        # Handle stage mapping like "in_conversation" -> "In Conversation"
        stage_clean = stage.replace("_", " ").title()
        if stage_clean.lower() == "follow up":
            stage_clean = "Follow-up"
        query = query.filter(Lead.relationship_stage.ilike(f"%{stage_clean}%"))

    if company_id:
        query = query.filter(Lead.company_id == company_id)

    if priority:
        query = query.filter(Lead.priority.ilike(f"%{priority}%"))

    if search:
        s = f"%{search}%"
        query = query.join(Company, Lead.company_id == Company.id).filter(
            or_(
                Lead.full_name.ilike(s),
                Lead.first_name.ilike(s),
                Lead.last_name.ilike(s),
                Lead.designation.ilike(s),
                Lead.department.ilike(s),
                Lead.email.ilike(s),
                Company.company_name.ilike(s),
                Company.company_code.ilike(s)
            )
        )

    leads = query.order_by(Lead.updated_at.desc()).all()
    results = []
    for l in leads:
        lead_out = LeadOut.model_validate(l)
        lead_out.company_name = l.company.company_name if l.company else None
        lead_out.company_code = l.company.company_code if l.company else None
        lead_out.activities_count = len(l.activities)
        lead_out.tasks_count = len(l.tasks)
        lead_out.opportunities_count = len(l.opportunities)
        results.append(lead_out)
    return results

@router.get("/{lead_id}", response_model=LeadDetailOut)
def get_lead_detail(lead_id: int, db: Session = Depends(get_db)):
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    company = lead.company
    activities = db.query(Activity).filter(Activity.lead_id == lead_id).order_by(Activity.activity_date.desc()).all()
    tasks = db.query(Task).filter(Task.lead_id == lead_id).order_by(Task.due_date.asc()).all()
    opps = db.query(Opportunity).filter(Opportunity.lead_id == lead_id).all()

    lead_out = LeadDetailOut.model_validate(lead)
    lead_out.company_name = company.company_name if company else None
    lead_out.company_code = company.company_code if company else None
    lead_out.activities_count = len(activities)
    lead_out.tasks_count = len(tasks)
    lead_out.opportunities_count = len(opps)

    if company:
        lead_out.company_details = {
            "id": company.id,
            "company_name": company.company_name,
            "company_code": company.company_code,
            "website": company.website,
            "linkedin_url": company.linkedin_url,
            "industry": company.industry,
            "location": f"{company.city}, {company.country}",
            "health_score": company.account_health_score,
            "ai_summary": company.ai_summary
        }

    act_outs = []
    for a in activities:
        act_out = ActivityOut.model_validate(a)
        act_out.company_name = company.company_name if company else None
        act_out.lead_name = lead.full_name
        act_outs.append(act_out)

    task_outs = []
    for t in tasks:
        t_out = TaskOut.model_validate(t)
        t_out.lead_name = lead.full_name
        t_out.company_name = company.company_name if company else None
        task_outs.append(t_out)

    opp_outs = []
    for o in opps:
        o_out = OpportunityOut.model_validate(o)
        o_out.company_name = company.company_name if company else None
        o_out.lead_name = lead.full_name
        opp_outs.append(o_out)

    lead_out.recent_activities = act_outs
    lead_out.tasks = task_outs
    lead_out.opportunities = opp_outs

    return lead_out

@router.post("", response_model=LeadOut)
def create_lead(lead_in: LeadCreate, db: Session = Depends(get_db)):
    full_name = f"{lead_in.first_name} {lead_in.last_name}"
    new_lead = Lead(
        company_id=lead_in.company_id,
        first_name=lead_in.first_name,
        last_name=lead_in.last_name,
        full_name=full_name,
        designation=lead_in.designation,
        department=lead_in.department,
        linkedin_url=lead_in.linkedin_url,
        email=lead_in.email,
        phone=lead_in.phone,
        location=lead_in.location,
        relationship_stage=lead_in.relationship_stage,
        priority=lead_in.priority,
        notes=lead_in.notes,
        owner_id=lead_in.owner_id
    )
    db.add(new_lead)
    db.commit()
    db.refresh(new_lead)

    out = LeadOut.model_validate(new_lead)
    out.company_name = new_lead.company.company_name if new_lead.company else None
    out.company_code = new_lead.company.company_code if new_lead.company else None
    return out

@router.put("/{lead_id}", response_model=LeadOut)
def update_lead(lead_id: int, update_data: LeadUpdate, db: Session = Depends(get_db)):
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    data_dict = update_data.dict(exclude_unset=True)
    if "first_name" in data_dict or "last_name" in data_dict:
        fn = data_dict.get("first_name", lead.first_name)
        ln = data_dict.get("last_name", lead.last_name)
        lead.full_name = f"{fn} {ln}"

    for key, value in data_dict.items():
        setattr(lead, key, value)

    db.commit()
    db.refresh(lead)

    out = LeadOut.model_validate(lead)
    out.company_name = lead.company.company_name if lead.company else None
    out.company_code = lead.company.company_code if lead.company else None
    return out

@router.delete("/{lead_id}")
def delete_lead(lead_id: int, db: Session = Depends(get_db)):
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    db.delete(lead)
    db.commit()
    return {"status": "success", "message": f"Lead {lead_id} deleted successfully"}
