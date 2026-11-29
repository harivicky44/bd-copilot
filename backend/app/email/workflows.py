"""Email verification, password recovery and email-change workflows."""

from __future__ import annotations

import datetime
import hashlib
import secrets
from typing import Optional
from urllib.parse import quote

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.auth.passwords import hash_password, validate_password, verify_password
from backend.app.config import settings
from backend.app.email.outbox import (
    EmailDeliveryUnavailable,
    cancel_outbox_messages,
    enqueue_email,
)
from backend.app.email.templates import (
    email_change_email,
    password_reset_email,
    verification_email,
)
from backend.app.models.models import (
    EmailRequestCooldown,
    User,
    UserSession,
    UserToken,
    utcnow,
)
from backend.app.services.dev_outbox import is_enabled as dev_outbox_enabled
from backend.app.services.dev_outbox import record_email
from backend.app.services.security_events import record_user_event


EMAIL_VERIFICATION = "email_verification"
EMAIL_CHANGE = "email_change_verification"
PASSWORD_RESET = "password_reset"


class EmailWorkflowError(RuntimeError):
    def __init__(self, message: str, *, status_code: int = 400, code: str = "email_workflow_error"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def normalize_email(email: str) -> str:
    return str(email or "").strip().lower()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def _delivery_available() -> bool:
    if settings.EMAIL_DELIVERY_ENABLED:
        return True
    return settings.ENVIRONMENT in {"development", "local", "test"}


def _require_delivery() -> None:
    if not _delivery_available():
        raise EmailWorkflowError(
            "Transactional email is not configured on this deployment.",
            status_code=503,
            code="email_unavailable",
        )


def _link(path: str, token: str) -> str:
    return f"{settings.PUBLIC_APP_BASE_URL.rstrip('/')}/#{path}?token={quote(token)}"


def _cooldown_key(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def enforce_cooldown(db: Session, *, key: str, seconds: int | None = None) -> None:
    """Shared DB-backed cooldown. The caller's transaction owns the update."""
    window = max(0, int(settings.EMAIL_REQUEST_COOLDOWN_SECONDS if seconds is None else seconds))
    if window <= 0:
        return
    now = utcnow()
    row = (
        db.query(EmailRequestCooldown)
        .filter(EmailRequestCooldown.key == key[:160])
        .with_for_update()
        .first()
    )
    if row is not None:
        if row.last_requested_at and (now - row.last_requested_at).total_seconds() < window:
            raise EmailWorkflowError(
                "Please wait before requesting another email.",
                status_code=429,
                code="email_rate_limited",
            )
        row.last_requested_at = now
        db.flush()
        return

    try:
        with db.begin_nested():
            db.add(
                EmailRequestCooldown(
                    key=key[:160],
                    last_requested_at=now,
                    created_at=now,
                    updated_at=now,
                )
            )
            db.flush()
    except IntegrityError:
        row = (
            db.query(EmailRequestCooldown)
            .filter(EmailRequestCooldown.key == key[:160])
            .with_for_update()
            .first()
        )
        if row is not None:
            if row.last_requested_at and (now - row.last_requested_at).total_seconds() < window:
                raise EmailWorkflowError(
                    "Please wait before requesting another email.",
                    status_code=429,
                    code="email_rate_limited",
                )
            row.last_requested_at = now
            db.flush()
            return
        raise


def _invalidate_tokens(
    db: Session,
    *,
    user_id: int,
    purpose: str,
    email_normalized: Optional[str] = None,
) -> None:
    query = db.query(UserToken).filter(
        UserToken.user_id == user_id,
        UserToken.purpose == purpose,
        UserToken.used_at.is_(None),
    )
    if email_normalized is not None:
        query = query.filter(UserToken.email_normalized == email_normalized)
    query.update({UserToken.used_at: utcnow()}, synchronize_session=False)


def _new_user_token(
    db: Session,
    *,
    user: User,
    purpose: str,
    email_normalized: str,
    ttl_minutes: int,
) -> tuple[UserToken, str]:
    raw = generate_token()
    now = utcnow()
    token = UserToken(
        user_id=user.id,
        purpose=purpose,
        token_hash=hash_token(raw),
        email_normalized=email_normalized,
        expires_at=now + datetime.timedelta(minutes=max(1, ttl_minutes)),
        created_at=now,
    )
    db.add(token)
    db.flush()
    return token, raw


def _revoke_user_sessions(db: Session, user_id: int) -> int:
    return (
        db.query(UserSession)
        .filter(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .update({UserSession.revoked_at: utcnow()}, synchronize_session=False)
    )


def _write_dev_email(
    *,
    template_type: str,
    email: str,
    token: str,
    link: str,
    expires_at: datetime.datetime,
    user_id: int | None = None,
) -> None:
    if not dev_outbox_enabled():
        return
    try:
        record_email(
            template_type=template_type,
            email=email,
            token=token,
            link=link,
            expires_at=expires_at.isoformat(),
            user_id=user_id,
        )
    except OSError:
        pass


def request_email_verification(
    db: Session,
    *,
    user: User,
    workspace_id: Optional[int] = None,
) -> dict:
    _require_delivery()
    if not user.is_active:
        raise EmailWorkflowError("The account is not available.", status_code=403)
    if user.pending_email is None and user.email_verified_at is not None:
        return {
            "status": "already_verified",
            "email": user.email,
            "message": "This email address is already verified.",
        }
    target_email = normalize_email(user.pending_email or user.email)
    template_type = EMAIL_CHANGE if user.pending_email else EMAIL_VERIFICATION
    enforce_cooldown(
        db,
        key=f"verify:{user.id}:{target_email}",
    )
    _invalidate_tokens(
        db,
        user_id=user.id,
        purpose=EMAIL_VERIFICATION,
        email_normalized=target_email,
    )
    cancel_outbox_messages(
        db,
        target_user_id=user.id,
        template_type=template_type,
        reason="verification_superseded",
    )
    token, raw = _new_user_token(
        db,
        user=user,
        purpose=EMAIL_VERIFICATION,
        email_normalized=target_email,
        ttl_minutes=settings.EMAIL_VERIFICATION_TTL_MINUTES,
    )
    link = _link("verify-email", raw)
    content = (
        email_change_email(email=target_email, link=link, expires_at=token.expires_at.isoformat())
        if template_type == EMAIL_CHANGE
        else verification_email(email=target_email, link=link, expires_at=token.expires_at.isoformat())
    )
    try:
        enqueue_email(
            db,
            recipient_email=target_email,
            template_type=template_type,
            content=content,
            workspace_id=workspace_id,
            target_user_id=user.id,
            deduplication_key=f"verify:{user.id}:{target_email}",
            context={
                "user_id": user.id,
                "email": target_email,
                "token": raw,
                "purpose": EMAIL_VERIFICATION,
            },
        )
    except EmailDeliveryUnavailable as exc:
        db.rollback()
        raise EmailWorkflowError(
            "Transactional email is not configured on this deployment.",
            status_code=503,
            code="email_unavailable",
        ) from exc
    record_user_event(
        db,
        event_type="account.email_verification_requested",
        user_id=user.id,
        reason="user requested email verification",
        workspace_id=workspace_id,
        metadata={"pending": bool(user.pending_email)},
    )
    db.commit()
    _write_dev_email(
        template_type=template_type,
        email=target_email,
        token=raw,
        link=link,
        expires_at=token.expires_at,
        user_id=user.id,
    )
    return {
        "status": "queued",
        "email": target_email,
        "message": "A verification email has been queued.",
    }


def verify_email_token(db: Session, token: str) -> dict:
    if not token or len(token) > 500:
        raise EmailWorkflowError("The verification link is invalid or expired.", status_code=400)
    row = (
        db.query(UserToken)
        .filter(
            UserToken.token_hash == hash_token(token.strip()),
            UserToken.purpose == EMAIL_VERIFICATION,
        )
        .with_for_update()
        .first()
    )
    now = utcnow()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise EmailWorkflowError("The verification link is invalid or expired.", status_code=400)
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise EmailWorkflowError("The verification link is invalid or expired.", status_code=400)
    target = normalize_email(row.email_normalized or "")
    current = normalize_email(user.email)
    pending = normalize_email(user.pending_email or "")
    promoted = False
    if pending and target == pending:
        duplicate = (
            db.query(User)
            .filter(
                User.id != user.id,
                func.lower(User.email) == target,
            )
            .first()
        )
        if duplicate is not None:
            raise EmailWorkflowError(
                "That email address is no longer available.",
                status_code=409,
                code="email_conflict",
            )
        user.email = target
        user.pending_email = None
        user.email_verified_at = now
        promoted = True
        _revoke_user_sessions(db, user.id)
    elif target and target == current:
        user.email_verified_at = now
    else:
        raise EmailWorkflowError("The verification link is invalid or expired.", status_code=400)

    result = db.execute(
        update(UserToken)
        .where(UserToken.id == row.id, UserToken.used_at.is_(None))
        .values(used_at=now)
    )
    if result.rowcount != 1:
        db.rollback()
        raise EmailWorkflowError("The verification link is invalid or expired.", status_code=400)
    record_user_event(
        db,
        event_type="account.email_changed" if promoted else "account.email_verified",
        user_id=user.id,
        reason="email verification link consumed",
        metadata={"promoted": promoted},
    )
    db.commit()
    return {
        "status": "verified",
        "user_id": user.id,
        "email": user.email,
        "promoted": promoted,
    }


def request_password_reset(db: Session, *, email: str) -> dict:
    """Always return a neutral result; only eligible accounts are emailed."""
    _require_delivery()
    normalized = normalize_email(email)
    enforce_cooldown(db, key=f"recover:{_cooldown_key(normalized)}")
    user = (
        db.query(User)
        .filter(func.lower(User.email) == normalized)
        .first()
    )
    if user is None or not user.is_active or user.email_verified_at is None:
        db.commit()
        return {
            "status": "success",
            "message": "If an eligible account exists, a recovery email has been queued.",
        }
    _invalidate_tokens(db, user_id=user.id, purpose=PASSWORD_RESET)
    cancel_outbox_messages(
        db,
        target_user_id=user.id,
        template_type=PASSWORD_RESET,
        reason="password_reset_superseded",
    )
    token, raw = _new_user_token(
        db,
        user=user,
        purpose=PASSWORD_RESET,
        email_normalized=normalized,
        ttl_minutes=settings.PASSWORD_RESET_TTL_MINUTES,
    )
    link = _link("reset-password", raw)
    content = password_reset_email(link=link, expires_at=token.expires_at.isoformat())
    try:
        enqueue_email(
            db,
            recipient_email=normalized,
            template_type=PASSWORD_RESET,
            content=content,
            target_user_id=user.id,
            deduplication_key=f"reset:{user.id}",
            context={
                "user_id": user.id,
                "email": normalized,
                "token": raw,
                "purpose": PASSWORD_RESET,
            },
        )
    except EmailDeliveryUnavailable as exc:
        db.rollback()
        raise EmailWorkflowError(
            "Transactional email is not configured on this deployment.",
            status_code=503,
            code="email_unavailable",
        ) from exc
    db.commit()
    _write_dev_email(
        template_type=PASSWORD_RESET,
        email=normalized,
        token=raw,
        link=link,
        expires_at=token.expires_at,
        user_id=user.id,
    )
    return {
        "status": "success",
        "message": "If an eligible account exists, a recovery email has been queued.",
    }


def confirm_password_reset(
    db: Session,
    *,
    token: str,
    new_password: str,
    confirm_password: str,
) -> dict:
    if not token or len(token) > 500:
        raise EmailWorkflowError("The reset link is invalid or expired.", status_code=400)
    row = (
        db.query(UserToken)
        .filter(
            UserToken.token_hash == hash_token(token.strip()),
            UserToken.purpose == PASSWORD_RESET,
        )
        .with_for_update()
        .first()
    )
    now = utcnow()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise EmailWorkflowError("The reset link is invalid or expired.", status_code=400)
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise EmailWorkflowError("The reset link is invalid or expired.", status_code=400)
    if normalize_email(row.email_normalized or "") != normalize_email(user.email):
        raise EmailWorkflowError("The reset link is invalid or expired.", status_code=400)
    if new_password != confirm_password:
        raise EmailWorkflowError("New password confirmation does not match.", status_code=422)
    if new_password == token or (user.password_hash and verify_password(new_password, user.password_hash)):
        raise EmailWorkflowError(
            "New password must differ from the current password.",
            status_code=422,
            code="password_reuse",
        )
    try:
        validate_password(new_password, user.email)
    except ValueError as exc:
        raise EmailWorkflowError(str(exc), status_code=422) from exc

    user.password_hash = hash_password(new_password)
    user.failed_login_count = 0
    user.locked_until = None
    result = db.execute(
        update(UserToken)
        .where(UserToken.id == row.id, UserToken.used_at.is_(None))
        .values(used_at=now)
    )
    if result.rowcount != 1:
        db.rollback()
        raise EmailWorkflowError("The reset link is invalid or expired.", status_code=400)
    _revoke_user_sessions(db, user.id)
    record_user_event(
        db,
        event_type="account.password_reset_completed",
        user_id=user.id,
        reason="password recovery link consumed",
    )
    db.commit()
    return {"status": "success", "message": "Password reset complete."}


def request_email_change(
    db: Session,
    *,
    user: User,
    new_email: str,
    current_password: str,
    workspace_id: Optional[int] = None,
) -> dict:
    _require_delivery()
    if not user.is_active:
        raise EmailWorkflowError("The account is not available.", status_code=403)
    if not verify_password(current_password, user.password_hash):
        raise EmailWorkflowError("Current password is incorrect.", status_code=400)
    target = normalize_email(new_email)
    if not target or "@" not in target or target.startswith("@") or target.endswith("@"):
        raise EmailWorkflowError("A valid email address is required.", status_code=422)
    if target == normalize_email(user.email):
        raise EmailWorkflowError("The new email must differ from the current email.", status_code=422)
    enforce_cooldown(db, key=f"email-change:{user.id}")
    duplicate = (
        db.query(User)
        .filter(
            User.id != user.id,
            (func.lower(User.email) == target) | (func.lower(User.pending_email) == target),
        )
        .first()
    )
    if duplicate is not None:
        raise EmailWorkflowError("That email address is already in use.", status_code=409)
    old_pending = normalize_email(user.pending_email or "")
    if old_pending:
        _invalidate_tokens(
            db,
            user_id=user.id,
            purpose=EMAIL_VERIFICATION,
            email_normalized=old_pending,
        )
        cancel_outbox_messages(
            db,
            target_user_id=user.id,
            template_type=EMAIL_CHANGE,
            reason="email_change_superseded",
        )
    try:
        user.pending_email = target
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise EmailWorkflowError("That email address is already in use.", status_code=409) from exc
    token, raw = _new_user_token(
        db,
        user=user,
        purpose=EMAIL_VERIFICATION,
        email_normalized=target,
        ttl_minutes=settings.EMAIL_VERIFICATION_TTL_MINUTES,
    )
    link = _link("verify-email", raw)
    content = email_change_email(
        email=target,
        link=link,
        expires_at=token.expires_at.isoformat(),
    )
    try:
        enqueue_email(
            db,
            recipient_email=target,
            template_type=EMAIL_CHANGE,
            content=content,
            workspace_id=workspace_id,
            target_user_id=user.id,
            deduplication_key=f"email-change:{user.id}:{target}",
            context={
                "user_id": user.id,
                "email": target,
                "token": raw,
                "purpose": EMAIL_VERIFICATION,
            },
        )
    except EmailDeliveryUnavailable as exc:
        db.rollback()
        raise EmailWorkflowError(
            "Transactional email is not configured on this deployment.",
            status_code=503,
            code="email_unavailable",
        ) from exc
    record_user_event(
        db,
        event_type="account.email_change_requested",
        user_id=user.id,
        reason="user requested an email address change",
        workspace_id=workspace_id,
        metadata={"pending": True},
    )
    db.commit()
    _write_dev_email(
        template_type=EMAIL_CHANGE,
        email=target,
        token=raw,
        link=link,
        expires_at=token.expires_at,
        user_id=user.id,
    )
    return {
        "status": "queued",
        "pending_email": target,
        "message": "A confirmation email has been queued for the new address.",
    }


def account_email_state(user: User) -> dict:
    return {
        "email": user.email,
        "email_verified": user.email_verified_at is not None,
        "email_verified_at": user.email_verified_at,
        "pending_email": user.pending_email,
    }
