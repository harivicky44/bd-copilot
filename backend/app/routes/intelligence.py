from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.database import get_db
from backend.app.models.models import Signal
from backend.app.schemas.schemas import IntelligenceCenterResponse, SignalOut
from backend.app.services.intelligence_engine import (
    get_intelligence_overview,
    process_natural_language_search,
)
from backend.app.services.workspace_scope import scoped_query

router = APIRouter(prefix="/intelligence", tags=["Nova Intelligence"])


@router.get("", response_model=IntelligenceCenterResponse)
def get_intelligence(
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    data = get_intelligence_overview(db, ctx.workspace.id)

    hiring_outs = []
    for signal in data["hiring_signals"]:
        signal_out = SignalOut.model_validate(signal)
        signal_out.company_name = (
            signal.company.company_name
            if signal.company and signal.company.workspace_id == ctx.workspace.id
            else None
        )
        hiring_outs.append(signal_out)

    linkedin_outs = []
    for signal in data["linkedin_signals"]:
        signal_out = SignalOut.model_validate(signal)
        signal_out.company_name = (
            signal.company.company_name
            if signal.company and signal.company.workspace_id == ctx.workspace.id
            else None
        )
        linkedin_outs.append(signal_out)

    return IntelligenceCenterResponse(
        today_summary=data["today_summary"],
        opportunity_radar=data["opportunity_radar"],
        hiring_signals=hiring_outs,
        linkedin_signals=linkedin_outs,
        smart_recommendations=data["smart_recommendations"],
        market_stats=data["market_stats"],
    )


@router.get("/signals", response_model=List[SignalOut])
def get_signals(
    signal_type: Optional[str] = Query(None),
    company_id: Optional[int] = Query(None),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    query = scoped_query(db, Signal, ctx)
    if signal_type:
        query = query.filter(Signal.signal_type.ilike(f"%{signal_type}%"))
    if company_id:
        query = query.filter(Signal.company_id == company_id)

    signals = query.order_by(Signal.signal_date.desc()).all()
    results = []
    for signal in signals:
        signal_out = SignalOut.model_validate(signal)
        signal_out.company_name = (
            signal.company.company_name
            if signal.company and signal.company.workspace_id == ctx.workspace.id
            else None
        )
        results.append(signal_out)
    return results


@router.get("/search")
def ai_intelligence_search(
    q: str = Query(..., description="Natural language search query"),
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    return process_natural_language_search(q, db, ctx.workspace.id)
