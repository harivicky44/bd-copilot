"""Workspace/account deletion lifecycle endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import (
    RequestContext,
    get_current_user,
    get_current_workspace,
)
from backend.app.auth.permissions import ensure_permission
from backend.app.auth.roles import WORKSPACE_DELETE
from backend.app.database import get_db
from backend.app.exports.errors import DataLifecycleError
from backend.app.models.models import User
from backend.app.schemas.data_lifecycle import (
    AccountDeletionPreviewOut,
    AccountDeletionRequest,
    AccountDeletionResponse,
    AccountDeletionStatusOut,
    WorkspaceDeletionPreviewOut,
    WorkspaceDeletionRequest,
    WorkspaceDeletionResponse,
    WorkspaceDeletionStatusOut,
)
from backend.app.services.data_lifecycle import (
    account_deletion_preview,
    cancel_workspace_deletion,
    deletion_status,
    request_account_deletion,
    request_workspace_deletion,
    workspace_deletion_preview,
)


router = APIRouter(prefix="/data-lifecycle", tags=["Data lifecycle"])


def _raise_lifecycle(exc: DataLifecycleError):
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": str(exc)},
    ) from exc


@router.get(
    "/workspace/deletion/preview",
    response_model=WorkspaceDeletionPreviewOut,
)
def preview_workspace_deletion(
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    ensure_permission(ctx, WORKSPACE_DELETE)
    return workspace_deletion_preview(db, ctx.workspace)


@router.post(
    "/workspace/deletion/request",
    response_model=WorkspaceDeletionResponse,
)
def create_workspace_deletion_request(
    payload: WorkspaceDeletionRequest,
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    ensure_permission(ctx, WORKSPACE_DELETE)
    try:
        result = request_workspace_deletion(
            db,
            workspace=ctx.workspace,
            user=ctx.user,
            current_password=payload.current_password,
            confirm_workspace_name=payload.confirm_workspace_name,
            reason=payload.reason,
            request=request,
        )
    except DataLifecycleError as exc:
        _raise_lifecycle(exc)
    return result


@router.post(
    "/workspaces/{workspace_id}/deletion/cancel",
    response_model=dict,
)
def cancel_workspace_deletion_request(
    workspace_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return cancel_workspace_deletion(
            db,
            workspace_id=workspace_id,
            user=user,
            request=request,
        )
    except DataLifecycleError as exc:
        _raise_lifecycle(exc)


@router.get(
    "/account/deletion/preview",
    response_model=AccountDeletionPreviewOut,
)
def preview_account_deletion(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return account_deletion_preview(db, user)


@router.post(
    "/account/deletion/request",
    response_model=AccountDeletionResponse,
)
def create_account_deletion_request(
    payload: AccountDeletionRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return request_account_deletion(
            db,
            user=user,
            current_password=payload.current_password,
            confirm_email=payload.confirm_email,
            reason=payload.reason,
            request=request,
        )
    except DataLifecycleError as exc:
        _raise_lifecycle(exc)


@router.get(
    "/account/deletion/status",
    response_model=AccountDeletionStatusOut,
)
def account_deletion_status(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return deletion_status(
            db,
            scope="account",
            user_id=user.id,
        )
    except DataLifecycleError as exc:
        _raise_lifecycle(exc)


@router.get(
    "/workspace/deletion/status",
    response_model=WorkspaceDeletionStatusOut,
)
def workspace_deletion_status(
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    ensure_permission(ctx, WORKSPACE_DELETE)
    try:
        return deletion_status(
            db,
            scope="workspace",
            workspace_id=ctx.workspace.id,
        )
    except DataLifecycleError as exc:
        _raise_lifecycle(exc)
