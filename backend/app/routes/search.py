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
        location = ", ".join(part for part in (company.city, company.country) if part)
        health = (
            f"Health: {company.account_health_score}%"
            if company.account_health_score is not None
            else "Health: not assessed"
        )
        results.append(
            GlobalSearchResult(
                type="company",
                id=company.id,
                title=company.company_name,
                subtitle=f"Code: {company.company_code or 'N/A'} • {location or 'Location not recorded'} • {health}",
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
            if lead.company
            and lead.company.workspace_id == ctx.workspace.id
            and lead.company.deleted_at is None
            else "Company not available"
        )
        results.append(
            GlobalSearchResult(
                type="lead",
                id=lead.id,
                title=lead.full_name,
                subtitle=f"{lead.designation} @ {company_name} • Stage: {lead.relationship_stage or 'Not recorded'}",
                badge="Lead",
                route=f"#relationships?id={lead.id}",
            )
        )

    opps = (
        scoped_query(db, Opportunity, ctx)
        .join(Company, Opportunity.company_id == Company.id)
        .filter(
            Company.workspace_id == ctx.workspace.id,
            Company.deleted_at.is_(None),
            or_(
                Opportunity.title.ilike(term),
                Opportunity.opportunity_type.ilike(term),
                Opportunity.subtype.ilike(term),
            ),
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
        subtitle_parts = [
            (
                f"{opp.currency} {opp.estimated_value:,.2f}"
                if opp.estimated_value is not None and opp.currency
                else (
                    f"{opp.estimated_value:,.2f} (currency not recorded)"
                    if opp.estimated_value is not None
                    else "Value not recorded"
                )
            ),
            opp.opportunity_type or "Service not recorded",
            company_name or "Company not available",
            opp.stage or "Stage not recorded",
        ]
        results.append(
            GlobalSearchResult(
                type="opportunity",
                id=opp.id,
                title=opp.title,
                subtitle=" • ".join(subtitle_parts),
                badge="Opportunity",
                route=f"#accounts?id={opp.company_id}&tab=opportunities",
            )
        )

    return results
