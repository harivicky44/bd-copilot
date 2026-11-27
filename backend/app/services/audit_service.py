"""Workspace-scoped audit event helpers.

Callers add audit events in the same transaction as the business action. This
module never commits on its own and never accepts secrets in metadata.
"""

import datetime
import json
from typing import Any, Optional

from fastapi import Request
from sqlalchemy.orm import Session, joinedload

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
    "cookie",
}
_REDACTED_VALUE_FIELDS = {
    "email",
    "phone",
    "notes",
    "description",
    "company_description",
    "ai_summary",
    "ai_relationship_summary",
    "why_it_fits",
    "suggested_approach",
}


def _safe_metadata(metadata: Optional[dict[str, Any]]) -> Optional[str]:
    if metadata is None:
        return None
    safe = {}

    def clean(value: Any, depth: int = 0) -> Any:
        if isinstance(value, dict):
            if depth >= 2:
                return "[object]"
            return {
                str(key): clean(item, depth + 1)
                for key, item in value.items()
                if not any(
                    part in str(key).lower()
                    for part in _SENSITIVE_METADATA_PARTS
                )
            }
        if isinstance(value, (list, tuple)):
            if depth >= 2:
                return "[list]"
            return [clean(item, depth + 1) for item in value[:20]]
        if isinstance(value, datetime.datetime):
            return value.isoformat()
        if isinstance(value, (str, int, float, bool)) or value is None:
            if isinstance(value, str) and len(value) > 500:
                return value[:500] + "…"
            return value
        return str(value)[:500]

    for key, value in metadata.items():
        lowered = str(key).lower()
        if any(part in lowered for part in _SENSITIVE_METADATA_PARTS):
            continue
        safe[str(key)] = clean(value)
    return json.dumps(safe)


def schema_value_snapshot(instance: Any, fields: list[str]) -> dict[str, Any]:
    return {field: getattr(instance, field, None) for field in fields}


def audit_changes(
    before: dict[str, Any],
    after: dict[str, Any],
    *,
    redacted_fields: Optional[set[str]] = None,
    max_value_length: int = 300,
) -> dict[str, Any]:
    redacted = redacted_fields or set()
    changes = {}
    for field in sorted(set(before) | set(after)):
        old = before.get(field)
        new = after.get(field)
        if old == new:
            continue
        if field in redacted or field in _REDACTED_VALUE_FIELDS:
            changes[field] = {"changed": True}
            continue

        def compact(value):
            if isinstance(value, str) and len(value) > max_value_length:
                return value[:max_value_length] + "…"
            if isinstance(value, datetime.datetime):
                return value.isoformat()
            return value

        changes[field] = {"from": compact(old), "to": compact(new)}
    return changes


def record_crm_audit(
    db: Session,
    *,
    workspace_id: int,
    actor_user_id: int,
    action: str,
    entity_type: str,
    entity_id: Optional[int],
    changes: Optional[dict[str, Any]] = None,
    extra: Optional[dict[str, Any]] = None,
    request: Optional[Request] = None,
) -> AuditEvent:
    metadata: dict[str, Any] = {}
    if changes:
        metadata["changes"] = changes
    if extra:
        metadata.update(extra)
    return record_audit_event(
        db,
        action=action,
        workspace_id=workspace_id,
        actor_user_id=actor_user_id,
        entity_type=entity_type,
        entity_id=entity_id,
        metadata=metadata,
        request=request,
    )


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


def audit_event_query(
    db: Session,
    workspace_id: int,
    *,
    actor_user_id: Optional[int] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
    action: Optional[str] = None,
    start_utc: Optional[datetime.datetime] = None,
    end_utc: Optional[datetime.datetime] = None,
):
    query = db.query(AuditEvent).options(joinedload(AuditEvent.actor)).filter(
        AuditEvent.workspace_id == workspace_id
    )
    if actor_user_id is not None:
        query = query.filter(AuditEvent.actor_user_id == actor_user_id)
    if entity_type:
        query = query.filter(AuditEvent.entity_type == entity_type)
    if entity_id is not None:
        query = query.filter(AuditEvent.entity_id == entity_id)
    if action:
        cleaned_action = str(action).strip()[:100]
        query = query.filter(AuditEvent.action.ilike(f"%{cleaned_action}%"))
    if start_utc is not None:
        query = query.filter(AuditEvent.created_at >= start_utc)
    if end_utc is not None:
        query = query.filter(AuditEvent.created_at < end_utc)
    return query


def list_audit_events(
    db: Session,
    workspace_id: int,
    *,
    limit: int = 100,
    actor_user_id: Optional[int] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
    action: Optional[str] = None,
    start_utc: Optional[datetime.datetime] = None,
    end_utc: Optional[datetime.datetime] = None,
) -> list[AuditEvent]:
    return (
        audit_event_query(
            db,
            workspace_id,
            actor_user_id=actor_user_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            start_utc=start_utc,
            end_utc=end_utc,
        )
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(max(1, min(limit, 500)))
        .all()
    )


def list_entity_audit_events(
    db: Session,
    workspace_id: int,
    entity_type: str,
    entity_id: int,
    *,
    limit: int = 100,
) -> list[AuditEvent]:
    return list_audit_events(
        db,
        workspace_id,
        limit=limit,
        entity_type=entity_type,
        entity_id=entity_id,
    )


def audit_event_dict(event: AuditEvent) -> dict[str, Any]:
    metadata = {}
    if event.metadata_json:
        try:
            parsed = json.loads(event.metadata_json)
            if isinstance(parsed, dict):
                metadata = parsed
        except (TypeError, ValueError):
            metadata = {}
    return {
        "id": event.id,
        "workspace_id": event.workspace_id,
        "action": event.action,
        "entity_type": event.entity_type,
        "entity_id": event.entity_id,
        "actor_user_id": event.actor_user_id,
        "actor_name": event.actor.name if event.actor else None,
        "metadata": metadata,
        "created_at": event.created_at,
    }
