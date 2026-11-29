"""Append-only platform security events.

These events are deliberately separate from workspace CRM audit events. They
support account lifecycle and operator CLI attribution without forging a user
identity. Metadata is filtered before storage; password hashes, passwords,
tokens and other secrets are never accepted.
"""

from __future__ import annotations

import datetime
import json
from typing import Any, Optional

from sqlalchemy.orm import Session

from backend.app.models.models import PlatformSecurityEvent, utcnow


EVENT_BOOTSTRAP = "platform.bootstrap"
EVENT_PASSWORD_CHANGED = "account.password_changed"
EVENT_OTHER_SESSIONS_REVOKED = "account.other_sessions_revoked"
EVENT_DEACTIVATED = "account.deactivated"
EVENT_REACTIVATED = "account.reactivated"
EVENT_OPERATOR_PASSWORD_RESET = "account.operator_password_reset"

_SENSITIVE_PARTS = {
    "password",
    "passwd",
    "hash",
    "token",
    "secret",
    "csrf",
    "authorization",
    "cookie",
    "credential",
    "api_key",
    "apikey",
    "recovery",
    "private_key",
}
_ALLOWED_ACTOR_TYPES = {"user", "operator", "system"}
_ALLOWED_SOURCES = {"api", "cli", "system"}


def _clean_metadata(value: Any, depth: int = 0) -> Any:
    if depth > 3:
        return "[truncated]"
    if isinstance(value, dict):
        return {
            str(key)[:100]: (
                "[redacted]"
                if any(part in str(key).lower() for part in _SENSITIVE_PARTS)
                else _clean_metadata(item, depth + 1)
            )
            for key, item in list(value.items())[:50]
        }
    if isinstance(value, (list, tuple)):
        return [_clean_metadata(item, depth + 1) for item in list(value)[:20]]
    if isinstance(value, datetime.datetime):
        return value.isoformat()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value[:300] if isinstance(value, str) else value
    return str(value)[:300]


def record_platform_security_event(
    db: Session,
    *,
    event_type: str,
    actor_type: str,
    actor_user_id: Optional[int] = None,
    operator_label: Optional[str] = None,
    target_user_id: Optional[int] = None,
    workspace_id: Optional[int] = None,
    reason: Optional[str] = None,
    source: str = "api",
    metadata: Optional[dict[str, Any]] = None,
) -> PlatformSecurityEvent:
    """Add a platform event to the caller's transaction. It does not commit."""
    if actor_type not in _ALLOWED_ACTOR_TYPES:
        raise ValueError("Unsupported platform security actor type.")
    if source not in _ALLOWED_SOURCES:
        raise ValueError("Unsupported platform security event source.")
    if actor_type == "operator" and not (operator_label or "").strip():
        raise ValueError("An operator attribution label is required.")
    if actor_type == "user" and actor_user_id is None:
        raise ValueError("A user actor id is required for user actions.")

    event = PlatformSecurityEvent(
        event_type=str(event_type).strip()[:80],
        actor_type=actor_type,
        actor_user_id=actor_user_id,
        operator_label=(operator_label or "").strip()[:120] or None,
        target_user_id=target_user_id,
        workspace_id=workspace_id,
        reason=(reason or "").strip()[:500] or None,
        source=source,
        metadata_json=(
            json.dumps(_clean_metadata(metadata), ensure_ascii=False)
            if metadata is not None
            else None
        ),
        created_at=utcnow(),
    )
    db.add(event)
    return event


def record_operator_event(
    db: Session,
    *,
    event_type: str,
    operator_label: str,
    reason: str,
    target_user_id: Optional[int] = None,
    workspace_id: Optional[int] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> PlatformSecurityEvent:
    return record_platform_security_event(
        db,
        event_type=event_type,
        actor_type="operator",
        operator_label=operator_label,
        target_user_id=target_user_id,
        workspace_id=workspace_id,
        reason=reason,
        source="cli",
        metadata=metadata,
    )


def record_user_event(
    db: Session,
    *,
    event_type: str,
    user_id: int,
    reason: str,
    workspace_id: Optional[int] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> PlatformSecurityEvent:
    return record_platform_security_event(
        db,
        event_type=event_type,
        actor_type="user",
        actor_user_id=user_id,
        target_user_id=user_id,
        workspace_id=workspace_id,
        reason=reason,
        source="api",
        metadata=metadata,
    )
