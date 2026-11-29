"""Workspace invitation lifecycle and safe redemption."""

import datetime
import hashlib
import secrets
from typing import Optional
from urllib.parse import quote

from fastapi import HTTPException, Request, status
from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.auth.passwords import hash_password, validate_password
from backend.app.auth.roles import (
    ROLE_ADMIN,
    ROLE_MANAGER,
    ROLE_MEMBER,
    ROLE_VIEWER,
)
from backend.app.config import settings
from backend.app.models.models import (
    User,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
    utcnow,
)
from backend.app.email.outbox import (
    EmailDeliveryUnavailable,
    cancel_invitation_messages,
    enqueue_email,
)
from backend.app.email.templates import invitation_email
from backend.app.email.workflows import EmailWorkflowError, enforce_cooldown
from backend.app.services.audit_service import record_audit_event
from backend.app.services.dev_outbox import is_enabled, record_invitation


ASSIGNABLE_ROLES = {ROLE_ADMIN, ROLE_MANAGER, ROLE_MEMBER, ROLE_VIEWER}


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_invitation_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_invitation_token() -> str:
    return secrets.token_urlsafe(32)


def invitation_status(invitation: WorkspaceInvitation, now: Optional[datetime.datetime] = None) -> str:
    now = now or utcnow()
    if invitation.accepted_at is not None:
        return "accepted"
    if invitation.revoked_at is not None:
        return "revoked"
    if invitation.expires_at is not None and invitation.expires_at <= now:
        return "expired"
    return "pending"


def _require_delivery() -> None:
    if not settings.EMAIL_DELIVERY_ENABLED and not is_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Invitation delivery is not configured. "
                "Real email delivery is not available in this environment."
            ),
        )


def _invitation_link(raw_token: str) -> str:
    return (
        f"{settings.PUBLIC_APP_BASE_URL.rstrip('/')}/#invite?"
        f"token={quote(raw_token)}"
    )


def _queue_invitation_email(
    db: Session,
    *,
    workspace: Workspace,
    invitation: WorkspaceInvitation,
    raw_token: str,
    inviter_name: Optional[str],
) -> None:
    try:
        enqueue_email(
            db,
            recipient_email=invitation.email_normalized,
            template_type="workspace_invitation",
            content=invitation_email(
                workspace_name=workspace.name,
                inviter_name=inviter_name,
                role=invitation.role,
                expires_at=invitation.expires_at.isoformat(),
                link=_invitation_link(raw_token),
            ),
            workspace_id=workspace.id,
            invitation_id=invitation.id,
            deduplication_key=f"invitation:{invitation.id}:{invitation.token_hash}",
            context={
                "invitation_id": invitation.id,
                "email": invitation.email_normalized,
                "token": raw_token,
                "purpose": "workspace_invitation",
            },
        )
    except EmailDeliveryUnavailable as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Transactional email encryption is not configured; the "
                "invitation was not created."
            ),
        ) from exc


def _validate_invitation_role(role: str) -> str:
    if role not in ASSIGNABLE_ROLES:
        raise HTTPException(
            status_code=422,
            detail="Invitation role cannot be Owner.",
        )
    return role


def _user_by_email(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter(func.lower(User.email) == email).first()


def _membership_for_user(db: Session, workspace_id: int, user_id: int) -> Optional[WorkspaceMembership]:
    return (
        db.query(WorkspaceMembership)
        .filter(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == user_id,
        )
        .first()
    )


def _pending_invitation(
    db: Session,
    workspace_id: int,
    email: str,
    now: datetime.datetime,
) -> Optional[WorkspaceInvitation]:
    return (
        db.query(WorkspaceInvitation)
        .filter(
            WorkspaceInvitation.workspace_id == workspace_id,
            WorkspaceInvitation.email_normalized == email,
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
            WorkspaceInvitation.expires_at > now,
        )
        .first()
    )


def _enforce_invitation_cooldown(
    db: Session, *, workspace_id: int, email: str
) -> None:
    digest = hashlib.sha256(normalize_email(email).encode("utf-8")).hexdigest()
    try:
        enforce_cooldown(db, key=f"invitation:{workspace_id}:{digest}")
    except EmailWorkflowError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc),
        ) from exc


