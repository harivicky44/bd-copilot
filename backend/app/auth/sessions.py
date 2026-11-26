"""Opaque server-side sessions, cookie handling and CSRF helpers."""

import datetime
import hashlib
import hmac
import secrets
from typing import Optional

from fastapi import HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.models.models import User, UserSession, utcnow


UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def _client_ip(request: Optional[Request]) -> Optional[str]:
    if request is None or request.client is None:
        return None
    return (request.client.host or "")[:45] or None


def _user_agent(request: Optional[Request]) -> Optional[str]:
    if request is None:
        return None
    return (request.headers.get("user-agent") or "")[:500] or None


def create_session(
    db: Session,
    user: User,
    request: Optional[Request] = None,
) -> tuple[UserSession, str, str]:
    now = utcnow()
    expires_at = now + datetime.timedelta(hours=settings.SESSION_ABSOLUTE_HOURS)
    session_token = generate_token()
    csrf_token = generate_token()

    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(session_token),
        csrf_token_hash=hash_token(csrf_token),
        expires_at=expires_at,
        last_seen_at=now,
        created_at=now,
        ip_address=_client_ip(request),
        user_agent=_user_agent(request),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session, session_token, csrf_token


def revoke_session(db: Session, session: UserSession) -> None:
    if session.revoked_at is None:
        session.revoked_at = utcnow()
        db.commit()


def session_is_expired(session: UserSession, now: datetime.datetime | None = None) -> bool:
    now = now or utcnow()
    if session.revoked_at is not None:
        return True
    if session.expires_at is None or session.expires_at <= now:
        return True
    idle_since = session.last_seen_at or session.created_at or now
    idle_deadline = idle_since + datetime.timedelta(minutes=settings.SESSION_IDLE_MINUTES)
    return idle_deadline <= now


def validate_csrf(request: Request, session: UserSession) -> None:
    supplied = request.headers.get("X-CSRF-Token")
    if not supplied:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token missing or invalid.",
        )
    if not hmac.compare_digest(hash_token(supplied), session.csrf_token_hash):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token missing or invalid.",
        )


def set_auth_cookies(
    response: Response,
    session_token: str,
    csrf_token: str,
    expires_at: datetime.datetime,
) -> None:
    samesite = settings.cookie_samesite
    secure = settings.SESSION_COOKIE_SECURE
    if samesite == "none" and not secure:
        raise RuntimeError("SESSION_COOKIE_SECURE must be true when SameSite=None.")
    max_age = max(0, int((expires_at - utcnow()).total_seconds()))

    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=session_token,
        max_age=max_age,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
    )
    response.set_cookie(
        key=settings.CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        secure=secure,
        samesite=samesite,
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    samesite = settings.cookie_samesite
    secure = settings.SESSION_COOKIE_SECURE
    response.delete_cookie(
        key=settings.SESSION_COOKIE_NAME,
        path="/",
        secure=secure,
        httponly=True,
        samesite=samesite,
    )
    response.delete_cookie(
        key=settings.CSRF_COOKIE_NAME,
        path="/",
        secure=secure,
        httponly=False,
        samesite=samesite,
    )
