"""Reusable authentication and workspace-context dependencies."""

import datetime
from dataclasses import dataclass
from typing import FrozenSet

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.app.auth.roles import VALID_ROLES, permissions_for_role
from backend.app.auth.sessions import (
    UNSAFE_METHODS,
    hash_token,
    session_is_expired,
    validate_csrf,
)
from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.models import (
    User,
    UserSession,
    Workspace,
    WorkspaceMembership,
    utcnow,
)


@dataclass(frozen=True)
class RequestContext:
    user: User
    workspace: Workspace
    membership: WorkspaceMembership
    session: UserSession
    role: str
    permissions: FrozenSet[str]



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


def get_optional_session(
    request: Request,
    db: Session = Depends(get_db),
) -> UserSession | None:
    """Return a validated session if a cookie is present; otherwise None."""
    if not request.cookies.get(settings.SESSION_COOKIE_NAME):
        return None
    return get_current_session(request, db)


def get_workspace_context(
    workspace_id: int,
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> RequestContext:
    """Resolve a path workspace after verifying the caller's active membership.

    ``workspace_id`` is a resource selector here, not authorization proof. An
    archived/inaccessible workspace intentionally returns 404 to avoid
    disclosing its existence.
    """
    user = session.user
    if user is None or not user.is_active:
        raise _unauthenticated()

    membership = (
        db.query(WorkspaceMembership)
        .join(Workspace, Workspace.id == WorkspaceMembership.workspace_id)
        .filter(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == user.id,
            WorkspaceMembership.status == "active",
            Workspace.is_active.is_(True),
            Workspace.deleted_at.is_(None),
        )
        .first()
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found",
        )

    workspace = membership.workspace
    if membership.role not in VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The workspace membership role is not recognized.",
        )

    return RequestContext(
        user=user,
        workspace=workspace,
        membership=membership,
        session=session,
        role=membership.role,
        permissions=permissions_for_role(membership.role),
    )


def get_current_workspace(
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> RequestContext:
    """Resolve the session's active workspace after verifying membership.

    A workspace ID supplied by the browser in a header, query or body is never
    consulted here. The only selection sources are the server-side session and
    an unambiguous single active membership.
    """
    user = session.user
    if user is None or not user.is_active:
        raise _unauthenticated()

    memberships = (
        db.query(WorkspaceMembership)
        .join(Workspace, Workspace.id == WorkspaceMembership.workspace_id)
        .filter(
            WorkspaceMembership.user_id == user.id,
            WorkspaceMembership.status == "active",
            Workspace.is_active.is_(True),
            Workspace.deleted_at.is_(None),
        )
        .all()
    )

    if not memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No active workspace membership is available.",
        )

    membership = None
    if session.active_workspace_id is not None:
        membership = next(
            (
                candidate
                for candidate in memberships
                if candidate.workspace_id == session.active_workspace_id
            ),
            None,
        )
        if membership is None:
            # The selected workspace is no longer available. If exactly one
            # authorized membership remains, preserve automatic selection;
            # otherwise fail closed rather than guessing.
            if len(memberships) == 1:
                membership = memberships[0]
                session.active_workspace_id = membership.workspace_id
                db.commit()
            else:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="The selected workspace is not available.",
                )
    elif len(memberships) == 1:
        membership = memberships[0]
        session.active_workspace_id = membership.workspace_id
        db.commit()
    else:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Workspace selection is required before accessing CRM data.",
        )

    workspace = membership.workspace
    if (
        workspace is None
        or not workspace.is_active
        or workspace.deleted_at is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The selected workspace is not available.",
        )
    if membership.role not in VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The workspace membership role is not recognized.",
        )

    return RequestContext(
        user=user,
        workspace=workspace,
        membership=membership,
        session=session,
        role=membership.role,
        permissions=permissions_for_role(membership.role),
    )
