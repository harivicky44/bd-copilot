"""Default-disabled retention cleanup for transient application records."""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Any, Callable

from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.exports.service import _artifact_path
from backend.app.models.models import (
    DataExport,
    DataHold,
    EmailOutbox,
    EmailRequestCooldown,
    UserSession,
    UserToken,
    WorkspaceInvitation,
    utcnow,
)
from backend.app.services.security_events import record_platform_security_event


@dataclass(frozen=True)
class RetentionCategory:
    key: str
    label: str
    description: str
    default_enabled: bool = False


CATEGORIES: tuple[RetentionCategory, ...] = (
    RetentionCategory(
        "expired_sessions",
        "Expired or revoked sessions",
        "Session metadata older than the approved cleanup period.",
    ),
    RetentionCategory(
        "used_account_tokens",
        "Used or expired account tokens",
        "One-time verification/recovery token hashes after use or expiry.",
    ),
    RetentionCategory(
        "expired_invitations",
        "Expired or revoked invitations",
        "Unaccepted invitation history older than the approved period.",
    ),
    RetentionCategory(
        "cancelled_email_outbox",
        "Cancelled or failed email messages",
        "Outbox metadata with no remaining delivery value.",
    ),
    RetentionCategory(
        "expired_email_cooldowns",
        "Expired email cooldowns",
        "Shared request-cooldown rows after their window.",
    ),
    RetentionCategory(
        "expired_exports",
        "Expired export artifacts",
        "Completed/cancelled export metadata and encrypted artifacts.",
    ),
    RetentionCategory(
        "stale_export_processing",
        "Stale export jobs",
        "Interrupted export jobs that never completed.",
    ),
)
CATEGORY_BY_KEY = {item.key: item for item in CATEGORIES}


def _policy(db: Session, category: str) -> Any:
    from backend.app.models.models import RetentionPolicy

    return (
        db.query(RetentionPolicy)
        .filter(RetentionPolicy.category == category)
        .first()
    )


def retention_status(db: Session) -> list[dict[str, Any]]:
    from backend.app.models.models import RetentionPolicy

    policies = {
        item.category: item
        for item in db.query(RetentionPolicy).all()
    }
    return [
        {
            "category": category.key,
            "label": category.label,
            "description": category.description,
            "enabled": bool(policies[category.key].enabled)
            if category.key in policies
            else False,
            "retention_days": (
                policies[category.key].retention_days
                if category.key in policies
                else None
            ),
            "minimum_retained": (
                policies[category.key].minimum_retained
                if category.key in policies
                else 0
            ),
        }
        for category in CATEGORIES
    ]


def set_retention_policy(
    db: Session,
    *,
    category: str,
    enabled: bool,
    retention_days: int | None,
    minimum_retained: int = 0,
    updated_by_user_id: int | None = None,
) -> dict[str, Any]:
    from backend.app.models.models import RetentionPolicy

    if category not in CATEGORY_BY_KEY:
        raise ValueError("Unknown retention category.")
    if enabled and (retention_days is None or int(retention_days) < 1):
        raise ValueError("Enabled retention requires an explicit positive day period.")
    if retention_days is not None and int(retention_days) < 1:
        raise ValueError("Retention days must be at least 1.")
    if int(minimum_retained) < 0:
        raise ValueError("Minimum retained cannot be negative.")
    policy = (
        db.query(RetentionPolicy)
        .filter(RetentionPolicy.category == category)
        .with_for_update()
        .first()
    )
    if policy is None:
        policy = RetentionPolicy(category=category, created_at=utcnow())
        db.add(policy)
    policy.enabled = bool(enabled)
    policy.retention_days = int(retention_days) if retention_days is not None else None
    policy.minimum_retained = int(minimum_retained)
    policy.updated_by_user_id = updated_by_user_id
    policy.updated_at = utcnow()
    db.commit()
    return retention_status(db)[
        next(index for index, item in enumerate(CATEGORIES) if item.key == category)
    ]


def _active_workspace_hold_ids(db: Session) -> set[int]:
    return {
        row[0]
        for row in db.query(DataHold.workspace_id)
        .filter(DataHold.status == "active", DataHold.workspace_id.is_not(None))
        .all()
    }


