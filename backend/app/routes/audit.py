"""Workspace and record-level audit history APIs."""

from __future__ import annotations

import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.permissions import require_permission
from backend.app.auth.roles import CRM_READ
from backend.app.database import get_db
from backend.app.models.models import (
    Activity,
    AuditEvent,
    Company,
    Goal,
    Lead,
    Opportunity,
    OpportunityHistory,
    Signal,
    Task,
)
from backend.app.schemas.team import AuditEventOut
from backend.app.services.audit_service import audit_event_dict, audit_event_query


router = APIRouter(prefix="/audit", tags=["Audit History"])

ENTITY_MODELS = {
    "company": Company,
    "lead": Lead,
    "opportunity": Opportunity,
    "task": Task,
    "activity": Activity,
    "goal": Goal,
    "signal": Signal,
}


def _entity_name(entity) -> str:
    for field in ("company_name", "full_name", "title"):
        value = getattr(entity, field, None)
        if value:
            return str(value)
    return f"{entity.__class__.__name__} #{entity.id}"


@router.get("/entity/{entity_type}/{entity_id}")
def get_entity_history(
    entity_type: str,
    entity_id: int,
    actor_user_id: Optional[int] = Query(None),
    action: Optional[str] = Query(None),
    date_from: Optional[datetime.date] = Query(None),
    date_to: Optional[datetime.date] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    ctx: RequestContext = Depends(require_permission(CRM_READ)),
    db: Session = Depends(get_db),
):
    model = ENTITY_MODELS.get(entity_type)
    if model is None:
        raise HTTPException(status_code=422, detail="Unsupported audit entity type.")
    entity = (
        db.query(model)
        .filter(
            model.id == entity_id,
            model.workspace_id == ctx.workspace.id,
        )
        .first()
    )
    if entity is None:
        raise HTTPException(status_code=404, detail="Record not found.")
    if (
        getattr(entity, "deleted_at", None) is not None
        and "crm.delete" not in ctx.permissions
    ):
        raise HTTPException(status_code=404, detail="Record not found.")

    start_utc = end_utc = None
    if date_from is not None or date_to is not None:
        from backend.app.time_utils import local_date_range_to_naive_utc

        if date_from is None or date_to is None:
            raise HTTPException(
                status_code=422,
                detail="Both date_from and date_to are required.",
            )
        if date_to < date_from:
            raise HTTPException(
                status_code=422,
                detail="date_to must be on or after date_from.",
            )
        start_utc, end_utc = local_date_range_to_naive_utc(
            date_from,
            date_to,
            ctx.user.timezone or "UTC",
        )

    query = audit_event_query(
        db,
        ctx.workspace.id,
        actor_user_id=actor_user_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        start_utc=start_utc,
        end_utc=end_utc,
    )
    total = query.order_by(None).count()
    events = (
        query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    stage_history = []
    if entity_type == "opportunity":
        stage_history = (
            db.query(OpportunityHistory)
            .options(joinedload(OpportunityHistory.actor))
            .filter(
                OpportunityHistory.workspace_id == ctx.workspace.id,
                OpportunityHistory.opportunity_id == entity_id,
            )
            .order_by(
                OpportunityHistory.occurred_at.desc(),
                OpportunityHistory.id.desc(),
            )
            .limit(100)
            .all()
        )

    total_pages = (total + page_size - 1) // page_size if total else 0
    return {
        "entity": {
            "type": entity_type,
            "id": entity_id,
            "name": _entity_name(entity),
        },
        "audit_events": [
            AuditEventOut(**audit_event_dict(event)).model_dump(mode="json")
            for event in events
        ],
        "stage_history": [
            {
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
            for event in stage_history
        ],
        "pagination": {
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        },
    }
