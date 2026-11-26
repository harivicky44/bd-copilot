from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.models import Signal, Company
from backend.app.schemas.schemas import IntelligenceCenterResponse, SignalOut
from backend.app.services.intelligence_engine import get_intelligence_overview, process_natural_language_search

router = APIRouter(prefix="/intelligence", tags=["Nova Intelligence"])

@router.get("", response_model=IntelligenceCenterResponse)
def get_intelligence(db: Session = Depends(get_db)):
    data = get_intelligence_overview(db)

    hiring_outs = []
    for h in data["hiring_signals"]:
        ho = SignalOut.model_validate(h)
        ho.company_name = h.company.company_name if h.company else None
        hiring_outs.append(ho)

    linkedin_outs = []
    for l in data["linkedin_signals"]:
        lo = SignalOut.model_validate(l)
        lo.company_name = l.company.company_name if l.company else None
        linkedin_outs.append(lo)

    return IntelligenceCenterResponse(
        today_summary=data["today_summary"],
        opportunity_radar=data["opportunity_radar"],
        hiring_signals=hiring_outs,
        linkedin_signals=linkedin_outs,
        smart_recommendations=data["smart_recommendations"],
        market_stats=data["market_stats"]
    )

@router.get("/signals", response_model=List[SignalOut])
def get_signals(
    signal_type: Optional[str] = Query(None),
    company_id: Optional[int] = Query(None),
    db: Session = Depends(get_db)
):
    query = db.query(Signal)
    if signal_type:
        query = query.filter(Signal.signal_type.ilike(f"%{signal_type}%"))
    if company_id:
        query = query.filter(Signal.company_id == company_id)

    signals = query.order_by(Signal.signal_date.desc()).all()
    results = []
    for s in signals:
        so = SignalOut.from_orm(s)
        so.company_name = s.company.company_name if s.company else None
        results.append(so)
    return results

@router.get("/search")
def ai_intelligence_search(
    q: str = Query(..., description="Natural language search query"),
    db: Session = Depends(get_db)
):
    return process_natural_language_search(q, db)
