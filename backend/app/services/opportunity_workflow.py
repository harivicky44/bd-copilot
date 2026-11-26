"""Opportunity stage/outcome history helpers."""

from __future__ import annotations

import datetime
from typing import Optional

from sqlalchemy.orm import Session

from backend.app.models.models import Opportunity, OpportunityHistory, utcnow
from backend.app.time_utils import naive_utc


def record_history(
    db: Session,
    *,
    opportunity: Opportunity,
    event_type: str,
    actor_user_id: Optional[int],
    from_stage: Optional[str] = None,
    to_stage: Optional[str] = None,
    from_status: Optional[str] = None,
    to_status: Optional[str] = None,
    outcome_reason: Optional[str] = None,
    note: Optional[str] = None,
    occurred_at: datetime.datetime | None = None,
) -> OpportunityHistory:
    event = OpportunityHistory(
        workspace_id=opportunity.workspace_id,
        opportunity_id=opportunity.id,
        event_type=event_type,
        from_stage=from_stage,
        to_stage=to_stage,
        from_status=from_status,
        to_status=to_status,
        outcome_reason=outcome_reason,
        note=note,
        occurred_at=naive_utc(occurred_at) if occurred_at else utcnow(),
        actor_user_id=actor_user_id,
        created_at=utcnow(),
    )
    db.add(event)
    return event


def history_out_dict(event: OpportunityHistory) -> dict:
    return {
        "id": event.id,
        "event_type": event.event_type,
        "from_stage": event.from_stage,
        "to_stage": event.to_stage,
        "from_status": event.from_status,
        "to_status": event.to_status,
        "outcome_reason": event.outcome_reason,
        "note": event.note,
        "occurred_at": event.occurred_at,
        "actor_user_id": event.actor_user_id,
        "actor_name": event.actor.name if event.actor else None,
    }
