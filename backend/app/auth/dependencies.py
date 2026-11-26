"""Reusable authentication, CSRF and temporary CRM write-gap dependencies."""

import datetime

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.app.auth.sessions import (
    UNSAFE_METHODS,
    hash_token,
    session_is_expired,
    validate_csrf,
)
from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.models import User, UserSession, utcnow


def _unauthenticated() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
    )


def get_current_session(
    request: Request,
    db: Session = Depends(get_db),
) -> UserSession:
    raw_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not raw_token:
        raise _unauthenticated()

    session = (
        db.query(UserSession)
        .filter(UserSession.token_hash == hash_token(raw_token))
        .first()
    )
    if session is None:
        raise _unauthenticated()

    now = utcnow()
    if session_is_expired(session, now):
        if session.revoked_at is None:
            session.revoked_at = now
            db.commit()
        raise _unauthenticated()

    user = session.user
    if user is None or not user.is_active:
        session.revoked_at = now
        db.commit()
        raise _unauthenticated()

    if request.method in UNSAFE_METHODS:
        validate_csrf(request, session)

    # Avoid a write on every GET while still keeping idle expiry meaningful.
    if session.last_seen_at is None or (now - session.last_seen_at) >= datetime.timedelta(minutes=1):
        session.last_seen_at = now
        db.commit()

    return session


def get_current_user(
    session: UserSession = Depends(get_current_session),
) -> User:
    return session.user


def block_unsupported_crm_writes(
    request: Request,
    user: User = Depends(get_current_user),
) -> None:
    """Authenticate every CRM request and block legacy writes until Slice 1D.

    The dependency deliberately runs authentication first, so an anonymous
    write receives 401 rather than a misleading 409.
    """
    if request.method in UNSAFE_METHODS:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Workspace-aware CRM writes are not enabled yet. "
                "No records were changed."
            ),
        )
