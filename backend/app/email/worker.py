"""Durable transactional email worker with safe claiming and retries."""

from __future__ import annotations

import datetime
import time

from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.email.crypto import (
    EmailDecryptionError,
    decrypt_email_payload,
)
from backend.app.email.outbox import (
    mark_message_failure,
    mark_message_sent,
)
from backend.app.email.templates import EmailContent
from backend.app.email.transport import (
    EmailConfigurationError,
    EmailTransportError,
    build_email_transport,
)
from backend.app.email.workflows import (
    EMAIL_CHANGE,
    EMAIL_VERIFICATION,
    PASSWORD_RESET,
    hash_token,
)
from backend.app.models.models import (
    EmailOutbox,
    User,
    UserToken,
    WorkspaceInvitation,
    utcnow,
)


def _reclaim_stale(db: Session, now: datetime.datetime) -> int:
    cutoff = now - datetime.timedelta(
        seconds=max(30, int(settings.EMAIL_PROCESSING_TIMEOUT_SECONDS))
    )
    return (
        db.query(EmailOutbox)
        .filter(
            EmailOutbox.status == "processing",
            EmailOutbox.processing_started_at.is_not(None),
            EmailOutbox.processing_started_at < cutoff,
        )
        .update(
            {
                EmailOutbox.status: "retry_scheduled",
                EmailOutbox.next_attempt_at: now,
                EmailOutbox.processing_started_at: None,
                EmailOutbox.updated_at: now,
                EmailOutbox.last_error_category: "worker_reclaimed",
            },
            synchronize_session=False,
        )
    )


def claim_batch(*, limit: int | None = None, now: datetime.datetime | None = None) -> list[int]:
    now = now or utcnow()
    batch_size = max(1, int(limit or settings.EMAIL_BATCH_SIZE))
    with SessionLocal() as db:
        dialect = db.get_bind().dialect.name if db.get_bind() is not None else ""
        if dialect == "sqlite":
            db.execute(text("BEGIN IMMEDIATE"))
        _reclaim_stale(db, now)
        query = (
            db.query(EmailOutbox)
            .filter(
                EmailOutbox.status.in_(["pending", "retry_scheduled"]),
                (EmailOutbox.next_attempt_at.is_(None))
                | (EmailOutbox.next_attempt_at <= now),
            )
            .order_by(EmailOutbox.id.asc())
            .limit(batch_size)
        )
        if dialect == "postgresql":
            query = query.with_for_update(skip_locked=True)
        messages = query.all()
        ids = []
        for message in messages:
            message.status = "processing"
            message.attempt_count = int(message.attempt_count or 0) + 1
            message.processing_started_at = now
            message.updated_at = now
            ids.append(message.id)
        db.commit()
        return ids


def _validate_context(db: Session, message: EmailOutbox, payload: dict) -> bool:
    context = payload.get("context") or {}
    token = str(context.get("token") or "")
    if not token:
        return False
    if message.template_type == "workspace_invitation":
        invitation = db.get(WorkspaceInvitation, message.invitation_id)
        return bool(
            invitation
            and invitation.token_hash == hash_token(token)
            and invitation.accepted_at is None
            and invitation.revoked_at is None
            and invitation.expires_at > utcnow()
            and invitation.email_normalized == message.recipient_email
        )
    row = (
        db.query(UserToken)
        .filter(
            UserToken.token_hash == hash_token(token),
            UserToken.purpose
            == (PASSWORD_RESET if message.template_type == PASSWORD_RESET else EMAIL_VERIFICATION),
        )
        .first()
    )
    if row is None or row.used_at is not None or row.expires_at <= utcnow():
        return False
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        return False
    if row.email_normalized != message.recipient_email:
        return False
    if message.template_type == EMAIL_CHANGE:
        return user.pending_email == message.recipient_email
    if message.template_type == EMAIL_VERIFICATION:
        return user.email == message.recipient_email or user.pending_email == message.recipient_email
    if message.template_type == PASSWORD_RESET:
        return user.email == message.recipient_email
    return False


def _load_content(db: Session, message: EmailOutbox) -> tuple[EmailContent, dict] | None:
    if not message.encrypted_payload or not message.encryption_key_version:
        return None
    try:
        payload = decrypt_email_payload(
            message.encrypted_payload,
            purpose=message.template_type,
            object_id=message.id,
            key_version=message.encryption_key_version,
        )
    except EmailDecryptionError:
        return None
    if not _validate_context(db, message, payload):
        return None
    return (
        EmailContent(
            subject=str(payload.get("subject", "")),
            text=str(payload.get("text", "")),
            html=str(payload.get("html", "")),
        ),
        payload,
    )


def process_batch(
    *,
    limit: int | None = None,
    transport=None,
    now: datetime.datetime | None = None,
) -> dict:
    """Claim, deliver and settle one batch. No message content is returned."""
    if transport is None:
        transport = build_email_transport()
    ids = claim_batch(limit=limit, now=now)
    sent = 0
    failed = 0
    cancelled = 0
    for message_id in ids:
        with SessionLocal() as db:
            message = db.get(EmailOutbox, message_id)
            if message is None or message.status != "processing":
                cancelled += 1
                continue
            loaded = _load_content(db, message)
            if loaded is None:
                message.status = "cancelled"
                message.updated_at = utcnow()
                message.processing_started_at = None
                message.encrypted_payload = None
                message.encryption_key_version = None
                message.last_error_category = "stale_or_invalid"
                db.commit()
                cancelled += 1
                continue
            content, _payload = loaded

        # A resend or revocation may have cancelled the row while the payload
        # was being decrypted. Re-check immediately before handing it to SMTP.
        with SessionLocal() as db:
            current = db.get(EmailOutbox, message_id)
            if current is None or current.status != "processing":
                cancelled += 1
                continue
            recipient = current.recipient_email

        try:
            transport.send(recipient, content)
        except EmailTransportError as exc:
            with SessionLocal() as db:
                message = db.get(EmailOutbox, message_id)
                if message is None or message.status != "processing":
                    cancelled += 1
                    continue
                mark_message_failure(db, message, category=exc.category, retryable=exc.retryable)
                db.commit()
            failed += 1
        except Exception:
            with SessionLocal() as db:
                message = db.get(EmailOutbox, message_id)
                if message is not None and message.status == "processing":
                    mark_message_failure(
                        db,
                        message,
                        category="transport_unknown",
                        retryable=True,
                    )
                    db.commit()
            failed += 1
        else:
            with SessionLocal() as db:
                message = db.get(EmailOutbox, message_id)
                if message is None or message.status != "processing":
                    cancelled += 1
                    continue
                mark_message_sent(db, message)
                db.commit()
            sent += 1
    return {"claimed": len(ids), "sent": sent, "failed": failed, "cancelled": cancelled}


def run_worker(
    *,
    once: bool = False,
    limit: int | None = None,
    transport=None,
) -> int:
    if not settings.EMAIL_DELIVERY_ENABLED:
        raise EmailConfigurationError("Email delivery is disabled.")
    while True:
        result = process_batch(limit=limit, transport=transport)
        if once:
            return 0
        if result["claimed"] == 0:
            time.sleep(max(1, int(settings.EMAIL_WORKER_POLL_SECONDS)))
