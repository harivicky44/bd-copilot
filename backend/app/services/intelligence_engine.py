from sqlalchemy.orm import Session
from backend.app.models.models import Company, Signal, Lead, Opportunity

def get_intelligence_overview(db: Session):
    # Retrieve top ranked accounts for Opportunity Radar
    companies = db.query(Company).all()
    signals = db.query(Signal).order_by(Signal.signal_date.desc()).all()

    hiring_signals = [s for s in signals if s.signal_type == "Hiring"]
    linkedin_signals = [s for s in signals if s.signal_type != "Hiring"]

    opportunity_radar = [
        {
            "company_id": 1,
            "company_name": "Demo Studio Alpha",
            "company_code": "DEMO01",
            "country": "United Kingdom",
            "score": 97,
            "fit_service": "Commercial VFX / AI Commercial",
            "recent_signal": "Hiring Commercial VFX Supervisor",
            "signal_days_ago": 3,
            "outreach_recommendation": "Pitch AI commercial hybrid workflow & senior compositing capacity."
        },
        {
            "company_id": 2,
            "company_name": "Demo Studio Bravo",
            "company_code": "DEMO02",
            "country": "United Kingdom",
            "score": 92,
            "fit_service": "Compositing & Roto Overflow",
            "recent_signal": "Hiring Senior Compositors (2 Openings)",
            "signal_days_ago": 2,
            "outreach_recommendation": "Send follow-up message to Demo Contact 01 referencing September commercial kickoff."
        },
        {
            "company_id": 3,
            "company_name": "Demo Studio Charlie",
            "company_code": "DEMO03",
            "country": "United States",
            "score": 88,
            "fit_service": "AI Product Film / 3D Assets",
            "recent_signal": "Nike 2025 Campaign Announced",
            "signal_days_ago": 5,
            "outreach_recommendation": "Share AI style-transfer demo reel with Demo Contact 09."
        },
        {
            "company_id": 4,
            "company_name": "Demo Studio Delta",
            "company_code": "DEMO04",
            "country": "United Kingdom",
            "score": 85,
            "fit_service": "Automotive CG / Rig Removal",
            "recent_signal": "Shared new automotive campaign breakdown",
            "signal_days_ago": 7,
            "outreach_recommendation": "Follow up on pending connection request with Demo Contact 03."
        },
        {
            "company_id": 5,
            "company_name": "Demo Studio Echo",
            "company_code": "DEMO05",
            "country": "United Kingdom",
            "score": 82,
            "fit_service": "Episodic Roto & Prep Roster",
            "recent_signal": "Episodic Division Expansion",
            "signal_days_ago": 4,
            "outreach_recommendation": "Prepare case studies for upcoming intro call with Demo Contact 10."
        }
    ]

    smart_recommendations = [
        {
            "id": 1,
            "type": "Hiring Action",
            "title": "Demo Studio Bravo is hiring 2 Senior Compositors in London",
            "action": "Position Demo Studio as an immediate external compositing overflow partner to alleviate delivery pressure without headcount overhead.",
            "target_company_id": 2,
            "target_company_name": "Demo Studio Bravo",
            "confidence": "98%"
        },
        {
            "id": 2,
            "type": "Campaign Signal",
            "title": "Demo Studio Alpha announced Q3 beverage brand campaign",
            "action": "Offer a rapid 2-day exploratory AI Concept & Styleframe pilot to Demo Contact 02 and Demo Contact 07.",
            "target_company_id": 1,
            "target_company_name": "Demo Studio Alpha",
            "confidence": "95%"
        },
        {
            "id": 3,
            "type": "Follow-up Signal",
            "title": "Canadian accounts uncontacted in 14+ days",
            "action": "Re-engage Demo Contact 04 (Demo Studio Hotel) and Demo Contact 05 (Demo Studio Golf) with updated rate cards and 3D asset showreels.",
            "target_company_id": 7,
            "target_company_name": "Demo Studio Golf",
            "confidence": "88%"
        }
    ]

    market_stats = {
        "active_hiring_studios": 6,
        "new_signals_this_week": 14,
        "high_fit_accounts": 12,
        "top_market": "United Kingdom (62% opportunity volume)"
    }

    return {
        "today_summary": "14 new company signals detected this week. Demo Studio Bravo and Demo Studio Alpha show the strongest outsourcing signals driven by London commercial hiring deadlines.",
        "opportunity_radar": opportunity_radar,
        "hiring_signals": hiring_signals,
        "linkedin_signals": linkedin_signals,
        "smart_recommendations": smart_recommendations,
        "market_stats": market_stats
    }

def process_natural_language_search(query_text: str, db: Session):
    q = query_text.lower()
    companies = db.query(Company).all()
    leads = db.query(Lead).all()
    signals = db.query(Signal).all()

    matched_companies = []
    matched_leads = []
    matched_signals = []
    ai_interpretation = ""

    if "hiring" in q or "compositor" in q or "producer" in q:
        ai_interpretation = "Filtered accounts with active hiring signals in compositing and production."
        matched_signals = [s for s in signals if s.signal_type == "Hiring"]
        matched_company_ids = {s.company_id for s in matched_signals}
        matched_companies = [c for c in companies if c.id in matched_company_ids]
    elif "uk" in q or "london" in q:
        ai_interpretation = "Showing United Kingdom creative studios and active leads."
        matched_companies = [c for c in companies if c.country == "United Kingdom"]
        matched_leads = [l for l in leads if "London" in l.location or "UK" in l.location]
    elif "ai" in q or "commercial" in q:
        ai_interpretation = "Identified accounts with AI Production and Commercial VFX opportunities."
        matched_companies = [c for c in companies if "Commercial" in (c.industry or "") or "Electric" in c.company_name or "Demo Studio Charlie" in c.company_name]
    elif "30 days" in q or "follow" in q or "uncontacted" in q:
        ai_interpretation = "Target accounts requiring re-engagement or follow-up."
        matched_leads = [l for l in leads if l.relationship_stage in ["Follow-up", "In Conversation"]]
        matched_companies = [c for c in companies if c.relationship_status in ["Follow-up", "Active"]]
    else:
        ai_interpretation = f"Search results matching '{query_text}' across companies and contacts."
        matched_companies = [c for c in companies if q in c.company_name.lower() or (c.company_code and q in c.company_code.lower())]
        matched_leads = [l for l in leads if q in l.full_name.lower() or q in l.designation.lower()]

    return {
        "query": query_text,
        "ai_interpretation": ai_interpretation,
        "matched_companies": matched_companies,
        "matched_leads": matched_leads,
        "matched_signals": matched_signals
    }
