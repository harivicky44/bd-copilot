from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_
from backend.app.database import get_db
from backend.app.models.models import Company, Lead, Opportunity, Activity, Signal
from backend.app.schemas.schemas import CompanyOut, CompanyDetailOut, CompanyCreate, CompanyUpdate, LeadOut, OpportunityOut, ActivityOut

router = APIRouter(prefix="/companies", tags=["Companies & Accounts"])

@router.get("", response_model=List[CompanyOut])
def get_companies(
    priority: Optional[str] = Query(None, description="Filter by priority"),
    relationship_status: Optional[str] = Query(None, description="Filter by status"),
    country: Optional[str] = Query(None, description="Filter by country"),
    search: Optional[str] = Query(None, description="Search by name or code"),
    db: Session = Depends(get_db)
):
    query = db.query(Company)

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
                Company.industry.ilike(s)
            )
        )

    companies = query.order_by(Company.account_health_score.desc()).all()
    results = []
    for c in companies:
        c_out = CompanyOut.model_validate(c)
        c_out.decision_makers_count = len(c.leads)
        c_out.active_opportunities_count = len([o for o in c.opportunities if o.status == "Active"])
        c_out.signals_count = len(c.signals)
        results.append(c_out)
    return results

@router.get("/{company_id}", response_model=CompanyDetailOut)
def get_company_detail(company_id: int, db: Session = Depends(get_db)):
    company = db.query(Company).filter(Company.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    leads = db.query(Lead).filter(Lead.company_id == company_id).order_by(Lead.priority.asc()).all()
    opps = db.query(Opportunity).filter(Opportunity.company_id == company_id).all()
    activities = db.query(Activity).filter(Activity.company_id == company_id).order_by(Activity.activity_date.desc()).all()
    signals = db.query(Signal).filter(Signal.company_id == company_id).order_by(Signal.signal_date.desc()).all()

    lead_outs = []
    for l in leads:
        lo = LeadOut.model_validate(l)
        lo.company_name = company.company_name
        lo.company_code = company.company_code
        lead_outs.append(lo)

    opp_outs = []
    for o in opps:
        oo = OpportunityOut.model_validate(o)
        oo.company_name = company.company_name
        opp_outs.append(oo)

    act_outs = []
    for a in activities:
        ao = ActivityOut.model_validate(a)
        ao.company_name = company.company_name
        act_outs.append(ao)

    signal_dicts = []
    for s in signals:
        signal_dicts.append({
            "id": s.id,
            "signal_type": s.signal_type,
            "title": s.title,
            "description": s.description,
            "source_url": s.source_url,
            "relevance_score": s.relevance_score,
            "signal_date": s.signal_date.isoformat() if s.signal_date else None
        })

    # Business Fit Matrix matching reference image
    fit_matrix = [
        {"service": "Traditional VFX (Roto/Paint/Comp)", "score": 95, "confidence": "High", "stars": 5, "reason": "Consistent commercial clean-up and high-volume compositing demand with tight turnaround."},
        {"service": "3D Asset Creation", "score": 88, "confidence": "High", "stars": 4.5, "reason": "Requires high-fidelity photorealistic product modeling and environment asset generation."},
        {"service": "AI Commercial Production", "score": 84, "confidence": "High", "stars": 4, "reason": "Actively developing AI concepting pipelines for pitch animatics and style frames."},
        {"service": "2D / 3D Animation", "score": 72, "confidence": "Medium", "stars": 3.5, "reason": "Periodic demand for broadcast animated commercials and motion design."},
        {"service": "VR / XR Production", "score": 55, "confidence": "Medium", "stars": 3, "reason": "Occasional virtual production asset requests; currently secondary focus."}
    ]

    top_opportunity_areas = [
        {
            "rank": 1,
            "title": "Commercial VFX",
            "fit_score": 95,
            "brief": "High outsourcing potential for premium commercial projects.",
            "approach": "Position Demo Studio as seamless overnight overflow partner."
        },
        {
            "rank": 2,
            "title": "3D Asset Creation",
            "fit_score": 88,
            "brief": "Product SKU environments & digital assets.",
            "approach": "Share interactive turntable demo and Houdini asset breakdown."
        },
        {
            "rank": 3,
            "title": "AI Production",
            "fit_score": 84,
            "brief": "AI-assisted commercials & concept development.",
            "approach": "Offer 2-day exploratory moodboard pilot to prove fidelity."
        }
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
def create_company(company_in: CompanyCreate, db: Session = Depends(get_db)):
    new_comp = Company(**company_in.dict())
    db.add(new_comp)
    db.commit()
    db.refresh(new_comp)
    return CompanyOut.model_validate(new_comp)

@router.put("/{company_id}", response_model=CompanyOut)
def update_company(company_id: int, update_data: CompanyUpdate, db: Session = Depends(get_db)):
    comp = db.query(Company).filter(Company.id == company_id).first()
    if not comp:
        raise HTTPException(status_code=404, detail="Company not found")

    for key, value in update_data.dict(exclude_unset=True).items():
        setattr(comp, key, value)

    db.commit()
    db.refresh(comp)
    return CompanyOut.model_validate(comp)

@router.delete("/{company_id}")
def delete_company(company_id: int, db: Session = Depends(get_db)):
    comp = db.query(Company).filter(Company.id == company_id).first()
    if not comp:
        raise HTTPException(status_code=404, detail="Company not found")
    db.delete(comp)
    db.commit()
    return {"status": "success", "message": f"Company {company_id} deleted successfully"}
