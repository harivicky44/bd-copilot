from typing import List, Optional

from fastapi import APIRouter, Depends, Query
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
from backend.app.models.models import Activity, Company, Lead, Opportunity, Signal
from backend.app.schemas.schemas import (
    ActivityOut,
    CompanyCreate,
    CompanyDetailOut,
    CompanyOut,
    CompanyUpdate,
    LeadOut,
    OpportunityOut,
)
from backend.app.services.workspace_scope import (
    ensure_no_foreign_company_children,
    get_company_or_404,
    scoped_query,
)

router = APIRouter(prefix="/companies", tags=["Companies & Accounts"])


@router.get("", response_model=List[CompanyOut])
def get_companies(
    priority: Optional[str] = Query(None, description="Filter by priority"),
    relationship_status: Optional[str] = Query(None, description="Filter by status"),
    country: Optional[str] = Query(None, description="Filter by country"),
    search: Optional[str] = Query(None, description="Search by name or code"),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    query = scoped_query(db, Company, ctx)

    if priority:
        query = query.filter(Company.priority.ilike(f"%{priority}%"))

    if relationship_status and relationship_status.lower() != "all":
        query = query.filter(Company.relationship_status.ilike(f"%{relationship_status}%"))

    if country:
        query = query.filter(Company.country.ilike(f"%{country}%"))

    if search:
        s = f"%{search}%"
        query = query.filter(
            or_(
                Company.company_name.ilike(s),
                Company.company_code.ilike(s),
                Company.city.ilike(s),
                Company.country.ilike(s),
                Company.industry.ilike(s),
            )
        )

    companies = query.order_by(Company.account_health_score.desc()).all()
    results = []
    for c in companies:
        c_out = CompanyOut.model_validate(c)
        c_out.decision_makers_count = (
            db.query(Lead)
            .filter(Lead.workspace_id == ctx.workspace.id, Lead.company_id == c.id)
            .count()
        )
        c_out.active_opportunities_count = (
            db.query(Opportunity)
            .filter(
                Opportunity.workspace_id == ctx.workspace.id,
                Opportunity.company_id == c.id,
                Opportunity.status == "Active",
            )
            .count()
        )
        c_out.signals_count = (
            db.query(Signal)
            .filter(Signal.workspace_id == ctx.workspace.id, Signal.company_id == c.id)
            .count()
        )
        results.append(c_out)
    return results


@router.get("/{company_id}", response_model=CompanyDetailOut)
def get_company_detail(
    company_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    company = get_company_or_404(db, ctx, company_id)

    leads = (
        scoped_query(db, Lead, ctx)
        .filter(Lead.company_id == company.id)
        .order_by(Lead.priority.asc())
        .all()
    )
    opps = (
        scoped_query(db, Opportunity, ctx)
        .filter(Opportunity.company_id == company.id)
        .all()
    )
    activities = (
        scoped_query(db, Activity, ctx)
        .filter(Activity.company_id == company.id)
        .order_by(Activity.activity_date.desc())
        .all()
    )
    signals = (
        scoped_query(db, Signal, ctx)
        .filter(Signal.company_id == company.id)
        .order_by(Signal.signal_date.desc())
        .all()
    )

    lead_outs = []
    for lead in leads:
        lead_out = LeadOut.model_validate(lead)
        lead_out.company_name = company.company_name
        lead_out.company_code = company.company_code
        lead_outs.append(lead_out)

    opp_outs = []
    for opp in opps:
        opp_out = OpportunityOut.model_validate(opp)
        opp_out.company_name = company.company_name
        opp_outs.append(opp_out)

    act_outs = []
    for activity in activities:
        act_out = ActivityOut.model_validate(activity)
        act_out.company_name = company.company_name
        act_outs.append(act_out)

    signal_dicts = []
    for signal in signals:
        signal_dicts.append(
            {
                "id": signal.id,
                "signal_type": signal.signal_type,
                "title": signal.title,
                "description": signal.description,
                "source_url": signal.source_url,
                "relevance_score": signal.relevance_score,
                "signal_date": signal.signal_date.isoformat() if signal.signal_date else None,
            }
        )

    # These are workspace-independent scorecards, not records from another tenant.
    fit_matrix = [
        {"service": "Traditional VFX (Roto/Paint/Comp)", "score": 95, "confidence": "High", "stars": 5, "reason": "Consistent commercial clean-up and high-volume compositing demand with tight turnaround."},
        {"service": "3D Asset Creation", "score": 88, "confidence": "High", "stars": 4.5, "reason": "Requires high-fidelity photorealistic product modeling and environment asset generation."},
        {"service": "AI Commercial Production", "score": 84, "confidence": "High", "stars": 4, "reason": "Actively developing AI concepting pipelines for pitch animatics and style frames."},
        {"service": "2D / 3D Animation", "score": 72, "confidence": "Medium", "stars": 3.5, "reason": "Periodic demand for broadcast animated commercials and motion design."},
        {"service": "VR / XR Production", "score": 55, "confidence": "Medium", "stars": 3, "reason": "Occasional virtual production asset requests; currently secondary focus."},
    ]
    top_opportunity_areas = [
        {"rank": 1, "title": "Commercial VFX", "fit_score": 95, "brief": "High outsourcing potential for premium commercial projects.", "approach": "Position Demo Studio as seamless overnight overflow partner."},
        {"rank": 2, "title": "3D Asset Creation", "fit_score": 88, "brief": "Product SKU environments & digital assets.", "approach": "Share interactive turntable demo and Houdini asset breakdown."},
        {"rank": 3, "title": "AI Production", "fit_score": 84, "brief": "AI-assisted commercials & concept development.", "approach": "Offer 2-day exploratory moodboard pilot to prove fidelity."},
    ]

    c_detail = CompanyDetailOut.model_validate(company)
    c_detail.decision_makers = lead_outs
    c_detail.opportunities = opp_outs
    c_detail.activities = act_outs
    c_detail.recent_signals = signal_dicts
    c_detail.fit_matrix = fit_matrix
    c_detail.top_opportunity_areas = top_opportunity_areas
    c_detail.decision_makers_count = len(lead_outs)
    c_detail.active_opportunities_count = len([o for o in opps if o.status == "Active"])
    c_detail.signals_count = len(signal_dicts)
    return c_detail


@router.post("", response_model=CompanyOut)
def create_company(
    company_in: CompanyCreate,
    ctx: RequestContext = Depends(require_permission(CRM_CREATE)),
    db: Session = Depends(get_db),
):
    new_comp = Company(
        **company_in.model_dump(),
        workspace_id=ctx.workspace.id,
        owner_id=ctx.user.id,
        created_by_user_id=ctx.user.id,
    )
    db.add(new_comp)
    db.commit()
    db.refresh(new_comp)
    return CompanyOut.model_validate(new_comp)


@router.put("/{company_id}", response_model=CompanyOut)
def update_company(
    company_id: int,
    update_data: CompanyUpdate,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    comp = get_company_or_404(db, ctx, company_id)
    ensure_can_update_record(ctx, comp)

    for key, value in update_data.model_dump(exclude_unset=True).items():
        setattr(comp, key, value)

    db.commit()
    db.refresh(comp)
    return CompanyOut.model_validate(comp)


@router.delete("/{company_id}")
def delete_company(
    company_id: int,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    comp = get_company_or_404(db, ctx, company_id)
    ensure_can_delete_record(ctx)
    ensure_no_foreign_company_children(db, ctx, company_id)
    db.delete(comp)
    db.commit()
    return {"status": "success", "message": f"Company {company_id} deleted successfully"}