def _active_account_hold_ids(db: Session) -> set[int]:
    return {
        row[0]
        for row in db.query(DataHold.target_user_id)
        .filter(
            DataHold.status == "active",
            DataHold.scope == "account",
            DataHold.target_user_id.is_not(None),
        )
        .all()
    }


def _base_query(db: Session, category: str, cutoff: datetime.datetime):
    workspace_holds = _active_workspace_hold_ids(db)
    account_holds = _active_account_hold_ids(db)
    if category == "expired_sessions":
        query = db.query(UserSession).filter(
            or_(
                UserSession.expires_at < cutoff,
                UserSession.revoked_at.is_not(None) & (UserSession.revoked_at < cutoff),
            )
        )
        if account_holds:
            query = query.filter(UserSession.user_id.notin_(account_holds))
        return query
    if category == "used_account_tokens":
        query = db.query(UserToken).filter(
            or_(
                UserToken.used_at.is_not(None) & (UserToken.used_at < cutoff),
                UserToken.expires_at < cutoff,
            )
        )
        if account_holds:
            query = query.filter(UserToken.user_id.notin_(account_holds))
        return query
    if category == "expired_invitations":
        query = db.query(WorkspaceInvitation).filter(
            WorkspaceInvitation.accepted_at.is_(None),
            or_(
                WorkspaceInvitation.expires_at < cutoff,
                WorkspaceInvitation.revoked_at.is_not(None)
                & (WorkspaceInvitation.revoked_at < cutoff),
            ),
        )
        if workspace_holds:
            query = query.filter(
                WorkspaceInvitation.workspace_id.notin_(workspace_holds)
            )
        return query
    if category == "cancelled_email_outbox":
        query = db.query(EmailOutbox).filter(
            EmailOutbox.status.in_(["cancelled", "failed"]),
            EmailOutbox.updated_at < cutoff,
        )
        if workspace_holds:
            query = query.filter(
                or_(
                    EmailOutbox.workspace_id.is_(None),
                    EmailOutbox.workspace_id.notin_(workspace_holds),
                )
            )
        if account_holds:
            query = query.filter(
                or_(
                    EmailOutbox.target_user_id.is_(None),
                    EmailOutbox.target_user_id.notin_(account_holds),
                )
            )
        return query
    if category == "expired_email_cooldowns":
        return db.query(EmailRequestCooldown).filter(
            EmailRequestCooldown.last_requested_at < cutoff
        )
    if category == "expired_exports":
        query = db.query(DataExport).filter(
            or_(
                DataExport.status.in_(["expired", "cancelled", "failed"])
                & (
                    or_(
                        DataExport.completed_at.is_(None),
                        DataExport.completed_at < cutoff,
                    )
                    & (DataExport.created_at < cutoff)
                ),
                DataExport.expires_at.is_not(None) & (DataExport.expires_at < cutoff),
            )
        )
        if workspace_holds:
            query = query.filter(
                or_(
                    DataExport.workspace_id.is_(None),
                    DataExport.workspace_id.notin_(workspace_holds),
                )
            )
        if account_holds:
            query = query.filter(
                or_(
                    DataExport.account_user_id.is_(None),
                    DataExport.account_user_id.notin_(account_holds),
                )
            )
        return query
    if category == "stale_export_processing":
        return db.query(DataExport).filter(
            DataExport.status == "processing",
            DataExport.created_at < cutoff,
        )
    raise ValueError("Unknown retention category.")


def _delete_rows(db: Session, category: str, rows: list[Any]) -> int:
    if not rows:
        return 0
    ids = [row.id for row in rows]
    if category == "expired_sessions":
        return db.query(UserSession).filter(UserSession.id.in_(ids)).delete(
            synchronize_session=False
        )
    if category == "used_account_tokens":
        return db.query(UserToken).filter(UserToken.id.in_(ids)).delete(
            synchronize_session=False
        )
    if category == "expired_invitations":
        return db.query(WorkspaceInvitation).filter(
            WorkspaceInvitation.id.in_(ids)
        ).delete(synchronize_session=False)
    if category == "cancelled_email_outbox":
        return db.query(EmailOutbox).filter(EmailOutbox.id.in_(ids)).delete(
            synchronize_session=False
        )
    if category == "expired_email_cooldowns":
        return db.query(EmailRequestCooldown).filter(
            EmailRequestCooldown.id.in_(ids)
        ).delete(synchronize_session=False)
    if category in {"expired_exports", "stale_export_processing"}:
        for row in rows:
            try:
                _artifact_path(row.export_id).unlink()
            except OSError:
                pass
        return db.query(DataExport).filter(DataExport.id.in_(ids)).delete(
            synchronize_session=False
        )
    raise ValueError("Unknown retention category.")


