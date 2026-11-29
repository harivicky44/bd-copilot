"""Transactional email outbox operations and delivery status helpers."""

from __future__ import annotations

import datetime
from typing import Any, Optional

from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.email.crypto import EmailEncryptionUnavailable, encrypt_email_payload
from backend.app.email.templates import EmailContent
from backend.app.models.models import EmailOutbox, utcnow


class EmailDeliveryUnavailable(RuntimeError):
    pass


def enqueue_email(
    db: Session,
    *,
    recipient_email: str,
    template_type: str,
    content: EmailContent,
    workspace_id: Optional[int] = None,
    invitation_id: Optional[int] = None,
    target_user_id: Optional[int] = None,
    deduplication_key: Optional[str] = None,
    max_attempts: Optional[int] = None,
    context: Optional[dict[str, Any]] = None,
) -> EmailOutbox:
    """Add an encrypted message to the caller's transaction. Never commits.

    The caller must commit after creating the related invitation/token so the
    business record and the outbox row become durable atomically.
    """
    now = utcnow()
    message = EmailOutbox(
        workspace_id=workspace_id,
        invitation_id=invitation_id,
        target_user_id=target_user_id,
        recipient_email=str(recipient_email or "").strip().lower()[:255],
        template_type=str(template_type or "").strip()[:40],
        status="pending",
        attempt_count=0,
        max_attempts=max(1, int(max_attempts or settings.EMAIL_MAX_ATTEMPTS)),
        next_attempt_at=now,
        created_at=now,
        updated_at=now,
        deduplication_key=(deduplication_key or None),
    )
    db.add(message)
    db.flush()
    try:
        encrypted, key_version = encrypt_email_payload(
            {
                "subject": content.subject,
                "text": content.text,
                "html": content.html,
                "context": context or {},
            },
            purpose=message.template_type,
            object_id=message.id,
        )
    except EmailEncryptionUnavailable as exc:
        raise EmailDeliveryUnavailable(str(exc)) from exc
    message.encrypted_payload = encrypted
    message.encryption_key_version = key_version
    db.flush()
    return message


def cancel_outbox_messages(
    db: Session,
    *,
    workspace_id: Optional[int] = None,
    invitation_id: Optional[int] = None,
    target_user_id: Optional[int] = None,
    template_type: Optional[str] = None,
    reason: str = "superseded",
) -> int:
    query = db.query(EmailOutbox).filter(
        EmailOutbox.status.in_(
            ["pending", "retry_scheduled", "processing"]
        )
    )
    if workspace_id is not None:
        query = query.filter(EmailOutbox.workspace_id == workspace_id)
    if invitation_id is not None:
        query = query.filter(EmailOutbox.invitation_id == invitation_id)
    if target_user_id is not None:
        query = query.filter(EmailOutbox.target_user_id == target_user_id)
    if template_type is not None:
        query = query.filter(EmailOutbox.template_type == template_type)
    now = utcnow()
    count = query.update(
        {
            EmailOutbox.status: "cancelled",
            EmailOutbox.encrypted_payload: None,
            EmailOutbox.encryption_key_version: None,
            EmailOutbox.last_error_category: reason[:60],
            EmailOutbox.updated_at: now,
        },
        synchronize_session=False,
    )
    return int(count)


def invitation_delivery_status(db: Session, invitation_id: int) -> str:
    """Return a truthful delivery state for an invitation."""
    message = (
        db.query(EmailOutbox)
        .filter(EmailOutbox.invitation_id == invitation_id)
        .order_by(EmailOutbox.id.desc())
        .first()
    )
    if message is None:
        return "not_queued"
    if message.status == "sent":
        return "sent"
    if message.status == "failed":
        return "failed"
    if message.status in {"pending", "retry_scheduled", "processing"}:
        return "pending"
    return message.status


def cancel_invitation_messages(db: Session, invitation_id: int) -> int:
    return cancel_outbox_messages(
        db,
        invitation_id=invitation_id,
        reason="invitation_superseded",
    )


def retry_backoff_seconds(attempt_count: int) -> int:
    base = max(0, int(settings.EMAIL_RETRY_BASE_SECONDS))
    maximum = max(base, int(settings.EMAIL_RETRY_MAX_SECONDS))
    if base == 0:
        return 0
    return min(maximum, base * (2 ** max(0, int(attempt_count) - 1)))


def mark_message_sent(db: Session, message: EmailOutbox) -> None:
    message.status = "sent"
    message.sent_at = utcnow()
    message.updated_at = message.sent_at
    message.next_attempt_at = None
    message.processing_started_at = None
    message.last_error_category = None
    message.encrypted_payload = None
    message.encryption_key_version = None


def mark_message_failure(
    db: Session,
    message: EmailOutbox,
    *,
    category: str,
    retryable: bool,
) -> None:
    now = utcnow()
    message.attempt_count = int(message.attempt_count or 0)
    message.last_error_category = str(category or "transport_error")[:60]
    message.updated_at = now
    message.processing_started_at = None
    if retryable and message.attempt_count < message.max_attempts:
        message.status = "retry_scheduled"
        message.next_attempt_at = now + datetime.timedelta(
            seconds=retry_backoff_seconds(message.attempt_count)
        )
    else:
        message.status = "failed"
        message.next_attempt_at = None
        message.encrypted_payload = None
        message.encryption_key_version = None
