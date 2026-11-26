from typing import List
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_
from backend.app.database import get_db
from backend.app.models.models import Lead, Company, Opportunity, Activity
from backend.app.schemas.schemas import GlobalSearchResult

router = APIRouter(prefix="/search", tags=["Global Search"])

@router.get("", response_model=List[GlobalSearchResult])
def global_search(
    q: str = Query(..., min_length=1, description="Search term"),
    db: Session = Depends(get_db)
):
    results = []
    term = f"%{q}%"

    # Search Companies
    companies = db.query(Company).filter(
        or_(
            Company.company_name.ilike(term),
            Company.company_code.ilike(term),
            Company.city.ilike(term),
            Company.country.ilike(term)
        )
    ).limit(5).all()

    for c in companies:
        results.append(GlobalSearchResult(
            type="company",
            id=c.id,
            title=c.company_name,
            subtitle=f"Code: {c.company_code or 'N/A'} • {c.city}, {c.country} • Health: {c.account_health_score}%",
            badge="Company",
            route=f"#accounts?id={c.id}"
        ))

    # Search Leads
    leads = db.query(Lead).filter(
        or_(
            Lead.full_name.ilike(term),
            Lead.first_name.ilike(term),
            Lead.last_name.ilike(term),
            Lead.designation.ilike(term),
            Lead.email.ilike(term)
        )
    ).limit(6).all()

    for l in leads:
        comp_name = l.company.company_name if l.company else "Independent"
        results.append(GlobalSearchResult(
            type="lead",
            id=l.id,
            title=l.full_name,
            subtitle=f"{l.designation} @ {comp_name} • Stage: {l.relationship_stage}",
            badge="Lead",
            route=f"#relationships?id={l.id}"
        ))

    # Search Opportunities
    opps = db.query(Opportunity).filter(
        or_(
            Opportunity.title.ilike(term),
            Opportunity.opportunity_type.ilike(term),
            Opportunity.subtype.ilike(term)
        )
    ).limit(4).all()

    for o in opps:
        comp_name = o.company.company_name if o.company else ""
        results.append(GlobalSearchResult(
            type="opportunity",
            id=o.id,
            title=o.title,
            subtitle=f"${o.estimated_value:,.0f} • {o.opportunity_type} @ {comp_name} • {o.stage}",
            badge="Opportunity",
            route=f"#accounts?id={o.company_id}&tab=opportunities"
        ))

    return results