def _run_retention_locked(
    db: Session,
    *,
    category: str,
    execute: bool = False,
    operator_label: str | None = None,
    reason: str = "operator-approved retention cleanup",
) -> dict[str, Any]:
    from backend.app.models.models import RetentionPolicy

    category_info = CATEGORY_BY_KEY.get(category)
    if category_info is None:
        raise ValueError("Unknown retention category.")
    policy = _policy(db, category)
    if policy is None or not policy.enabled or not policy.retention_days:
        raise ValueError(
            f"Retention category {category!r} is disabled or has no approved period."
        )
    if not execute and not operator_label:
        # A dry run is safe for an authenticated operator; this branch only
        # documents the intended caller contract.
        operator_label = "retention-dry-run"
    cutoff = utcnow() - datetime.timedelta(days=int(policy.retention_days))
    query = _base_query(db, category, cutoff)
    total = int(query.count())
    if total == 0:
        return {
            "category": category,
            "mode": "execute" if execute else "dry_run",
            "eligible": 0,
            "deleted": 0,
            "remaining": 0,
            "cutoff": cutoff.isoformat(),
        }
    protected_ids: set[int] = set()
    minimum = max(0, int(policy.minimum_retained or 0))
    if minimum:
        newest = query.order_by(
            *(
                [UserSession.last_seen_at.desc()]
                if category == "expired_sessions"
                else [EmailOutbox.updated_at.desc()]
                if category == "cancelled_email_outbox"
                else [DataExport.created_at.desc()]
                if category in {"expired_exports", "stale_export_processing"}
                else [WorkspaceInvitation.created_at.desc()]
                if category == "expired_invitations"
                else [UserToken.created_at.desc()]
                if category == "used_account_tokens"
                else [EmailRequestCooldown.last_requested_at.desc()]
            )
        ).limit(minimum).all()
        protected_ids = {row.id for row in newest}
    deleted = 0
    batches = 0
    remaining = total
    if execute:
        max_batches = max(1, int(settings.RETENTION_MAX_BATCHES))
        batch_size = max(1, int(settings.RETENTION_BATCH_SIZE))
        while batches < max_batches:
            rows = [
                row
                for row in query.order_by(
                    *(
                        [UserSession.id.asc()]
                        if category == "expired_sessions"
                        else [EmailOutbox.id.asc()]
                        if category == "cancelled_email_outbox"
                        else [DataExport.id.asc()]
                        if category in {"expired_exports", "stale_export_processing"}
                        else [WorkspaceInvitation.id.asc()]
                        if category == "expired_invitations"
                        else [UserToken.id.asc()]
                        if category == "used_account_tokens"
                        else [EmailRequestCooldown.id.asc()]
                    )
                ).limit(batch_size).all()
                if row.id not in protected_ids
            ]
            if not rows:
                break
            deleted += _delete_rows(db, category, rows)
            batches += 1
            db.commit()
            remaining = max(0, remaining - len(rows))
        record_platform_security_event(
            db,
            event_type="retention.cleanup_completed",
            actor_type="operator",
            operator_label=operator_label or "retention-operator",
            reason=reason,
            metadata={
                "category": category,
                "deleted": deleted,
                "eligible": total,
                "protected": len(protected_ids),
                "batches": batches,
            },
        )
        db.commit()
    return {
        "category": category,
        "mode": "execute" if execute else "dry_run",
        "eligible": total,
        "deleted": deleted,
        "remaining": remaining,
        "protected": len(protected_ids),
        "cutoff": cutoff.isoformat(),
    }


def run_retention(
    db: Session,
    *,
    category: str,
    execute: bool = False,
    operator_label: str | None = None,
    reason: str = "operator-approved retention cleanup",
) -> dict[str, Any]:
    """Run one category under the shared backup/retention cross-process lock."""
    from backend.app.backup.lock import backup_lock
    from backend.app.config import settings

    with backup_lock(settings.DATABASE_URL):
        return _run_retention_locked(
            db,
            category=category,
            execute=execute,
            operator_label=operator_label,
            reason=reason,
        )
