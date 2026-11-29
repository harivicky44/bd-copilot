"""Workspace invitations and safe token redemption."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import (
    RequestContext,
    get_optional_session,
    get_workspace_context,
)
from backend.app.auth.permissions import ensure_permission
from backend.app.auth.roles import MEMBERS_MANAGE
from backend.app.database import get_db
from backend.app.config import settings
from backend.app.email.outbox import invitation_delivery_status
from backend.app.models.models import UserSession, WorkspaceInvitation
from backend.app.schemas.team import (
    InvitationAcceptRequest,
    InvitationAcceptResponse,
    InvitationCreateRequest,
    InvitationDeliveryOut,
    InvitationOut,
)
from backend.app.services.invitation_service import (
    accept_invitation,
    create_invitation,
    invitation_status,
    resend_invitation,
    revoke_invitation,
)

router = APIRouter(tags=["Invitations"])


def _invitation_out(
    db: Session, invitation: WorkspaceInvitation
) -> InvitationOut:
    delivery = invitation_delivery_status(db, invitation.id)
    if (
        not settings.EMAIL_DELIVERY_ENABLED
        and settings.ENVIRONMENT in {"development", "local", "test"}
        and delivery in {"not_queued", "pending", "processing", "retry_scheduled"}
    ):
        delivery = "dev_outbox"
    return InvitationOut(
        id=invitation.id,
        email=invitation.email_normalized,
        role=invitation.role,
        status=invitation_status(invitation),
        invited_by_user_id=invitation.invited_by_user_id,
        expires_at=invitation.expires_at,
        accepted_at=invitation.accepted_at,
        accepted_by_user_id=invitation.accepted_by_user_id,
        revoked_at=invitation.revoked_at,
        created_at=invitation.created_at,
        delivery=delivery,
    )


def _delivery_out(
    db: Session, invitation: WorkspaceInvitation
) -> InvitationDeliveryOut:
    invitation_out = _invitation_out(db, invitation)
    if not invitation_out.delivery:
        invitation_out.delivery = "unknown"
    return InvitationDeliveryOut(**invitation_out.model_dump())


def _invitation_for_workspace(
    db: Session,
    workspace_id: int,
    invitation_id: int,
) -> WorkspaceInvitation:
    invitation = (
        db.query(WorkspaceInvitation)
        .filter(
            WorkspaceInvitation.id == invitation_id,
            WorkspaceInvitation.workspace_id == workspace_id,
        )
        .first()
    )
    if invitation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found",
        )
    return invitation


@router.post(
    "/workspaces/{workspace_id}/invitations",
    response_model=InvitationDeliveryOut,
)
def create_workspace_invitation(
    workspace_id: int,
    payload: InvitationCreateRequest,
    request: Request,
    ctx: RequestContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    ensure_permission(ctx, MEMBERS_MANAGE)
    invitation, _raw_token = create_invitation(
        db,
        workspace=ctx.workspace,
        email=payload.email,
        role=payload.role,
        invited_by_user_id=ctx.user.id,
        request=request,
    )
    return _delivery_out(db, invitation)


@router.get(
    "/workspaces/{workspace_id}/invitations",
    response_model=List[InvitationOut],
)
def list_workspace_invitations(
    workspace_id: int,
    ctx: RequestContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    ensure_permission(ctx, MEMBERS_MANAGE)
    invitations = (
        db.query(WorkspaceInvitation)
        .filter(WorkspaceInvitation.workspace_id == workspace_id)
        .order_by(WorkspaceInvitation.created_at.desc(), WorkspaceInvitation.id.desc())
        .all()
    )
    return [_invitation_out(db, invitation) for invitation in invitations]


@router.post(
    "/workspaces/{workspace_id}/invitations/{invitation_id}/revoke",
    response_model=InvitationOut,
)
def revoke_workspace_invitation(
    workspace_id: int,
    invitation_id: int,
    request: Request,
    ctx: RequestContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    ensure_permission(ctx, MEMBERS_MANAGE)
    invitation = _invitation_for_workspace(db, workspace_id, invitation_id)
    revoked = revoke_invitation(
        db,
        invitation=invitation,
        actor_user_id=ctx.user.id,
        request=request,
    )
    return _invitation_out(db, revoked)


@router.post(
    "/workspaces/{workspace_id}/invitations/{invitation_id}/resend",
    response_model=InvitationDeliveryOut,
)
def resend_workspace_invitation(
    workspace_id: int,
    invitation_id: int,
    request: Request,
    ctx: RequestContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    ensure_permission(ctx, MEMBERS_MANAGE)
    invitation = _invitation_for_workspace(db, workspace_id, invitation_id)
    refreshed, _raw_token = resend_invitation(
        db,
        invitation=invitation,
        actor_user_id=ctx.user.id,
        request=request,
    )
    return _delivery_out(db, refreshed)


@router.post("/invitations/accept", response_model=InvitationAcceptResponse)
def accept_workspace_invitation(
    payload: InvitationAcceptRequest,
    request: Request,
    session: Optional[UserSession] = Depends(get_optional_session),
    db: Session = Depends(get_db),
):
    authenticated_user = session.user if session is not None else None
    invitation, workspace, user, membership = accept_invitation(
        db,
        token=payload.token,
        authenticated_user=authenticated_user,
        name=payload.name,
        password=payload.password,
        request=request,
    )
    return InvitationAcceptResponse(
        status="accepted",
        workspace_id=workspace.id,
        workspace_name=workspace.name,
        role=membership.role,
        user_id=user.id,
        email=user.email,
        email_verified=user.email_verified_at is not None,
    )
