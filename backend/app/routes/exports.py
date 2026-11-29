"""Authenticated export job and download endpoints."""

from __future__ import annotations

import shutil
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from backend.app.auth.dependencies import (
    RequestContext,
    get_current_session,
    get_current_user,
    get_current_workspace,
)
from backend.app.auth.permissions import ensure_permission
from backend.app.auth.roles import WORKSPACE_EXPORT
from backend.app.database import get_db
from backend.app.exports.errors import DataLifecycleError
from backend.app.exports.service import (
    authorize_download,
    cancel_export,
    create_account_export,
    create_workspace_export,
    get_export,
    list_exports,
    prepare_download,
    _job_out,
)
from backend.app.models.models import User, UserSession, Workspace, WorkspaceMembership
from backend.app.schemas.data_lifecycle import ExportOut


router = APIRouter(prefix="/exports", tags=["Exports"])


def _raise_export(exc: DataLifecycleError):
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": str(exc)},
    ) from exc


def _active_workspace(
    session: UserSession,
    user: User,
    db: Session,
) -> Optional[Workspace]:
    if session.active_workspace_id is None:
        return None
    membership = (
        db.query(WorkspaceMembership)
        .join(Workspace, Workspace.id == WorkspaceMembership.workspace_id)
        .filter(
            WorkspaceMembership.workspace_id == session.active_workspace_id,
            WorkspaceMembership.user_id == user.id,
            WorkspaceMembership.status == "active",
            Workspace.is_active.is_(True),
            Workspace.deleted_at.is_(None),
        )
        .first()
    )
    return membership.workspace if membership is not None else None


@router.post("/workspace", response_model=ExportOut)
def request_workspace_export(
    request: Request,
    ctx: RequestContext = Depends(get_current_workspace),
    db: Session = Depends(get_db),
):
    ensure_permission(ctx, WORKSPACE_EXPORT)
    try:
        job = create_workspace_export(
            db,
            workspace=ctx.workspace,
            user=ctx.user,
        )
    except DataLifecycleError as exc:
        _raise_export(exc)
    return _job_out(job)


@router.post("/account", response_model=ExportOut)
def request_account_export(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        job = create_account_export(db, user=user)
    except DataLifecycleError as exc:
        _raise_export(exc)
    return _job_out(job)


@router.get("", response_model=list[ExportOut])
def list_my_exports(
    session: UserSession = Depends(get_current_session),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list_exports(
        db,
        user=user,
        workspace=_active_workspace(session, user, db),
    )


def _authorize_view(
    ctx_workspace: Optional[Workspace],
    user: User,
    job,
) -> None:
    if job.requested_by_user_id != user.id:
        raise HTTPException(status_code=403, detail="This export belongs to another user.")
    if job.scope == "workspace":
        if (
            ctx_workspace is None
            or job.workspace_id != ctx_workspace.id
            or ctx_workspace.owner_user_id != user.id
        ):
            raise HTTPException(
                status_code=403,
                detail="Only the workspace Owner can access this export.",
            )


@router.get("/{export_id}", response_model=ExportOut)
def get_export_status(
    export_id: str,
    session: UserSession = Depends(get_current_session),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        job = get_export(db, export_id)
    except DataLifecycleError as exc:
        _raise_export(exc)
    _authorize_view(_active_workspace(session, user, db), user, job)
    return _job_out(job)


@router.get("/{export_id}/download")
def download_export(
    export_id: str,
    session: UserSession = Depends(get_current_session),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        job = get_export(db, export_id)
        workspace = _active_workspace(session, user, db)
        authorize_download(
            db,
            job=job,
            user=user,
            current_workspace=workspace,
        )
        zip_path, filename, work_dir = prepare_download(db, job, user=user)
    except DataLifecycleError as exc:
        _raise_export(exc)
    return FileResponse(
        path=zip_path,
        media_type="application/zip",
        filename=filename,
        headers={
            "Cache-Control": "no-store, private",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
        },
        background=BackgroundTask(shutil.rmtree, work_dir, ignore_errors=True),
    )


@router.delete("/{export_id}", response_model=ExportOut)
def cancel_my_export(
    export_id: str,
    session: UserSession = Depends(get_current_session),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        job = get_export(db, export_id)
        _authorize_view(_active_workspace(session, user, db), user, job)
        return cancel_export(db, job=job, user=user)
    except DataLifecycleError as exc:
        _raise_export(exc)
    return None
