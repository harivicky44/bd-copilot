import datetime

from sqlalchemy.orm import Session

from backend.app.models.models import Company, Lead, Opportunity, Signal, utcnow


def _days_ago(value: datetime.datetime | None, now: datetime.datetime) -> int:
    if value is None:
        return 0
    return max(0, (now - value).days)


def get_intelligence_overview(db: Session, workspace_id: int):
    companies = (
        db.query(Company)
        .filter(
            Company.workspace_id == workspace_id,
            Company.deleted_at.is_(None),
        )
        .all()
    )
    signals = (
        db.query(Signal)
        .join(Company, Signal.company_id == Company.id)
        .filter(
            Signal.workspace_id == workspace_id,
            Company.deleted_at.is_(None),
        )
        .order_by(Signal.signal_date.desc())
        .all()
    )
    opportunities = (
        db.query(Opportunity)
        .join(Company, Opportunity.company_id == Company.id)
        .filter(
            Opportunity.workspace_id == workspace_id,
            Company.deleted_at.is_(None),
        )
        .all()
    )

    hiring_signals = [signal for signal in signals if signal.signal_type == "Hiring"]
    linkedin_signals = [signal for signal in signals if signal.signal_type != "Hiring"]
    now = utcnow()

    signals_by_company = {}
    for signal in signals:
        signals_by_company.setdefault(signal.company_id, signal)

    opportunities_by_company = {}
    for opportunity in opportunities:
        opportunities_by_company.setdefault(opportunity.company_id, opportunity)

    radar = []
    for company in companies:
        latest_signal = signals_by_company.get(company.id)
        opportunity = opportunities_by_company.get(company.id)
        available_scores = [
            value
            for value in (
                company.account_health_score,
                latest_signal.relevance_score if latest_signal else None,
            )
            if value is not None
        ]
        radar.append(
            {
                "company_id": company.id,
                "company_name": company.company_name,
                "company_code": company.company_code,
                "country": company.country or "Not recorded",
                "score": min(100, max(available_scores)) if available_scores else None,
                "fit_service": opportunity.opportunity_type if opportunity else None,
                "recent_signal": latest_signal.title if latest_signal else "No recent signal",
                "signal_days_ago": (
                    _days_ago(latest_signal.signal_date, now) if latest_signal else None
                ),
                "outreach_recommendation": (
                    "Review the latest recorded signal and existing contacts."
                    if latest_signal
                    else "Research the account and identify a relevant decision maker."
                ),
            }
        )
    radar.sort(
        key=lambda item: (item["score"] is not None, item["score"] or 0),
        reverse=True,
    )
    opportunity_radar = radar[:5]

    smart_recommendations = []
    for signal in signals[:3]:
        company = next((item for item in companies if item.id == signal.company_id), None)
        if company is None:
            continue
        smart_recommendations.append(
            {
                "id": len(smart_recommendations) + 1,
                "type": signal.signal_type,
                "title": signal.title,
                "action": "Review the signal and decide whether to create a follow-up task.",
                "target_company_id": company.id,
                "target_company_name": company.company_name,
                "confidence": f"{min(100, int(signal.relevance_score or 0))}%",
            }
        )

    week_ago = now - datetime.timedelta(days=7)
    active_hiring_studios = len({signal.company_id for signal in hiring_signals})
    new_signals_this_week = len(
        [
            signal
            for signal in signals
            if signal.signal_date is not None and signal.signal_date >= week_ago
        ]
    )
    high_health_accounts = len(
        [company for company in companies if (company.account_health_score or 0) >= 85]
    )
    country_counts = {}
    for company in companies:
        country = company.country or "Unknown"
        country_counts[country] = country_counts.get(country, 0) + 1
    top_country = (
        max(country_counts.items(), key=lambda item: item[1])[0]
        if country_counts
        else "No data"
    )

    if signals:
        today_summary = (
            f"{new_signals_this_week} workspace signals were recorded this week across "
            f"{len({signal.company_id for signal in signals})} accounts."
        )
    elif companies:
        today_summary = "No workspace signals have been recorded yet."
    else:
        today_summary = "No accounts or signals are available in this workspace."

    return {
        "today_summary": today_summary,
        "opportunity_radar": opportunity_radar,
        "hiring_signals": hiring_signals,
        "linkedin_signals": linkedin_signals,
        "smart_recommendations": smart_recommendations,
        "market_stats": {
            "active_hiring_studios": active_hiring_studios,
            "new_signals_this_week": new_signals_this_week,
            "stored_health_accounts": high_health_accounts,
            "health_basis": "Stored account health scores, not a calculated fit score",
            "top_market": top_country,
        },
    }


def process_natural_language_search(query_text: str, db: Session, workspace_id: int):
    q = query_text.lower()
    companies = (
        db.query(Company)
        .filter(
            Company.workspace_id == workspace_id,
            Company.deleted_at.is_(None),
        )
        .all()
    )
    leads = (
        db.query(Lead)
        .filter(Lead.workspace_id == workspace_id, Lead.deleted_at.is_(None))
        .all()
    )
    signals = (
        db.query(Signal)
        .join(Company, Signal.company_id == Company.id)
        .filter(
            Signal.workspace_id == workspace_id,
            Company.deleted_at.is_(None),
        )
        .all()
    )

    matched_companies = []
    matched_leads = []
    matched_signals = []
    ai_interpretation = ""

    if "hiring" in q or "compositor" in q or "producer" in q:
        ai_interpretation = "Filtered workspace records with recorded hiring signals."
        matched_signals = [signal for signal in signals if signal.signal_type == "Hiring"]
        matched_company_ids = {signal.company_id for signal in matched_signals}
        matched_companies = [company for company in companies if company.id in matched_company_ids]
    elif "uk" in q or "london" in q:
        ai_interpretation = "Showing workspace companies and leads with a recorded United Kingdom location."
        matched_companies = [
            company
            for company in companies
            if (company.country or "").lower() in {"united kingdom", "uk", "great britain"}
        ]
        matched_leads = [
            lead
            for lead in leads
            if "london" in (lead.location or "").lower()
            or "uk" in (lead.location or "").lower()
        ]
    elif "ai" in q or "commercial" in q:
        ai_interpretation = "Identified workspace accounts with recorded opportunities in the requested service area."
        opportunity_company_ids = {
            opportunity.company_id
            for opportunity in opportunities
            if any(
                term in (opportunity.opportunity_type or "").lower()
                for term in ("commercial", "ai")
            )
        }
        matched_companies = [
            company for company in companies if company.id in opportunity_company_ids
        ]
    elif "30 days" in q or "follow" in q or "uncontacted" in q:
        ai_interpretation = "Workspace accounts and leads currently recorded in a follow-up or conversation stage."
        matched_leads = [
            lead for lead in leads if lead.relationship_stage in ["Follow-up", "In Conversation"]
        ]
        matched_companies = [
            company for company in companies if company.relationship_status in ["Follow-up", "Active"]
        ]
    else:
        ai_interpretation = f"Search results matching '{query_text}' within the current workspace."
        matched_companies = [
            company
            for company in companies
            if q in company.company_name.lower()
            or (company.company_code and q in company.company_code.lower())
        ]
        matched_leads = [
            lead
            for lead in leads
            if q in lead.full_name.lower() or q in lead.designation.lower()
        ]

    return {
        "query": query_text,
        "ai_interpretation": ai_interpretation,
        "matched_companies": matched_companies,
        "matched_leads": matched_leads,
        "matched_signals": matched_signals,
    }
