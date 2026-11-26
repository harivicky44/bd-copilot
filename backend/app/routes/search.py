from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.database import get_db
from backend.app.models.models import Company, Lead, Opportunity
from backend.app.schemas.schemas import GlobalSearchResult
from backend.app.services.workspace_scope import scoped_query

router = APIRouter(prefix="/search", tags=["Global Search"])


@router.get("", response_model=List[GlobalSearchResult])
def global_search(
    q: str = Query(..., min_length=1, description="Search term"),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    results = []
    term = f"%{q}%"

    companies = (
        scoped_query(db, Company, ctx)
        .filter(
            or_(
                Company.company_name.ilike(term),
                Company.company_code.ilike(term),
                Company.city.ilike(term),
                Company.country.ilike(term),
            )
        )
        .limit(5)
        .all()
    )
    for company in companies:
        results.append(
            GlobalSearchResult(
                type="company",
                id=company.id,
                title=company.company_name,
                subtitle=f"Code: {company.company_code or 'N/A'} • {company.city}, {company.country} • Health: {company.account_health_score}%",
                badge="Company",
                route=f"#accounts?id={company.id}",
            )
        )

    leads = (
        scoped_query(db, Lead, ctx)
        .filter(
            or_(
                Lead.full_name.ilike(term),
                Lead.first_name.ilike(term),
                Lead.last_name.ilike(term),
                Lead.designation.ilike(term),
                Lead.email.ilike(term),
            )
        )
        .limit(6)
        .all()
    )
    for lead in leads:
        company_name = (
            lead.company.company_name
            if lead.company and lead.company.workspace_id == ctx.workspace.id
            else "Independent"
        )
        results.append(
            GlobalSearchResult(
                type="lead",
                id=lead.id,
                title=lead.full_name,
                subtitle=f"{lead.designation} @ {company_name} • Stage: {lead.relationship_stage}",
                badge="Lead",
                route=f"#relationships?id={lead.id}",
            )
        )

    opps = (
        scoped_query(db, Opportunity, ctx)
        .filter(
            or_(
                Opportunity.title.ilike(term),
                Opportunity.opportunity_type.ilike(term),
                Opportunity.subtype.ilike(term),
            )
        )
        .limit(4)
        .all()
    )
    for opp in opps:
        company_name = (
            opp.company.company_name
            if opp.company and opp.company.workspace_id == ctx.workspace.id
            else ""
        )
        results.append(
            GlobalSearchResult(
                type="opportunity",
                id=opp.id,
                title=opp.title,
                subtitle=f"${opp.estimated_value:,.0f} • {opp.opportunity_type} @ {company_name} • {opp.stage}",
                badge="Opportunity",
                route=f"#accounts?id={opp.company_id}&tab=opportunities",
            )
        )

    return results
