"""Evidence-based company assessment with no fabricated fit scores."""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from backend.app.models.models import Activity, Company, Lead, Opportunity, Setting, Signal


def get_configured_services(db: Session, workspace_id: int) -> list[str]:
    row = (
        db.query(Setting)
        .filter(Setting.workspace_id == workspace_id, Setting.key == "service_portfolio")
        .first()
    )
    if row is None:
        return []
    try:
        values = json.loads(row.value_json)
    except (TypeError, ValueError):
        return []
    if not isinstance(values, list):
        return []
    names = []
    for item in values:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict):
            name = item.get("name") or item.get("title")
            if name:
                names.append(str(name))
    return [name.strip() for name in names if name and name.strip()]


def _pipeline_summary(opportunities) -> dict:
    by_currency = {}
    uncurrencied = 0.0
    for opportunity in opportunities:
        value = opportunity.estimated_value
        if value is None:
            continue
        if opportunity.currency:
            by_currency[opportunity.currency] = (
                by_currency.get(opportunity.currency, 0.0) + float(value)
            )
        else:
            uncurrencied += float(value)
    mixed = uncurrencied > 0 or len(by_currency) > 1
    pipeline_value = None
    pipeline_currency = None
    if not mixed and len(by_currency) == 1:
        pipeline_currency, pipeline_value = next(iter(by_currency.items()))
        pipeline_value = round(pipeline_value, 2)
    elif not mixed and not by_currency:
        pipeline_value = 0.0
    return {
        "pipeline_value": pipeline_value,
        "pipeline_currency": pipeline_currency,
        "pipeline_by_currency": {
            code: round(value, 2) for code, value in by_currency.items()
        },
        "pipeline_mixed_currency": mixed,
    }


def build_company_assessment(db: Session, workspace_id: int, company: Company) -> dict:
    decision_makers = (
        db.query(Lead)
        .filter(
            Lead.workspace_id == workspace_id,
            Lead.company_id == company.id,
            Lead.deleted_at.is_(None),
        )
        .all()
    )
    activities = (
        db.query(Activity)
        .filter(Activity.workspace_id == workspace_id, Activity.company_id == company.id)
        .all()
    )
    signals = (
        db.query(Signal)
        .filter(Signal.workspace_id == workspace_id, Signal.company_id == company.id)
        .all()
    )
    opportunities = (
        db.query(Opportunity)
        .filter(Opportunity.workspace_id == workspace_id, Opportunity.company_id == company.id)
        .all()
    )

    configured = get_configured_services(db, workspace_id)
    actual_types = []
    for opportunity in opportunities:
        if opportunity.opportunity_type and opportunity.opportunity_type not in actual_types:
            actual_types.append(opportunity.opportunity_type)

    matrix = []
    for service in configured + [
        service for service in actual_types if service not in configured
    ]:
        matching = [opp for opp in opportunities if opp.opportunity_type == service]
        if not matching:
            continue
        open_matching = [opp for opp in matching if opp.status == "Active"]
        won_matching = [opp for opp in matching if opp.status == "Won"]
        pipeline = _pipeline_summary(open_matching)
        matrix.append(
            {
                "service": service,
                "opportunity_count": len(matching),
                "open_opportunity_count": len(open_matching),
                "won_opportunity_count": len(won_matching),
                **pipeline,
                "assessment": "rule_based",
                "rationale": (
                    f"Based on {len(matching)} recorded opportunity(ies) for this service; "
                    "no external fit score or independent verification is available."
                ),
            }
        )

    top_opportunities = []
    for index, opportunity in enumerate(
        sorted(
            opportunities,
            key=lambda item: (item.estimated_value is not None, item.estimated_value or 0),
            reverse=True,
        )[:5],
        start=1,
    ):
        top_opportunities.append(
            {
                "rank": index,
                "opportunity_id": opportunity.id,
                "title": opportunity.title,
                "opportunity_type": opportunity.opportunity_type,
                "estimated_value": opportunity.estimated_value,
                "currency": opportunity.currency,
                "stage": opportunity.stage,
                "status": opportunity.status,
                "brief": (
                    f"{opportunity.stage or 'Stage not recorded'} • "
                    f"{opportunity.status or 'Status not recorded'}"
                ),
            }
        )

    has_evidence = bool(opportunities or activities or signals or decision_makers)
    status = "rule_based" if matrix else "insufficient_data"
    if has_evidence and not matrix:
        note = (
            "Company attributes and CRM records exist, but no service-tagged "
            "opportunity is available for a service assessment."
        )
    elif not has_evidence:
        note = "Insufficient CRM evidence for a company assessment."
    else:
        note = (
            "Rule-based assessment from the workspace service portfolio and recorded "
            "opportunities. It is not an externally verified fit score."
        )

    return {
        "assessment_status": status,
        "assessment_note": note,
        "fit_matrix": matrix,
        "top_opportunity_areas": top_opportunities,
    }
