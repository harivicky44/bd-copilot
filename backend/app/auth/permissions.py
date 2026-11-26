"""Permission dependencies and record-level authorization rules."""

from collections.abc import Callable

from fastapi import Depends, HTTPException, status

from backend.app.auth.dependencies import RequestContext, get_current_workspace
from backend.app.auth.roles import CRM_DELETE, CRM_UPDATE, ROLE_MEMBER


def require_permission(permission: str) -> Callable:
    def dependency(
        ctx: RequestContext = Depends(get_current_workspace),
    ) -> RequestContext:
        ensure_permission(ctx, permission)
        return ctx

    return dependency


def ensure_permission(ctx: RequestContext, permission: str) -> None:
    if permission not in ctx.permissions:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action.",
        )


def ensure_can_update_record(ctx: RequestContext, record) -> None:
    if CRM_UPDATE in ctx.permissions:
        return
    if ctx.role == ROLE_MEMBER:
        if (
            getattr(record, "created_by_user_id", None) == ctx.user.id
            or getattr(record, "owner_id", None) == ctx.user.id
        ):
            return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have permission to edit this record.",
    )


def ensure_can_delete_record(ctx: RequestContext) -> None:
    if CRM_DELETE not in ctx.permissions:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to delete records.",
        )