def create_invitation(
    db: Session,
    *,
    workspace: Workspace,
    email: str,
    role: str,
    invited_by_user_id: int,
    request: Optional[Request] = None,
) -> tuple[WorkspaceInvitation, str]:
    _require_delivery()
    email = normalize_email(email)
    role = _validate_invitation_role(role)
    now = utcnow()

    existing_user = _user_by_email(db, email)
    if existing_user is not None:
        membership = _membership_for_user(db, workspace.id, existing_user.id)
        if membership is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="That user already belongs to this workspace.",
            )

    if _pending_invitation(db, workspace.id, email, now) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A pending invitation already exists for that email.",
        )

    _enforce_invitation_cooldown(db, workspace_id=workspace.id, email=email)

    raw_token = generate_invitation_token()
    invitation = WorkspaceInvitation(
        workspace_id=workspace.id,
        email_normalized=email,
        role=role,
        token_hash=hash_invitation_token(raw_token),
        invited_by_user_id=invited_by_user_id,
        expires_at=now + datetime.timedelta(days=max(1, settings.INVITATION_EXPIRY_DAYS)),
        created_at=now,
    )
    db.add(invitation)
    db.flush()

    record_audit_event(
        db,
        action="invitation.created",
        workspace_id=workspace.id,
        actor_user_id=invited_by_user_id,
        entity_type="workspace_invitation",
        entity_id=invitation.id,
        metadata={"role": role},
        request=request,
    )
    inviter = db.get(User, invited_by_user_id)
    _queue_invitation_email(
        db,
        workspace=workspace,
        invitation=invitation,
        raw_token=raw_token,
        inviter_name=inviter.name if inviter else None,
    )
    db.commit()
    db.refresh(invitation)

    record_invitation(
        invitation_id=invitation.id,
        workspace_id=workspace.id,
        email=email,
        role=role,
        token=raw_token,
        expires_at=invitation.expires_at.isoformat(),
        invited_by_user_id=invited_by_user_id,
    )
    return invitation, raw_token


def resend_invitation(
    db: Session,
    *,
    invitation: WorkspaceInvitation,
    actor_user_id: int,
    request: Optional[Request] = None,
) -> tuple[WorkspaceInvitation, str]:
    _require_delivery()
    now = utcnow()
    if invitation.accepted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Accepted invitations cannot be resent.",
        )
    if invitation.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Revoked invitations cannot be resent; create a new invitation.",
        )
    if invitation.role not in ASSIGNABLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This invitation has an invalid role.",
        )

    _enforce_invitation_cooldown(
        db,
        workspace_id=invitation.workspace_id,
        email=invitation.email_normalized,
    )

    cancel_invitation_messages(db, invitation.id)
    raw_token = generate_invitation_token()
    invitation.token_hash = hash_invitation_token(raw_token)
    invitation.expires_at = now + datetime.timedelta(days=max(1, settings.INVITATION_EXPIRY_DAYS))
    invitation.accepted_at = None
    invitation.accepted_by_user_id = None
    invitation.revoked_at = None

    record_audit_event(
        db,
        action="invitation.resent",
        workspace_id=invitation.workspace_id,
        actor_user_id=actor_user_id,
        entity_type="workspace_invitation",
        entity_id=invitation.id,
        metadata={"role": invitation.role},
        request=request,
    )
    inviter = db.get(User, actor_user_id)
    _queue_invitation_email(
        db,
        workspace=invitation.workspace,
        invitation=invitation,
        raw_token=raw_token,
        inviter_name=inviter.name if inviter else None,
    )
    db.commit()
    db.refresh(invitation)

    record_invitation(
        invitation_id=invitation.id,
        workspace_id=invitation.workspace_id,
        email=invitation.email_normalized,
        role=invitation.role,
        token=raw_token,
        expires_at=invitation.expires_at.isoformat(),
        invited_by_user_id=actor_user_id,
    )
    return invitation, raw_token


