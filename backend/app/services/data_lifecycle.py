"""Workspace/account deletion, preservation holds and impact previews."""

from __future__ import annotations

import datetime
import json
import secrets
from typing import Any, Optional

from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.auth.passwords import verify_password
from backend.app.config import settings
from backend.app.email.outbox import cancel_outbox_messages
from backend.app.exports.errors import (
    DataLifecycleError,
    DeletionBlockedError,
    DeletionNotFoundError,
    ExportForbiddenError,
    HoldBlockedError,
)
from backend.app.exports.service import (
    delete_export_artifacts_for_account,
    delete_export_artifacts_for_workspace,
)
from backend.app.models.models import (
    AIEvaluationResult,
    AIEvaluationRun,
    AIProviderCredential,
    AICrmContextPolicy,
    AIUsageAlert,
    AIUsagePolicy,
    AIUsageRecord,
    AIUsageReservation,
    Activity,
    AuditEvent,
    Company,
    DataExport,
    DataHold,
    DataProvenance,
    DeletionRequest,
    EmailOutbox,
    Goal,
    Lead,
    LinkedInConnection,
    LinkedInOAuthTransaction,
    LinkedInPostPublication,
    Opportunity,
    OpportunityHistory,
    Setting,
    Signal,
    Task,
    User,
    UserSession,
    UserToken,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.audit_service import record_audit_event
from backend.app.services.security_events import (
    record_platform_security_event,
    record_user_event,
)


WORKSPACE_DELETION_TABLES = (
    ("companies", Company),
    ("leads", Lead),
    ("activities", Activity),
    ("opportunities", Opportunity),
    ("opportunity_history", OpportunityHistory),
    ("tasks", Task),
    ("goals", Goal),
    ("signals", Signal),
    ("settings", Setting),
    ("data_provenance", DataProvenance),
    ("ai_provider_credentials", AIProviderCredential),
    ("ai_usage_records", AIUsageRecord),
    ("ai_usage_policies", AIUsagePolicy),
    ("ai_crm_context_policies", AICrmContextPolicy),
    ("ai_usage_reservations", AIUsageReservation),
    ("ai_usage_alerts", AIUsageAlert),
    ("ai_evaluation_results", AIEvaluationResult),
    ("ai_evaluation_runs", AIEvaluationRun),
    ("linkedin_connections", LinkedInConnection),
    ("linkedin_oauth_transactions", LinkedInOAuthTransaction),
    ("linkedin_post_publications", LinkedInPostPublication),
    ("workspace_invitations", WorkspaceInvitation),
    ("workspace_memberships", WorkspaceMembership),
)


def _active_workspace_hold(db: Session, workspace_id: int) -> DataHold | None:
    return (
        db.query(DataHold)
        .filter(
            DataHold.scope == "workspace",
            DataHold.workspace_id == workspace_id,
            DataHold.status == "active",
        )
        .first()
    )


def _active_account_hold(db: Session, user_id: int) -> DataHold | None:
    return (
        db.query(DataHold)
        .filter(
            DataHold.scope == "account",
            DataHold.target_user_id == user_id,
            DataHold.status == "active",
        )
        .first()
    )


def _pending_workspace_request(db: Session, workspace_id: int) -> DeletionRequest | None:
    return (
        db.query(DeletionRequest)
        .filter(
            DeletionRequest.scope == "workspace",
            DeletionRequest.workspace_id == workspace_id,
            DeletionRequest.status == "pending",
        )
        .order_by(DeletionRequest.id.desc())
        .first()
    )


def _pending_account_request(db: Session, user_id: int) -> DeletionRequest | None:
    return (
        db.query(DeletionRequest)
        .filter(
            DeletionRequest.scope == "account",
            DeletionRequest.target_user_id == user_id,
            DeletionRequest.status == "pending",
        )
        .order_by(DeletionRequest.id.desc())
        .first()
    )


def _processing_workspace_export(db: Session, workspace_id: int) -> DataExport | None:
    return (
        db.query(DataExport)
        .filter(
            DataExport.workspace_id == workspace_id,
            DataExport.status == "processing",
        )
        .first()
    )


def _processing_account_export(db: Session, user_id: int) -> DataExport | None:
    return (
        db.query(DataExport)
        .filter(
            DataExport.account_user_id == user_id,
            DataExport.status == "processing",
        )
        .first()
    )


def _workspace_counts(db: Session, workspace_id: int) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name, model in WORKSPACE_DELETION_TABLES:
        if name == "ai_evaluation_results":
            count = (
                db.query(AIEvaluationResult)
                .join(AIEvaluationRun, AIEvaluationRun.id == AIEvaluationResult.run_id)
                .filter(AIEvaluationRun.workspace_id == workspace_id)
                .count()
            )
        else:
            count = db.query(model).filter(model.workspace_id == workspace_id).count()
        counts[name] = int(count)
    counts["audit_events_preserved"] = (
        db.query(AuditEvent).filter(AuditEvent.workspace_id == workspace_id).count()
    )
    counts["email_outbox"] = (
        db.query(EmailOutbox).filter(EmailOutbox.workspace_id == workspace_id).count()
    )
    counts["data_exports"] = (
        db.query(DataExport).filter(DataExport.workspace_id == workspace_id).count()
    )
    return counts


def workspace_deletion_preview(db: Session, workspace: Workspace) -> dict[str, Any]:
    request = _pending_workspace_request(db, workspace.id)
    hold = _active_workspace_hold(db, workspace.id)
    return {
        "workspace_id": workspace.id,
        "workspace_name": workspace.name,
        "is_active": bool(workspace.is_active),
        "deleted_at": workspace.deleted_at.isoformat() if workspace.deleted_at else None,
        "deletion_requested_at": (
            workspace.deletion_requested_at.isoformat()
            if workspace.deletion_requested_at
            else None
        ),
        "deletion_scheduled_for": (
            workspace.deletion_scheduled_for.isoformat()
            if workspace.deletion_scheduled_for
            else None
        ),
        "deletion_enabled": bool(settings.WORKSPACE_DELETION_ENABLED),
        "grace_period_hours": int(settings.WORKSPACE_DELETION_GRACE_PERIOD_HOURS),
        "pending_request": _request_out(request) if request else None,
        "active_hold": _hold_out(hold) if hold else None,
        "processing_export": _processing_workspace_export(db, workspace.id) is not None,
        "counts": _workspace_counts(db, workspace.id),
        "notes": [
            "CRM business records are shared workspace data and are removed only",
            "by the final workspace deletion workflow, never by account erasure.",
            "Independent backups are not deleted by this workflow.",
        ],
    }


def _request_out(request: DeletionRequest) -> dict[str, Any]:
    return {
        "request_id": request.request_id,
        "scope": request.scope,
        "status": request.status,
        "reason": request.reason,
        "requested_at": request.requested_at.isoformat(),
        "grace_until": request.grace_until.isoformat() if request.grace_until else None,
        "executed_at": request.executed_at.isoformat() if request.executed_at else None,
        "cancelled_at": request.cancelled_at.isoformat() if request.cancelled_at else None,
    }


def _hold_out(hold: DataHold) -> dict[str, Any]:
    return {
        "hold_id": hold.hold_id,
        "scope": hold.scope,
        "reason": hold.reason,
        "created_at": hold.created_at.isoformat(),
        "status": hold.status,
    }


def request_workspace_deletion(
    db: Session,
    *,
    workspace: Workspace,
    user: User,
    current_password: str,
    confirm_workspace_name: str,
    reason: str,
    request=None,
) -> dict[str, Any]:
    if workspace.owner_user_id != user.id:
        raise ExportForbiddenError("Only the current workspace Owner can request deletion.")
    workspace = (
        db.query(Workspace)
        .filter(Workspace.id == workspace.id)
        .populate_existing()
        .with_for_update()
        .one()
    )
    if workspace.owner_user_id != user.id:
        raise ExportForbiddenError("Only the current workspace Owner can request deletion.")
    if confirm_workspace_name != workspace.name:
        raise DeletionBlockedError("Type the exact workspace name to confirm deletion.")
    if not user.password_hash or not verify_password(current_password, user.password_hash):
        raise DeletionBlockedError("Current password is incorrect.")
    if not workspace.is_active or workspace.deleted_at is not None:
        raise DeletionBlockedError("This workspace is not active.")
    if _active_workspace_hold(db, workspace.id):
        raise HoldBlockedError("An active preservation hold blocks this deletion request.")
    if _processing_workspace_export(db, workspace.id):
        raise DeletionBlockedError(
            "A workspace export is processing. Wait for it to finish or cancel it first."
        )
    if _pending_workspace_request(db, workspace.id):
        raise DeletionBlockedError("A deletion request is already pending for this workspace.")
    reason = str(reason or "").strip()[:500]
    if not reason:
        reason = "workspace Owner requested deletion"
    now = utcnow()
    grace_hours = int(settings.WORKSPACE_DELETION_GRACE_PERIOD_HOURS)
    scheduled = (
        now + datetime.timedelta(hours=grace_hours)
        if settings.WORKSPACE_DELETION_ENABLED and grace_hours > 0
        else None
    )
    request_id = f"del_{secrets.token_hex(12)}"
    impact = _workspace_counts(db, workspace.id)
    deletion = DeletionRequest(
        request_id=request_id,
        scope="workspace",
        workspace_id=workspace.id,
        target_user_id=None,
        requested_by_user_id=user.id,
        status="pending",
        reason=reason,
        impact_json=json.dumps(impact, sort_keys=True),
        requested_at=now,
        grace_until=scheduled,
    )
    db.add(deletion)

    workspace.deletion_requested_at = now
    workspace.deletion_scheduled_for = scheduled
    workspace.deletion_requested_by_user_id = user.id
    workspace.deletion_reason = reason
    workspace.deletion_cancelled_at = None
    workspace.is_active = False
    db.query(UserSession).filter(
        UserSession.active_workspace_id == workspace.id
    ).update({UserSession.active_workspace_id: None}, synchronize_session=False)
    db.query(WorkspaceInvitation).filter(
        WorkspaceInvitation.workspace_id == workspace.id,
        WorkspaceInvitation.accepted_at.is_(None),
        WorkspaceInvitation.revoked_at.is_(None),
    ).update({WorkspaceInvitation.revoked_at: now}, synchronize_session=False)
    cancel_outbox_messages(
        db,
        workspace_id=workspace.id,
        reason="workspace_deletion_pending",
    )
    delete_export_artifacts_for_workspace(db, workspace.id)
    db.query(DataExport).filter(DataExport.workspace_id == workspace.id).update(
        {
            DataExport.status: "cancelled",
            DataExport.failure_code: "workspace_deletion_pending",
            DataExport.failure_message: "Workspace deletion was requested.",
        },
        synchronize_session=False,
    )
    db.query(LinkedInOAuthTransaction).filter(
        LinkedInOAuthTransaction.workspace_id == workspace.id,
        LinkedInOAuthTransaction.status == "pending",
    ).update(
        {
            LinkedInOAuthTransaction.status: "cancelled",
            LinkedInOAuthTransaction.consumed_at: now,
        },
        synchronize_session=False,
    )
    db.query(LinkedInConnection).filter(
        LinkedInConnection.workspace_id == workspace.id
    ).delete(synchronize_session=False)
    record_audit_event(
        db,
        action="workspace.deletion_requested",
        workspace_id=workspace.id,
        actor_user_id=user.id,
        entity_type="workspace",
        entity_id=workspace.id,
        metadata={"request_id": request_id, "reason": reason},
        request=request,
    )
    record_platform_security_event(
        db,
        event_type="workspace.deletion_requested",
        actor_type="user",
        actor_user_id=user.id,
        workspace_id=workspace.id,
        reason=reason,
        metadata={"request_id": request_id},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DeletionBlockedError(
            "A deletion request is already pending for this workspace."
        ) from exc
    return {
        "status": "pending",
        "request": _request_out(deletion),
        "workspace_id": workspace.id,
        "workspace_name": workspace.name,
        "deletion_enabled": bool(settings.WORKSPACE_DELETION_ENABLED),
        "grace_period_hours": grace_hours,
    }


def cancel_workspace_deletion(
    db: Session,
    *,
    workspace_id: int,
    user: User,
    request=None,
) -> dict[str, Any]:
    workspace = (
        db.query(Workspace)
        .filter(Workspace.id == workspace_id)
        .with_for_update()
        .first()
    )
    if workspace is None:
        raise DeletionNotFoundError("Workspace not found.")
    membership = (
        db.query(WorkspaceMembership)
        .filter(
            WorkspaceMembership.workspace_id == workspace.id,
            WorkspaceMembership.user_id == user.id,
            WorkspaceMembership.role == "Owner",
            WorkspaceMembership.status == "active",
        )
        .first()
    )
    if workspace.owner_user_id != user.id and membership is None:
        raise ExportForbiddenError("Only the current workspace Owner can cancel deletion.")
    deletion = _pending_workspace_request(db, workspace.id)
    if deletion is None:
        raise DeletionNotFoundError("No pending workspace deletion request exists.")
    now = utcnow()
    deletion.status = "cancelled"
    deletion.cancelled_at = now
    workspace.deletion_requested_at = None
    workspace.deletion_scheduled_for = None
    workspace.deletion_requested_by_user_id = None
    workspace.deletion_reason = None
    workspace.deletion_cancelled_at = now
    workspace.is_active = True
    workspace.deleted_at = None
    record_audit_event(
        db,
        action="workspace.deletion_cancelled",
        workspace_id=workspace.id,
        actor_user_id=user.id,
        entity_type="workspace",
        entity_id=workspace.id,
        metadata={"request_id": deletion.request_id},
        request=request,
    )
    record_platform_security_event(
        db,
        event_type="workspace.deletion_cancelled",
        actor_type="user",
        actor_user_id=user.id,
        workspace_id=workspace.id,
        reason="workspace Owner cancelled pending deletion",
        metadata={"request_id": deletion.request_id},
    )
    db.commit()
    return {"status": "cancelled", "workspace_id": workspace.id}


def account_deletion_preview(db: Session, user: User) -> dict[str, Any]:
    owned = (
        db.query(Workspace)
        .filter(Workspace.owner_user_id == user.id)
        .order_by(Workspace.id.asc())
        .all()
    )
    owner_memberships = (
        db.query(WorkspaceMembership)
        .join(Workspace, Workspace.id == WorkspaceMembership.workspace_id)
        .filter(
            WorkspaceMembership.user_id == user.id,
            WorkspaceMembership.role == "Owner",
            WorkspaceMembership.status == "active",
            Workspace.deleted_at.is_(None),
        )
        .all()
    )
    hold = _active_account_hold(db, user.id)
    request = _pending_account_request(db, user.id)
    return {
        "user_id": user.id,
        "email": user.email,
        "deletion_enabled": bool(settings.ACCOUNT_DELETION_ENABLED),
        "grace_period_hours": int(settings.ACCOUNT_DELETION_GRACE_PERIOD_HOURS),
        "owned_workspaces": [
            {"id": workspace.id, "name": workspace.name} for workspace in owned
        ],
        "owner_memberships": [
            {"workspace_id": item.workspace_id, "workspace_name": item.workspace.name}
            for item in owner_memberships
        ],
        "active_hold": _hold_out(hold) if hold else None,
        "pending_request": _request_out(request) if request else None,
        "processing_export": _processing_account_export(db, user.id) is not None,
        "notes": [
            "Account erasure preserves shared CRM records and pseudonymous",
            "workspace attribution. It does not delete workspace data.",
        ],
    }


def request_account_deletion(
    db: Session,
    *,
    user: User,
    current_password: str,
    confirm_email: str,
    reason: str,
    request=None,
) -> dict[str, Any]:
    if not user.is_active:
        raise DeletionBlockedError("The account is not active.")
    user = (
        db.query(User)
        .filter(User.id == user.id)
        .populate_existing()
        .with_for_update()
        .one()
    )
    if not user.is_active:
        raise DeletionBlockedError("The account is not active.")
    if confirm_email.strip().lower() != user.email.lower():
        raise DeletionBlockedError("Type the exact account email to confirm deletion.")
    if not user.password_hash or not verify_password(current_password, user.password_hash):
        raise DeletionBlockedError("Current password is incorrect.")
    if _active_account_hold(db, user.id):
        raise HoldBlockedError("An active preservation hold blocks this deletion request.")
    if _processing_account_export(db, user.id):
        raise DeletionBlockedError(
            "An account export is processing. Wait for it to finish or cancel it first."
        )
    if _pending_account_request(db, user.id):
        raise DeletionBlockedError("An account deletion request is already pending.")
    owner_workspaces = (
        db.query(Workspace)
        .filter(Workspace.owner_user_id == user.id, Workspace.deleted_at.is_(None))
        .all()
    )
    owner_memberships = (
        db.query(WorkspaceMembership)
        .join(Workspace, Workspace.id == WorkspaceMembership.workspace_id)
        .filter(
            WorkspaceMembership.user_id == user.id,
            WorkspaceMembership.role == "Owner",
            WorkspaceMembership.status == "active",
            Workspace.deleted_at.is_(None),
        )
        .all()
    )
    if owner_workspaces or owner_memberships:
        raise DeletionBlockedError(
            "Transfer ownership of all workspaces before deleting this account."
        )
    reason = str(reason or "").strip()[:500] or "user requested account deletion"
    now = utcnow()
    grace_hours = int(settings.ACCOUNT_DELETION_GRACE_PERIOD_HOURS)
    scheduled = (
        now + datetime.timedelta(hours=grace_hours)
        if settings.ACCOUNT_DELETION_ENABLED and grace_hours > 0
        else None
    )
    request_id = f"acct_{secrets.token_hex(12)}"
    old_email = user.email
    deletion = DeletionRequest(
        request_id=request_id,
        scope="account",
        target_user_id=user.id,
        requested_by_user_id=user.id,
        status="pending",
        reason=reason,
        impact_json=json.dumps(
            {
                "memberships": db.query(WorkspaceMembership)
                .filter(WorkspaceMembership.user_id == user.id)
                .count(),
                "owned_workspaces": len(owner_workspaces),
                "owned_memberships": len(owner_memberships),
            },
            sort_keys=True,
        ),
        requested_at=now,
        grace_until=scheduled,
    )
    db.add(deletion)
    user.deletion_requested_at = now
    user.is_active = False
    db.query(UserSession).filter(
        UserSession.user_id == user.id,
        UserSession.revoked_at.is_(None),
    ).update({UserSession.revoked_at: now}, synchronize_session=False)
    db.query(UserToken).filter(UserToken.user_id == user.id).delete(
        synchronize_session=False
    )
    cancel_outbox_messages(db, target_user_id=user.id, reason="account_deletion_pending")
    db.query(EmailOutbox).filter(
        func.lower(EmailOutbox.recipient_email) == old_email.lower()
    ).delete(synchronize_session=False)
    db.query(LinkedInOAuthTransaction).filter(
        LinkedInOAuthTransaction.user_id == user.id,
        LinkedInOAuthTransaction.status == "pending",
    ).update(
        {
            LinkedInOAuthTransaction.status: "cancelled",
            LinkedInOAuthTransaction.consumed_at: now,
        },
        synchronize_session=False,
    )
    db.query(LinkedInConnection).filter(
        LinkedInConnection.user_id == user.id
    ).delete(synchronize_session=False)
    db.query(WorkspaceInvitation).filter(
        WorkspaceInvitation.email_normalized == old_email,
        WorkspaceInvitation.accepted_at.is_(None),
        WorkspaceInvitation.revoked_at.is_(None),
    ).update({WorkspaceInvitation.revoked_at: now}, synchronize_session=False)
    delete_export_artifacts_for_account(db, user.id)
    db.query(DataExport).filter(DataExport.account_user_id == user.id).update(
        {
            DataExport.status: "cancelled",
            DataExport.failure_code: "account_deletion_pending",
            DataExport.failure_message: "Account deletion was requested.",
        },
        synchronize_session=False,
    )
    record_user_event(
        db,
        event_type="account.deletion_requested",
        user_id=user.id,
        reason=reason,
        metadata={"request_id": request_id},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DeletionBlockedError(
            "An account deletion request is already pending."
        ) from exc
    return {
        "status": "pending",
        "request_id": request_id,
        "grace_until": scheduled.isoformat() if scheduled else None,
        "deletion_enabled": bool(settings.ACCOUNT_DELETION_ENABLED),
    }


def cancel_account_deletion(
    db: Session,
    *,
    user_id: int,
    operator_label: str,
    reason: str,
) -> dict[str, Any]:
    user = db.query(User).filter(User.id == user_id).with_for_update().first()
    if user is None:
        raise DeletionNotFoundError("Account not found.")
    request = _pending_account_request(db, user.id)
    if request is None:
        raise DeletionNotFoundError("No pending account deletion request exists.")
    now = utcnow()
    request.status = "cancelled"
    request.cancelled_at = now
    user.is_active = True
    user.deletion_requested_at = None
    record_platform_security_event(
        db,
        event_type="account.deletion_cancelled",
        actor_type="operator",
        operator_label=operator_label,
        target_user_id=user.id,
        reason=reason,
        metadata={"request_id": request.request_id},
    )
    db.commit()
    return {
        "status": "cancelled",
        "user_id": user.id,
        "request_id": request.request_id,
    }


def deletion_status(db: Session, *, scope: str, workspace_id: int | None = None, user_id: int | None = None) -> dict[str, Any]:
    if scope == "workspace" and workspace_id is not None:
        workspace = db.get(Workspace, workspace_id)
        if workspace is None:
            raise DeletionNotFoundError("Workspace not found.")
        request = _pending_workspace_request(db, workspace_id)
        return {
            "scope": "workspace",
            "workspace_id": workspace_id,
            "workspace_name": workspace.name,
            "is_active": bool(workspace.is_active),
            "pending_request": _request_out(request) if request else None,
            "deletion_requested_at": workspace.deletion_requested_at.isoformat() if workspace.deletion_requested_at else None,
            "deletion_scheduled_for": workspace.deletion_scheduled_for.isoformat() if workspace.deletion_scheduled_for else None,
            "active_hold": _hold_out(_active_workspace_hold(db, workspace_id)) if _active_workspace_hold(db, workspace_id) else None,
        }
    if scope == "account" and user_id is not None:
        user = db.get(User, user_id)
        if user is None:
            raise DeletionNotFoundError("Account not found.")
        request = _pending_account_request(db, user_id)
        return {
            "scope": "account",
            "user_id": user.id,
            "email": user.email,
            "is_active": bool(user.is_active),
            "anonymized_at": user.anonymized_at.isoformat() if user.anonymized_at else None,
            "pending_request": _request_out(request) if request else None,
            "active_hold": _hold_out(_active_account_hold(db, user_id)) if _active_account_hold(db, user_id) else None,
        }
    raise DeletionNotFoundError("Deletion subject not found.")


def _delete_workspace_rows(db: Session, workspace_id: int) -> dict[str, int]:
    counts = _workspace_counts(db, workspace_id)
    delete_export_artifacts_for_workspace(db, workspace_id)
    db.query(DataExport).filter(DataExport.workspace_id == workspace_id).delete(
        synchronize_session=False
    )
    db.query(EmailOutbox).filter(EmailOutbox.workspace_id == workspace_id).delete(
        synchronize_session=False
    )
    db.query(LinkedInOAuthTransaction).filter(
        LinkedInOAuthTransaction.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(LinkedInConnection).filter(
        LinkedInConnection.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(LinkedInPostPublication).filter(
        LinkedInPostPublication.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(AIEvaluationResult).filter(
        AIEvaluationResult.run_id.in_(
            db.query(AIEvaluationRun.id).filter(
                AIEvaluationRun.workspace_id == workspace_id
            )
        )
    ).delete(synchronize_session=False)
    db.query(AIEvaluationRun).filter(
        AIEvaluationRun.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(AIUsageReservation).filter(
        AIUsageReservation.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(AIUsageAlert).filter(
        AIUsageAlert.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(AIUsageRecord).filter(
        AIUsageRecord.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(AICrmContextPolicy).filter(
        AICrmContextPolicy.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(AIUsagePolicy).filter(
        AIUsagePolicy.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(AIProviderCredential).filter(
        AIProviderCredential.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(DataProvenance).filter(
        DataProvenance.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(OpportunityHistory).filter(
        OpportunityHistory.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(Task).filter(Task.workspace_id == workspace_id).delete(
        synchronize_session=False
    )
    db.query(Activity).filter(Activity.workspace_id == workspace_id).delete(
        synchronize_session=False
    )
    db.query(Opportunity).filter(Opportunity.workspace_id == workspace_id).delete(
        synchronize_session=False
    )
    db.query(Signal).filter(Signal.workspace_id == workspace_id).delete(
        synchronize_session=False
    )
    db.query(Lead).filter(Lead.workspace_id == workspace_id).delete(
        synchronize_session=False
    )
    db.query(Company).filter(Company.workspace_id == workspace_id).delete(
        synchronize_session=False
    )
    db.query(Goal).filter(Goal.workspace_id == workspace_id).delete(
        synchronize_session=False
    )
    db.query(Setting).filter(Setting.workspace_id == workspace_id).delete(
        synchronize_session=False
    )
    db.query(WorkspaceInvitation).filter(
        WorkspaceInvitation.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(WorkspaceMembership).filter(
        WorkspaceMembership.workspace_id == workspace_id
    ).delete(synchronize_session=False)
    db.query(UserSession).filter(
        UserSession.active_workspace_id == workspace_id
    ).update({UserSession.active_workspace_id: None}, synchronize_session=False)
    # Audit and platform security history are intentionally retained; their
    # workspace foreign keys become NULL when the workspace row is removed.
    return counts


def execute_workspace_deletion(
    db: Session,
    *,
    workspace_id: int,
    confirm_workspace_name: str,
    operator_label: str,
    reason: str,
) -> dict[str, Any]:
    if not settings.WORKSPACE_DELETION_ENABLED:
        raise DeletionBlockedError(
            "Permanent workspace deletion is disabled by policy."
        )
    if int(settings.WORKSPACE_DELETION_GRACE_PERIOD_HOURS) <= 0:
        raise DeletionBlockedError(
            "Permanent workspace deletion requires an explicit non-zero grace period."
        )
    workspace = (
        db.query(Workspace)
        .filter(Workspace.id == workspace_id)
        .with_for_update()
        .first()
    )
    if workspace is None:
        raise DeletionNotFoundError("Workspace not found.")
    if workspace.name != confirm_workspace_name:
        raise DeletionBlockedError("Workspace name confirmation does not match.")
    if workspace.deletion_requested_at is None:
        raise DeletionBlockedError("No pending workspace deletion request exists.")
    if workspace.deletion_scheduled_for is None or workspace.deletion_scheduled_for > utcnow():
        raise DeletionBlockedError("The configured deletion grace period has not elapsed.")
    if _active_workspace_hold(db, workspace.id):
        raise HoldBlockedError("An active preservation hold blocks deletion.")
    if _processing_workspace_export(db, workspace.id):
        raise DeletionBlockedError("A workspace export is processing.")
    request = _pending_workspace_request(db, workspace.id)
    if request is None:
        raise DeletionBlockedError("No pending workspace deletion request exists.")
    counts = _delete_workspace_rows(db, workspace.id)
    request.status = "completed"
    request.executed_at = utcnow()
    workspace_name = workspace.name
    record_platform_security_event(
        db,
        event_type="workspace.deletion_completed",
        actor_type="operator",
        operator_label=operator_label,
        workspace_id=workspace.id,
        reason=reason,
        metadata={
            "workspace_id": workspace.id,
            "workspace_name": workspace_name,
            "request_id": request.request_id,
            "counts": counts,
        },
    )
    db.delete(workspace)
    db.commit()
    return {
        "status": "completed",
        "workspace_id": workspace_id,
        "workspace_name": workspace_name,
        "request_id": request.request_id,
        "counts": counts,
    }


def execute_account_erasure(
    db: Session,
    *,
    user_id: int,
    confirm_email: str,
    operator_label: str,
    reason: str,
) -> dict[str, Any]:
    if not settings.ACCOUNT_DELETION_ENABLED:
        raise DeletionBlockedError("Permanent account erasure is disabled by policy.")
    if int(settings.ACCOUNT_DELETION_GRACE_PERIOD_HOURS) <= 0:
        raise DeletionBlockedError(
            "Permanent account erasure requires an explicit non-zero grace period."
        )
    user = db.query(User).filter(User.id == user_id).with_for_update().first()
    if user is None:
        raise DeletionNotFoundError("Account not found.")
    if user.email.lower() != confirm_email.strip().lower():
        raise DeletionBlockedError("Account email confirmation does not match.")
    if _active_account_hold(db, user.id):
        raise HoldBlockedError("An active preservation hold blocks account erasure.")
    request = _pending_account_request(db, user.id)
    if request is None:
        raise DeletionBlockedError("No pending account deletion request exists.")
    if request.grace_until is None or request.grace_until > utcnow():
        raise DeletionBlockedError("The configured account deletion grace period has not elapsed.")
    if _processing_account_export(db, user.id):
        raise DeletionBlockedError("An account export is processing.")
    if (
        db.query(Workspace)
        .filter(Workspace.owner_user_id == user.id, Workspace.deleted_at.is_(None))
        .first()
        is not None
    ):
        raise DeletionBlockedError("Transfer workspace ownership before erasing this account.")
    if (
        db.query(WorkspaceMembership)
        .join(Workspace, Workspace.id == WorkspaceMembership.workspace_id)
        .filter(
            WorkspaceMembership.user_id == user.id,
            WorkspaceMembership.role == "Owner",
            WorkspaceMembership.status == "active",
            Workspace.deleted_at.is_(None),
        )
        .first()
        is not None
    ):
        raise DeletionBlockedError("Transfer workspace ownership before erasing this account.")
    counts = {
        "sessions": db.query(UserSession).filter(UserSession.user_id == user.id).delete(
            synchronize_session=False
        ),
        "tokens": db.query(UserToken).filter(UserToken.user_id == user.id).delete(
            synchronize_session=False
        ),
        "email_messages": db.query(EmailOutbox)
        .filter(
            (EmailOutbox.target_user_id == user.id)
            | (func.lower(EmailOutbox.recipient_email) == user.email.lower())
        )
        .delete(synchronize_session=False),
        "linkedin_connections": db.query(LinkedInConnection)
        .filter(LinkedInConnection.user_id == user.id)
        .delete(synchronize_session=False),
        "linkedin_transactions": db.query(LinkedInOAuthTransaction)
        .filter(LinkedInOAuthTransaction.user_id == user.id)
        .delete(synchronize_session=False),
    }
    counts["account_exports"] = delete_export_artifacts_for_account(db, user.id)
    old_email = user.email
    pseudonymous_email = f"deleted-user-{user.id}@invalid.local"
    db.query(WorkspaceInvitation).filter(
        (WorkspaceInvitation.email_normalized == old_email)
        | (WorkspaceInvitation.accepted_by_user_id == user.id)
    ).update(
        {WorkspaceInvitation.email_normalized: pseudonymous_email},
        synchronize_session=False,
    )
    db.query(DataExport).filter(DataExport.account_user_id == user.id).update(
        {
            DataExport.status: "cancelled",
            DataExport.failure_code: "account_erased",
            DataExport.failure_message: "The account was erased.",
        },
        synchronize_session=False,
    )
    # AI usage and reservation rows are workspace financial history. Remove the
    # personal linkage rather than deleting the workspace's usage records.
    db.query(AIUsageRecord).filter(AIUsageRecord.user_id == user.id).update(
        {AIUsageRecord.user_id: None}, synchronize_session=False
    )
    db.query(AIUsageReservation).filter(
        AIUsageReservation.user_id == user.id
    ).update({AIUsageReservation.user_id: None}, synchronize_session=False)
    user.name = f"Deleted account {user.id}"
    user.email = pseudonymous_email
    user.password_hash = None
    user.email_verified_at = None
    user.pending_email = None
    user.avatar = None
    user.designation = None
    user.is_active = False
    user.failed_login_count = 0
    user.locked_until = None
    user.anonymized_at = utcnow()
    request.status = "completed"
    request.executed_at = utcnow()
    record_platform_security_event(
        db,
        event_type="account.erased",
        actor_type="operator",
        operator_label=operator_label,
        target_user_id=user.id,
        reason=reason,
        metadata={"counts": counts, "request_id": request.request_id},
    )
    db.commit()
    return {
        "status": "erased",
        "user_id": user.id,
        "request_id": request.request_id,
        "counts": counts,
    }


def create_hold(
    db: Session,
    *,
    scope: str,
    reason: str,
    operator_label: str,
    workspace_id: int | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    if scope not in {"workspace", "account"}:
        raise DataLifecycleError("Invalid hold scope.")
    if scope == "workspace" and workspace_id is None:
        raise DataLifecycleError("A workspace hold requires a workspace ID.")
    if scope == "account" and user_id is None:
        raise DataLifecycleError("An account hold requires a user ID.")
    if scope == "workspace" and db.get(Workspace, workspace_id) is None:
        raise DeletionNotFoundError("Workspace not found.")
    if scope == "account" and db.get(User, user_id) is None:
        raise DeletionNotFoundError("Account not found.")
    reason = str(reason or "").strip()
    if not reason:
        raise DataLifecycleError("A hold reason is required.")
    hold = DataHold(
        hold_id=f"hold_{secrets.token_hex(12)}",
        scope=scope,
        workspace_id=workspace_id if scope == "workspace" else None,
        target_user_id=user_id if scope == "account" else None,
        reason=reason[:500],
        status="active",
        created_by_operator=operator_label[:120],
        created_at=utcnow(),
    )
    db.add(hold)
    record_platform_security_event(
        db,
        event_type="data_hold.created",
        actor_type="operator",
        operator_label=operator_label,
        workspace_id=hold.workspace_id,
        target_user_id=hold.target_user_id,
        reason=reason,
        metadata={"hold_id": hold.hold_id, "scope": scope},
    )
    db.commit()
    return _hold_out(hold)


def release_hold(
    db: Session,
    *,
    hold_id: str,
    operator_label: str,
    reason: str,
) -> dict[str, Any]:
    hold = db.query(DataHold).filter(DataHold.hold_id == hold_id).with_for_update().first()
    if hold is None:
        raise DeletionNotFoundError("Hold not found.")
    if hold.status == "released":
        return _hold_out(hold)
    hold.status = "released"
    hold.released_at = utcnow()
    hold.released_by_operator = operator_label[:120]
    hold.release_reason = str(reason or "").strip()[:500] or None
    record_platform_security_event(
        db,
        event_type="data_hold.released",
        actor_type="operator",
        operator_label=operator_label,
        workspace_id=hold.workspace_id,
        target_user_id=hold.target_user_id,
        reason=hold.release_reason or "preservation hold released",
        metadata={"hold_id": hold.hold_id, "scope": hold.scope},
    )
    db.commit()
    return _hold_out(hold)


def list_holds(db: Session, *, scope: str | None = None) -> list[dict[str, Any]]:
    query = db.query(DataHold)
    if scope:
        query = query.filter(DataHold.scope == scope)
    holds = query.order_by(DataHold.created_at.desc(), DataHold.id.desc()).limit(500).all()
    return [_hold_out(hold) for hold in holds]
