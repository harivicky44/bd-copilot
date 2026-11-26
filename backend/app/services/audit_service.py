"""Workspace-scoped audit event helpers.

Callers add audit events in the same transaction as the business action. This
module never commits on its own and never accepts secrets in metadata.
"""

import json
from typing import Any, Optional

from fastapi import Request
from sqlalchemy.orm import Session

from backend.app.models.models import AuditEvent, utcnow


_SENSITIVE_METADATA_PARTS = {
    "password",
    "passwd",
    "token",
    "secret",
    "csrf",
    "api_key",
    "apikey",
    "credential",
    "authorization",
}


def _safe_metadata(metadata: Optional[dict[str, Any]]) -> Optional[str]:
    if metadata is None:
        return None
    safe = {}
    for key, value in metadata.items():
        lowered = str(key).lower()
        if any(part in lowered for part in _SENSITIVE_METADATA_PARTS):
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            safe[str(key)] = value
        else:
            safe[str(key)] = str(value)
    return json.dumps(safe)


def record_audit_event(
    db: Session,
    *,
    action: str,
    workspace_id: Optional[int] = None,
    actor_user_id: Optional[int] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
    metadata: Optional[dict[str, Any]] = None,
    request: Optional[Request] = None,
) -> AuditEvent:
    event = AuditEvent(
        workspace_id=workspace_id,
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        metadata_json=_safe_metadata(metadata),
        ip_address=(
            (request.client.host or "")[:45]
            if request is not None and request.client is not None
            else None
        ),
        user_agent=(
            (request.headers.get("user-agent") or "")[:500]
            if request is not None
            else None
        ),
        created_at=utcnow(),
    )
    db.add(event)
    return event


def list_audit_events(
    db: Session,
    workspace_id: int,
    *,
    limit: int = 100,
) -> list[AuditEvent]:
    return (
        db.query(AuditEvent)
        .filter(AuditEvent.workspace_id == workspace_id)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(max(1, min(limit, 500)))
        .all()
    )