def revoke_invitation(
    db: Session,
    *,
    invitation: WorkspaceInvitation,
    actor_user_id: int,
    request: Optional[Request] = None,
) -> WorkspaceInvitation:
    if invitation.accepted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Accepted invitations cannot be revoked.",
        )
    if invitation.revoked_at is None:
        cancel_invitation_messages(db, invitation.id)
        invitation.revoked_at = utcnow()
        record_audit_event(
            db,
            action="invitation.revoked",
            workspace_id=invitation.workspace_id,
            actor_user_id=actor_user_id,
            entity_type="workspace_invitation",
            entity_id=invitation.id,
            metadata={"role": invitation.role},
            request=request,
        )
        db.commit()
        db.refresh(invitation)
    return invitation


def accept_invitation(
    db: Session,
    *,
    token: str,
    authenticated_user: Optional[User],
    name: Optional[str],
    password: Optional[str],
    request: Optional[Request] = None,
) -> tuple[WorkspaceInvitation, Workspace, User, WorkspaceMembership]:
    now = utcnow()
    token_hash = hash_invitation_token(token)
    invitation = (
        db.query(WorkspaceInvitation)
        .filter(WorkspaceInvitation.token_hash == token_hash)
        .first()
    )
    if invitation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found or invalid.",
        )

    if (
        invitation.accepted_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Invitation is no longer valid.",
        )

    workspace = (
        db.query(Workspace)
        .filter(
            Workspace.id == invitation.workspace_id,
            Workspace.is_active.is_(True),
            Workspace.deleted_at.is_(None),
        )
        .first()
    )
    if workspace is None:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="The workspace is no longer available.",
        )
    if invitation.role not in ASSIGNABLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The invitation role is not valid.",
        )

    email = normalize_email(invitation.email_normalized)

    if authenticated_user is not None:
        if not authenticated_user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
            )
        if normalize_email(authenticated_user.email) != email:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="The invitation belongs to a different email address.",
            )
        user = authenticated_user
    else:
        existing = _user_by_email(db, email)
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="An account already exists for this invitation. Sign in to accept it.",
            )
        if not name or not name.strip():
            raise HTTPException(
                status_code=422,
                detail="A name is required to create the invited account.",
            )
        if not password:
            raise HTTPException(
                status_code=422,
                detail="A password is required to create the invited account.",
            )
        try:
            validate_password(password, email)
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail=str(exc),
            )
        user = User(
            name=name.strip(),
            email=email,
            password_hash=hash_password(password),
            is_active=True,
            email_verified_at=None,
        )
        db.add(user)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account already exists for this invitation. Sign in to accept it.",
            )

    existing_membership = _membership_for_user(db, workspace.id, user.id)
    if existing_membership is not None:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This user already belongs to the workspace.",
        )

    # Atomic single-use redemption. If another request consumed the invitation
    # between our lookup and update, rowcount is zero and the transaction is
    # rolled back (including any newly created user).
    result = db.execute(
        update(WorkspaceInvitation)
        .where(
            WorkspaceInvitation.id == invitation.id,
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
            WorkspaceInvitation.expires_at > now,
        )
        .values(accepted_at=now, accepted_by_user_id=user.id)
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invitation was already used or is no longer valid.",
        )

    membership = WorkspaceMembership(
        workspace_id=workspace.id,
        user_id=user.id,
        role=invitation.role,
        status="active",
        invited_by_user_id=invitation.invited_by_user_id,
        joined_at=now,
    )
    db.add(membership)
    db.flush()
    record_audit_event(
        db,
        action="membership.activated",
        workspace_id=workspace.id,
        actor_user_id=user.id,
        entity_type="workspace_membership",
        entity_id=membership.id,
        metadata={"role": invitation.role},
        request=request,
    )
    record_audit_event(
        db,
        action="invitation.accepted",
        workspace_id=workspace.id,
        actor_user_id=user.id,
        entity_type="workspace_invitation",
        entity_id=invitation.id,
        metadata={"role": invitation.role},
        request=request,
    )
    # Possession of the single-use link sent to this exact normalized address
    # is evidence of control. It never verifies a different address.
    if (
        user.email_verified_at is None
        and normalize_email(user.email) == email
    ):
        user.email_verified_at = now
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The membership could not be created because it already exists.",
        )
    db.refresh(invitation)
    db.refresh(membership)
    return invitation, workspace, user, membership
