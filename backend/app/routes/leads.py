from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import (
    ensure_can_delete_record,
    ensure_can_update_record,
    require_permission,
)
from backend.app.auth.roles import CRM_CREATE
from backend.app.database import get_db
from backend.app.models.models import Activity, Company, Lead, Opportunity, Task
from backend.app.schemas.schemas import (
    ActivityOut,
    LeadCreate,
    LeadDetailOut,
    LeadOut,
    LeadUpdate,
    OpportunityOut,
    TaskOut,
)
from backend.app.services.workspace_scope import (
    ensure_no_foreign_lead_children,
    get_company_or_404,
    get_lead_or_404,
    scoped_query,
    validate_assignee,
)

router = APIRouter(prefix="/leads", tags=["Leads & Relationships"])


@router.get("", response_model=List[LeadOut])
def get_leads(
    stage: Optional[str] = Query(None, description="Filter by relationship stage"),
    country: Optional[str] = Query(None, description="Filter by country"),
    company_id: Optional[int] = Query(None, description="Filter by company ID"),
    priority: Optional[str] = Query(None, description="Filter by priority"),
    search: Optional[str] = Query(None, description="Search by name, title, company"),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    query = scoped_query(db, Lead, ctx)
    needs_company_join = bool(country or search)
    if needs_company_join:
        query = query.join(Company, Lead.company_id == Company.id).filter(
            Company.workspace_id == ctx.workspace.id
        )

    if stage and stage.lower() != "all":
        # Handle stage mapping like "in_conversation" -> "In Conversation"
        stage_clean = stage.replace("_", " ").title()
        if stage_clean.lower() == "follow up":
            stage_clean = "Follow-up"
        query = query.filter(Lead.relationship_stage.ilike(f"%{stage_clean}%"))

    if company_id:
        query = query.filter(Lead.company_id == company_id)

    if country:
        query = query.filter(Company.country.ilike(f"%{country}%"))

    if priority:
        query = query.filter(Lead.priority.ilike(f"%{priority}%"))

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

    leads = query.order_by(Lead.updated_at.desc()).all()
    results = []
    for lead in leads:
        lead_out = LeadOut.model_validate(lead)
        same_workspace_company = (
            lead.company
            if lead.company and lead.company.workspace_id == ctx.workspace.id
            else None
        )
        lead_out.company_name = same_workspace_company.company_name if same_workspace_company else None
        lead_out.company_code = same_workspace_company.company_code if same_workspace_company else None
        lead_out.activities_count = (
            db.query(Activity)
            .filter(Activity.workspace_id == ctx.workspace.id, Activity.lead_id == lead.id)
            .count()
        )
        lead_out.tasks_count = (
            db.query(Task)
            .filter(Task.workspace_id == ctx.workspace.id, Task.lead_id == lead.id)
            .count()
        )
        lead_out.opportunities_count = (
            db.query(Opportunity)
            .filter(
                Opportunity.workspace_id == ctx.workspace.id,
                Opportunity.lead_id == lead.id,
            )
            .count()
        )
        results.append(lead_out)
    return results


@router.get("/{lead_id}", response_model=LeadDetailOut)
def get_lead_detail(
    lead_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    lead = get_lead_or_404(db, ctx, lead_id)
    company = (
        lead.company
        if lead.company and lead.company.workspace_id == ctx.workspace.id
        else None
    )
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
            "ai_summary": company.ai_summary,
        }

    act_outs = []
    for activity in activities:
        act_out = ActivityOut.model_validate(activity)
        act_out.company_name = company.company_name if company else None
        act_out.lead_name = lead.full_name
        act_outs.append(act_out)

    task_outs = []
    for task in tasks:
        task_out = TaskOut.model_validate(task)
        task_out.lead_name = lead.full_name
        task_out.company_name = company.company_name if company else None
        task_outs.append(task_out)

    opp_outs = []
    for opp in opps:
        opp_out = OpportunityOut.model_validate(opp)
        opp_out.company_name = company.company_name if company else None
        opp_out.lead_name = lead.full_name
        opp_outs.append(opp_out)

    lead_out.recent_activities = act_outs
    lead_out.tasks = task_outs
    lead_out.opportunities = opp_outs
    return lead_out


@router.post("", response_model=LeadOut)
def create_lead(
    lead_in: LeadCreate,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    company = get_company_or_404(db, ctx, lead_in.company_id)
    data = lead_in.model_dump()
    requested_owner_id = data.pop("owner_id", None)
    data.pop("company_id", None)
    data.pop("full_name", None)
    owner_id = validate_assignee(db, ctx, requested_owner_id)

    new_lead = Lead(
        **data,
        company_id=company.id,
        full_name=f"{lead_in.first_name} {lead_in.last_name}",
        owner_id=owner_id,
        workspace_id=ctx.workspace.id,
        created_by_user_id=ctx.user.id,
    )
    db.add(new_lead)
    db.commit()
    db.refresh(new_lead)

    out = LeadOut.model_validate(new_lead)
    out.company_name = company.company_name
    out.company_code = company.company_code
    return out


@router.put("/{lead_id}", response_model=LeadOut)
def update_lead(
    lead_id: int,
    update_data: LeadUpdate,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    lead = get_lead_or_404(db, ctx, lead_id)
    ensure_can_update_record(ctx, lead)

    data = update_data.model_dump(exclude_unset=True)
    if "company_id" in data:
        if data["company_id"] is None:
            raise HTTPException(
                status_code=422,
                detail="company_id cannot be null.",
            )
        get_company_or_404(db, ctx, data["company_id"])

    if "first_name" in data or "last_name" in data:
        first_name = data.get("first_name", lead.first_name)
        last_name = data.get("last_name", lead.last_name)
        lead.full_name = f"{first_name} {last_name}"

    for key, value in data.items():
        setattr(lead, key, value)

    db.commit()
    db.refresh(lead)

    out = LeadOut.model_validate(lead)
    same_workspace_company = (
        lead.company
        if lead.company and lead.company.workspace_id == ctx.workspace.id
        else None
    )
    out.company_name = same_workspace_company.company_name if same_workspace_company else None
    out.company_code = same_workspace_company.company_code if same_workspace_company else None
    return out


@router.delete("/{lead_id}")
def delete_lead(
    lead_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    lead = get_lead_or_404(db, ctx, lead_id)
    ensure_can_delete_record(ctx)
    ensure_no_foreign_lead_children(db, ctx, lead_id)
    db.delete(lead)
    db.commit()
    return {"status": "success", "message": f"Lead {lead_id} deleted successfully"}
