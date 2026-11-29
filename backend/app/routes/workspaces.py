"""Workspace lifecycle, membership, ownership and audit APIs."""

import datetime
import json
import re
import uuid
from typing import List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from backend.app.auth.schemas import MessageResponse
from backend.app.auth.dependencies import (
    RequestContext,
    get_current_session,
    get_current_user,
    get_current_workspace,
    get_workspace_context,
)
from backend.app.auth.permissions import ensure_permission
from backend.app.auth.roles import (
    AUDIT_READ,
    MEMBERS_MANAGE,
    OWNERSHIP_TRANSFER,
    ROLE_ADMIN,
    ROLE_OWNER,
    WORKSPACE_ARCHIVE,
)
from backend.app.database import get_db
from backend.app.models.models import (
    AuditEvent,
    User,
    UserSession,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.schemas.schemas import PaginatedResponse
from backend.app.schemas.team import (
    AuditEventOut,
    CurrentWorkspaceOut,
    MemberOut,
    MemberUpdateRequest,
    OwnershipTransferRequest,
    OwnershipTransferResponse,
    WorkspaceArchiveResponse,
    WorkspaceCreateRequest,
    WorkspaceOut,
)
from backend.app.services.pagination import (
    is_paginated_request,
    normalize_page,
    paginated_response,
    set_pagination_headers,
)
from backend.app.services.audit_service import audit_event_query, record_audit_event
from backend.app.services.linkedin_connections import cleanup_workspace_member_connection
from backend.app.time_utils import local_date_range_to_naive_utc

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


def _workspace_out(
    workspace: Workspace,
    role: str,
    *,
    is_current: bool = False,
) -> WorkspaceOut:
    return WorkspaceOut(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        role=role,
        is_active=workspace.is_active,
        is_demo=workspace.is_demo,
        is_current=is_current,
        created_at=workspace.created_at,
        updated_at=workspace.updated_at,
    )


def _current_out(ctx: RequestContext) -> CurrentWorkspaceOut:
    return CurrentWorkspaceOut(
        workspace=_workspace_out(ctx.workspace, ctx.role, is_current=True),
        role=ctx.role,
        permissions=sorted(ctx.permissions),
    )


def _member_out(membership: WorkspaceMembership) -> MemberOut:
    user = membership.user
    return MemberOut(
        user_id=membership.user_id,
        name=user.name,
        email=user.email,
        designation=user.designation,
        is_active=user.is_active,
        role=membership.role,
        status=membership.status,
        joined_at=membership.joined_at,
        created_at=membership.created_at,
    )


def _target_membership(
    db: Session,
    workspace_id: int,
    user_id: int,
) -> WorkspaceMembership:
    membership = (
        db.query(WorkspaceMembership)
        .filter(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == user_id,
        )
        .first()
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace member not found",
        )
    return membership


def _audit_out(event) -> AuditEventOut:
    metadata = {}
    if event.metadata_json:
        try:
            parsed = json.loads(event.metadata_json)
            if isinstance(parsed, dict):
                metadata = parsed
        except (TypeError, ValueError):
            metadata = {}
    return AuditEventOut(
        id=event.id,
        workspace_id=event.workspace_id,
        action=event.action,
        entity_type=event.entity_type,
        entity_id=event.entity_id,
        actor_user_id=event.actor_user_id,
        actor_name=event.actor.name if event.actor else None,
        metadata=metadata,
        created_at=event.created_at,
    )


@router.get("", response_model=List[WorkspaceOut])
def list_workspaces(
    session: UserSession = Depends(get_current_session),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    memberships = (
        db.query(WorkspaceMembership)
        .join(Workspace, Workspace.id == WorkspaceMembership.workspace_id)
        .filter(
            WorkspaceMembership.user_id == user.id,
            WorkspaceMembership.status == "active",
            Workspace.is_active.is_(True),
            Workspace.deleted_at.is_(None),
        )
        .order_by(Workspace.name.asc())
        .all()
    )
    return [
        _workspace_out(
            membership.workspace,
            membership.role,
            is_current=membership.workspace_id == session.active_workspace_id,
        )
        for membership in memberships
    ]


@router.post("", response_model=WorkspaceOut)
def create_workspace(
    payload: WorkspaceCreateRequest,
    request: Request,
    session: UserSession = Depends(get_current_session),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    base_slug = re.sub(r"[^a-z0-9]+", "-", payload.name.lower()).strip("-")[:80] or "workspace"
    slug = f"{base_slug}-{uuid.uuid4().hex[:8]}"
    workspace = Workspace(
        name=payload.name,
        slug=slug,
        owner_user_id=user.id,
        is_active=True,
        is_demo=False,
    )
    db.add(workspace)
    db.flush()

    membership = WorkspaceMembership(
        workspace_id=workspace.id,
        user_id=user.id,
        role=ROLE_OWNER,
        status="active",
        joined_at=utcnow(),
    )
    db.add(membership)
    record_audit_event(
        db,
        action="workspace.created",
        workspace_id=workspace.id,
        actor_user_id=user.id,
        entity_type="workspace",
        entity_id=workspace.id,
        request=request,
    )
    session.active_workspace_id = workspace.id
    db.commit()
    db.refresh(workspace)
    return _workspace_out(workspace, ROLE_OWNER, is_current=True)


@router.get("/current", response_model=CurrentWorkspaceOut)
def current_workspace(
    ctx: RequestContext = Depends(get_current_workspace),
):
    return _current_out(ctx)


@router.post("/{workspace_id}/select", response_model=CurrentWorkspaceOut)
def select_workspace(
    request: Request,
    ctx: RequestContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    ctx.session.active_workspace_id = ctx.workspace.id
    record_audit_event(
        db,
        action="workspace.selected",
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        entity_type="workspace",
        entity_id=ctx.workspace.id,
        metadata={"role": ctx.role},
        request=request,
    )
    db.commit()
    return _current_out(ctx)


@router.post("/{workspace_id}/archive", response_model=WorkspaceArchiveResponse)
def archive_workspace(
    request: Request,
    ctx: RequestContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    ensure_permission(ctx, WORKSPACE_ARCHIVE)
    if not ctx.workspace.is_active or ctx.workspace.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Workspace not found")

    ctx.workspace.is_active = False
    ctx.workspace.deleted_at = utcnow()
    # Do not delete CRM data. Clear active selections so archived workspaces
    # cannot remain the session's current workspace.
    db.query(UserSession).filter(
        UserSession.active_workspace_id == ctx.workspace.id
    ).update(
        {UserSession.active_workspace_id: None},
        synchronize_session=False,
    )
    record_audit_event(
        db,
        action="workspace.archived",
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        entity_type="workspace",
        entity_id=ctx.workspace.id,
        request=request,
    )
    db.commit()
    return WorkspaceArchiveResponse(
        status="success",
        workspace_id=ctx.workspace.id,
        archived=True,
    )


@router.get("/{workspace_id}/members", response_model=List[MemberOut])
def list_members(
    ctx: RequestContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    memberships = (
        db.query(WorkspaceMembership)
        .filter(WorkspaceMembership.workspace_id == ctx.workspace.id)
        .order_by(WorkspaceMembership.created_at.asc(), WorkspaceMembership.id.asc())
        .all()
    )
    return [_member_out(membership) for membership in memberships]


@router.get("/{workspace_id}/members/{user_id}", response_model=MemberOut)
def get_member(
    user_id: int,
    ctx: RequestContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    return _member_out(_target_membership(db, ctx.workspace.id, user_id))


@router.patch("/{workspace_id}/members/{user_id}", response_model=MemberOut)
def update_member(
    user_id: int,
    payload: MemberUpdateRequest,
    request: Request,
    ctx: RequestContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    ensure_permission(ctx, MEMBERS_MANAGE)
    membership = _target_membership(db, ctx.workspace.id, user_id)

    if membership.role == ROLE_OWNER:
        raise HTTPException(
            status_code=403,
            detail="Owner membership cannot be changed here. Use ownership transfer.",
        )

    if payload.role is not None and payload.role != membership.role:
        previous_role = membership.role
        membership.role = payload.role
        record_audit_event(
            db,
            action="membership.role_changed",
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            entity_type="workspace_membership",
            entity_id=membership.id,
            metadata={"from": previous_role, "to": payload.role},
            request=request,
        )

    if payload.status is not None and payload.status != membership.status:
        previous_status = membership.status
        membership.status = payload.status
        action = "membership.reactivated" if payload.status == "active" else "membership.suspended"
        record_audit_event(
            db,
            action=action,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            entity_type="workspace_membership",
            entity_id=membership.id,
            metadata={"from": previous_status, "to": payload.status},
            request=request,
        )
        if payload.status == "suspended":
            cleanup_workspace_member_connection(
                db,
                workspace_id=ctx.workspace.id,
                user_id=membership.user_id,
                actor_user_id=ctx.user.id,
                reason="membership_suspended",
                request=request,
            )

    db.commit()
    db.refresh(membership)
    return _member_out(membership)


@router.delete("/{workspace_id}/members/{user_id}", response_model=MessageResponse)
def remove_member(
    user_id: int,
    request: Request,
    ctx: RequestContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    ensure_permission(ctx, MEMBERS_MANAGE)
    membership = _target_membership(db, ctx.workspace.id, user_id)
    if membership.role == ROLE_OWNER:
        raise HTTPException(
            status_code=403,
            detail="The workspace Owner cannot be removed.",
        )

    record_audit_event(
        db,
        action="membership.removed",
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        entity_type="workspace_membership",
        entity_id=membership.id,
        metadata={"role": membership.role, "target_user_id": membership.user_id},
        request=request,
    )
    cleanup_workspace_member_connection(
        db,
        workspace_id=ctx.workspace.id,
        user_id=membership.user_id,
        actor_user_id=ctx.user.id,
        reason="membership_removed",
        request=request,
    )
    db.delete(membership)
    db.commit()
    return MessageResponse(status="success", message="Workspace member removed.")


@router.post(
    "/{workspace_id}/transfer-ownership",
    response_model=OwnershipTransferResponse,
)
def transfer_ownership(
    payload: OwnershipTransferRequest,
    request: Request,
    ctx: RequestContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    ensure_permission(ctx, OWNERSHIP_TRANSFER)

    # Serialize all ownership changes for this workspace. The dependency
    # context was read before this transaction; refresh it after acquiring the
    # lock so a concurrent transfer cannot leave multiple Owners.
    workspace = (
        db.query(Workspace)
        .filter(Workspace.id == ctx.workspace.id)
        .populate_existing()
        .with_for_update()
        .one()
    )
    actor_membership = (
        db.query(WorkspaceMembership)
        .filter(WorkspaceMembership.id == ctx.membership.id)
        .populate_existing()
        .with_for_update()
        .one()
    )
    if workspace.owner_user_id != ctx.user.id or actor_membership.role != ROLE_OWNER:
        raise HTTPException(
            status_code=403,
            detail="Only the current workspace Owner can transfer ownership.",
        )
    if payload.user_id == ctx.user.id:
        raise HTTPException(
            status_code=400,
            detail="Ownership must be transferred to another member.",
        )

    target = _target_membership(db, workspace.id, payload.user_id)
    db.refresh(target, with_for_update=True)
    if target.status != "active" or not target.user.is_active:
        raise HTTPException(
            status_code=422,
            detail="Ownership can only be transferred to an active member.",
        )
    if target.role == ROLE_OWNER:
        raise HTTPException(status_code=409, detail="The target is already the Owner.")

    target.role = ROLE_OWNER
    actor_membership.role = ROLE_ADMIN
    ctx.membership.role = ROLE_ADMIN
    workspace.owner_user_id = target.user_id
    record_audit_event(
        db,
        action="workspace.owner_transferred",
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        entity_type="workspace_membership",
        entity_id=target.id,
        metadata={"new_owner_user_id": target.user_id},
        request=request,
    )
    db.commit()
    return OwnershipTransferResponse(
        status="success",
        workspace_id=ctx.workspace.id,
        owner_user_id=target.user_id,
    )


@router.get(
    "/{workspace_id}/audit",
    response_model=Union[List[AuditEventOut], PaginatedResponse[AuditEventOut]],
)
def get_audit_log(
    workspace_id: int,
    response: Response,
    limit: int = Query(100, ge=1, le=500),
    actor_user_id: Optional[int] = Query(None),
    entity_type: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    date_from: Optional[datetime.date] = Query(None),
    date_to: Optional[datetime.date] = Query(None),
    page: Optional[int] = Query(None, ge=1),
    page_size: Optional[int] = Query(None, ge=1, le=100),
    ctx: RequestContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    ensure_permission(ctx, AUDIT_READ)
    start_utc = end_utc = None
    if date_from is not None or date_to is not None:
        if date_from is None or date_to is None:
            raise HTTPException(
                status_code=422,
                detail="Both date_from and date_to are required.",
            )
        if date_to < date_from:
            raise HTTPException(
                status_code=422,
                detail="date_to must be on or after date_from.",
            )
        start_utc, end_utc = local_date_range_to_naive_utc(
            date_from,
            date_to,
            ctx.user.timezone or "UTC",
        )

    query = audit_event_query(
        db,
        workspace_id,
        actor_user_id=actor_user_id,
        entity_type=entity_type,
        action=action,
        start_utc=start_utc,
        end_utc=end_utc,
    )
    paginated = is_paginated_request(page, page_size)
    if paginated:
        resolved_page, resolved_size = normalize_page(page, page_size)
        total = query.order_by(None).count()
        events = (
            query.order_by(
                AuditEvent.created_at.desc(),
                AuditEvent.id.desc(),
            )
            .offset((resolved_page - 1) * resolved_size)
            .limit(resolved_size)
            .all()
        )
        set_pagination_headers(response, total, resolved_page, resolved_size)
        return paginated_response(
            [_audit_out(event) for event in events],
            total,
            resolved_page,
            resolved_size,
        )
    events = query.order_by(
        AuditEvent.created_at.desc(),
        AuditEvent.id.desc(),
    ).limit(limit).all()
    return [_audit_out(event) for event in events]
