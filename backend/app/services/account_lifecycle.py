"""First-owner bootstrap and operator account lifecycle services."""

from __future__ import annotations

import re
import uuid
from typing import Any, Optional

from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.auth.passwords import hash_password, validate_password, verify_password
from backend.app.database import ALEMBIC_HEAD
from backend.app.models.models import (
    User,
    UserSession,
    Workspace,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.security_events import (
    EVENT_BOOTSTRAP,
    EVENT_DEACTIVATED,
    EVENT_OPERATOR_PASSWORD_RESET,
    EVENT_PASSWORD_CHANGED,
    EVENT_REACTIVATED,
    record_operator_event,
    record_user_event,
)


# Every application-state table must be empty before first-owner bootstrap.
# ``alembic_version`` is migration metadata and is intentionally excluded.
APPLICATION_STATE_TABLES: tuple[str, ...] = (
    "users",
    "workspaces",
    "workspace_memberships",
    "workspace_invitations",
    "user_sessions",
    "user_tokens",
    "audit_events",
    "platform_security_events",
    "companies",
    "leads",
    "activities",
    "opportunities",
    "tasks",
    "goals",
    "signals",
    "settings",
    "data_provenance",
    "opportunity_history",
    "ai_provider_credentials",
    "ai_usage_records",
    "ai_usage_policies",
    "ai_crm_context_policies",
    "ai_usage_reservations",
    "ai_usage_alerts",
    "ai_evaluation_runs",
    "ai_evaluation_results",
    "linkedin_oauth_transactions",
    "linkedin_connections",
    "linkedin_post_publications",
    "data_exports",
    "deletion_requests",
    "data_holds",
    "retention_policies",
)

# A stable signed 64-bit key for PostgreSQL transaction-scoped advisory locks.
BOOTSTRAP_LOCK_KEY = 0x42444350  # "BDCP"


class BootstrapError(RuntimeError):
    """Raised when a first-owner bootstrap cannot safely proceed."""


class AccountLifecycleError(RuntimeError):
    """Raised when an operator account lifecycle action is refused."""


def _dialect(db: Session) -> str:
    return db.get_bind().dialect.name if db.get_bind() is not None else ""


def _acquire_bootstrap_lock(db: Session) -> None:
    dialect = _dialect(db)
    if dialect == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
    elif dialect == "postgresql":
        db.execute(
            text("SELECT pg_advisory_xact_lock(:key)"),
            {"key": BOOTSTRAP_LOCK_KEY},
        )
    else:
        raise BootstrapError(
            "First-owner bootstrap supports only SQLite and PostgreSQL."
        )


def _assert_migration_head(db: Session) -> None:
    try:
        revision = db.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one_or_none()
    except Exception as exc:
        raise BootstrapError(
            "Database migration state could not be read. Apply Alembic migrations first."
        ) from exc
    if revision != ALEMBIC_HEAD:
        raise BootstrapError(
            "Database migration head mismatch. "
            f"Expected {ALEMBIC_HEAD!r}, found {revision!r}. "
            "Apply Alembic migrations before bootstrap."
        )


def _freshness_conflicts(db: Session) -> list[str]:
    conflicts: list[str] = []
    for table_name in APPLICATION_STATE_TABLES:
        try:
            count = db.execute(
                text(f'SELECT COUNT(*) FROM "{table_name}"')
            ).scalar_one()
        except Exception as exc:
            raise BootstrapError(
                f"Required application table {table_name!r} is unavailable. "
                "Apply Alembic migrations and verify the schema."
            ) from exc
        if count:
            conflicts.append(f"{table_name}={count}")
    return conflicts


def _normalize_email(email: str) -> str:
    normalized = str(email or "").strip().lower()
    if (
        not normalized
        or "@" not in normalized
        or normalized.startswith("@")
        or normalized.endswith("@")
        or len(normalized) > 255
    ):
        raise BootstrapError("A valid owner email address is required.")
    return normalized


def _clean_required(value: str, label: str, max_length: int) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        raise BootstrapError(f"{label} is required.")
    if len(cleaned) > max_length:
        raise BootstrapError(f"{label} is too long.")
    return cleaned


def _workspace_slug(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:80] or "workspace"
    return f"{base}-{uuid.uuid4().hex[:8]}"


def bootstrap_fresh_installation(
    db: Session,
    *,
    owner_name: str,
    email: str,
    workspace_name: str,
    password: str,
    operator_label: str,
    reason: str = "initial production bootstrap",
    source: str = "cli",
) -> dict[str, Any]:
    """Create the first user, workspace and Owner membership atomically.

    Password hashing and validation happen before locking so the database lock
    is held only for the short state check and insert transaction.
    """
    owner_name = _clean_required(owner_name, "Owner name", 255)
    workspace_name = _clean_required(workspace_name, "Workspace name", 255)
    email = _normalize_email(email)
    operator_label = _clean_required(operator_label, "Operator attribution label", 120)
    reason = _clean_required(reason, "Reason", 500)
    if not password:
        raise BootstrapError("A password is required.")
    try:
        validate_password(password, email)
    except ValueError as exc:
        raise BootstrapError(str(exc)) from exc
    password_hash = hash_password(password)

    try:
        _acquire_bootstrap_lock(db)
        _assert_migration_head(db)
        conflicts = _freshness_conflicts(db)
        if conflicts:
            raise BootstrapError(
                "Refusing first-owner bootstrap because application data already "
                f"exists ({', '.join(conflicts[:8])})."
            )

        now = utcnow()
        owner = User(
            name=owner_name,
            email=email,
            password_hash=password_hash,
            is_active=True,
            failed_login_count=0,
            created_at=now,
            updated_at=now,
        )
        db.add(owner)
        db.flush()

        workspace = Workspace(
            name=workspace_name,
            slug=_workspace_slug(workspace_name),
            owner_user_id=owner.id,
            is_demo=False,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        db.add(workspace)
        db.flush()

        membership = WorkspaceMembership(
            workspace_id=workspace.id,
            user_id=owner.id,
            role="Owner",
            status="active",
            joined_at=now,
            created_at=now,
            updated_at=now,
        )
        db.add(membership)

        record_operator_event(
            db,
            event_type=EVENT_BOOTSTRAP,
            operator_label=operator_label,
            reason=reason,
            target_user_id=owner.id,
            workspace_id=workspace.id,
            metadata={"workspace_slug": workspace.slug},
        )
        db.commit()
        return {
            "status": "created",
            "user_id": owner.id,
            "workspace_id": workspace.id,
            "membership_id": membership.id,
            "email": owner.email,
        }
    except BootstrapError:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise BootstrapError(
            "Bootstrap could not be completed because a conflicting record exists."
        ) from exc
    except Exception:
        db.rollback()
        raise


def _find_user_for_update(db: Session, email: str) -> User:
    normalized = str(email or "").strip().lower()
    user = (
        db.query(User)
        .filter(func.lower(User.email) == normalized)
        .with_for_update()
        .first()
    )
    if user is None:
        raise AccountLifecycleError("No user exists with that email address.")
    return user


def inspect_account(db: Session, email: str) -> dict[str, Any]:
    user = (
        db.query(User)
        .filter(func.lower(User.email) == str(email or "").strip().lower())
        .first()
    )
    if user is None:
        raise AccountLifecycleError("No user exists with that email address.")
    memberships = (
        db.query(WorkspaceMembership, Workspace)
        .join(Workspace, Workspace.id == WorkspaceMembership.workspace_id)
        .filter(WorkspaceMembership.user_id == user.id)
        .order_by(WorkspaceMembership.workspace_id.asc())
        .all()
    )
    active_sessions = (
        db.query(UserSession)
        .filter(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .count()
    )
    return {
        "user_id": user.id,
        "name": user.name,
        "email": user.email,
        "is_active": bool(user.is_active),
        "failed_login_count": int(user.failed_login_count or 0),
        "locked_until": user.locked_until.isoformat() if user.locked_until else None,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "active_sessions": active_sessions,
        "memberships": [
            {
                "workspace_id": workspace.id,
                "workspace_name": workspace.name,
                "role": membership.role,
                "status": membership.status,
            }
            for membership, workspace in memberships
        ],
    }


def revoke_all_sessions(
    db: Session,
    *,
    user_id: int,
    exclude_session_id: Optional[int] = None,
) -> int:
    query = db.query(UserSession).filter(
        UserSession.user_id == user_id,
        UserSession.revoked_at.is_(None),
    )
    if exclude_session_id is not None:
        query = query.filter(UserSession.id != exclude_session_id)
    return query.update(
        {UserSession.revoked_at: utcnow()},
        synchronize_session=False,
    )


def revoke_other_sessions(
    db: Session,
    *,
    user_id: int,
    current_session_id: int,
    workspace_id: Optional[int] = None,
) -> int:
    count = revoke_all_sessions(
        db,
        user_id=user_id,
        exclude_session_id=current_session_id,
    )
    record_user_event(
        db,
        event_type="account.other_sessions_revoked",
        user_id=user_id,
        reason="user revoked other active sessions",
        workspace_id=workspace_id,
        metadata={"revoked_count": int(count)},
    )
    db.commit()
    return int(count)


def change_password(
    db: Session,
    *,
    user_id: int,
    current_password: str,
    new_password: str,
    confirm_password: str,
    workspace_id: Optional[int] = None,
) -> int:
    """Change a password, revoke every session and record a user event.

    The current session is revoked too, so the caller must sign in again.
    Returns the number of sessions revoked.
    """
    user = (
        db.query(User)
        .filter(User.id == user_id)
        .with_for_update()
        .first()
    )
    if user is None or not user.is_active:
        raise AccountLifecycleError("The account is not available.")
    if not verify_password(current_password, user.password_hash):
        raise AccountLifecycleError("Current password is incorrect.")
    if new_password != confirm_password:
        raise AccountLifecycleError("New password confirmation does not match.")
    if new_password == current_password:
        raise AccountLifecycleError("New password must differ from the current password.")
    try:
        validate_password(new_password, user.email)
    except ValueError as exc:
        raise AccountLifecycleError(str(exc)) from exc

    user.password_hash = hash_password(new_password)
    user.failed_login_count = 0
    user.locked_until = None
    revoked = revoke_all_sessions(db, user_id=user.id)
    record_user_event(
        db,
        event_type=EVENT_PASSWORD_CHANGED,
        user_id=user.id,
        reason="user changed password",
        workspace_id=workspace_id,
        metadata={"sessions_revoked": int(revoked)},
    )
    db.commit()
    return int(revoked)


def _owner_workspaces_for_update(db: Session, user_id: int) -> list[Workspace]:
    owner_ids = {
        row[0]
        for row in db.query(WorkspaceMembership.workspace_id)
        .filter(
            WorkspaceMembership.user_id == user_id,
            WorkspaceMembership.role == "Owner",
            WorkspaceMembership.status == "active",
        )
        .all()
    }
    owner_ids.update(
        row[0]
        for row in db.query(Workspace.id)
        .filter(Workspace.owner_user_id == user_id)
        .all()
    )
    if not owner_ids:
        return []
    return (
        db.query(Workspace)
        .filter(Workspace.id.in_(owner_ids), Workspace.deleted_at.is_(None))
        .order_by(Workspace.id.asc())
        .with_for_update()
        .all()
    )


def _other_active_owner_exists(db: Session, workspace_id: int, user_id: int) -> bool:
    return (
        db.query(WorkspaceMembership.id)
        .join(User, User.id == WorkspaceMembership.user_id)
        .filter(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.role == "Owner",
            WorkspaceMembership.status == "active",
            WorkspaceMembership.user_id != user_id,
            User.is_active.is_(True),
        )
        .first()
        is not None
    )


def deactivate_account(
    db: Session,
    *,
    email: str,
    operator_label: str,
    reason: str,
) -> dict[str, Any]:
    operator_label = _clean_required(operator_label, "Operator attribution label", 120)
    reason = _clean_required(reason, "Reason", 500)
    user = _find_user_for_update(db, email)
    if not user.is_active:
        return {
            "status": "already_inactive",
            "user_id": user.id,
            "email": user.email,
            "revoked_sessions": 0,
        }

    owner_workspaces = _owner_workspaces_for_update(db, user.id)
    for workspace in owner_workspaces:
        membership = (
            db.query(WorkspaceMembership)
            .filter(
                WorkspaceMembership.workspace_id == workspace.id,
                WorkspaceMembership.user_id == user.id,
            )
            .with_for_update()
            .first()
        )
        is_owner_membership = bool(
            membership
            and membership.role == "Owner"
            and membership.status == "active"
        )
        if workspace.owner_user_id == user.id or is_owner_membership:
            if workspace.owner_user_id == user.id:
                db.rollback()
                raise AccountLifecycleError(
                    "Cannot deactivate this account: it is the primary Owner of "
                    f"workspace {workspace.name!r} (id {workspace.id}). "
                    "Transfer ownership first."
                )
            if not _other_active_owner_exists(db, workspace.id, user.id):
                db.rollback()
                raise AccountLifecycleError(
                    "Cannot deactivate this account: it is the only active Owner of "
                    f"workspace {workspace.name!r} (id {workspace.id}). "
                    "Transfer ownership first."
                )

    revoked = revoke_all_sessions(db, user_id=user.id)
    user.is_active = False
    record_operator_event(
        db,
        event_type=EVENT_DEACTIVATED,
        operator_label=operator_label,
        reason=reason,
        target_user_id=user.id,
        metadata={
            "revoked_sessions": int(revoked),
            "owner_workspaces_checked": [workspace.id for workspace in owner_workspaces],
        },
    )
    db.commit()
    return {
        "status": "deactivated",
        "user_id": user.id,
        "email": user.email,
        "revoked_sessions": int(revoked),
        "owner_workspaces_checked": [workspace.id for workspace in owner_workspaces],
    }


def reactivate_account(
    db: Session,
    *,
    email: str,
    operator_label: str,
    reason: str,
) -> dict[str, Any]:
    operator_label = _clean_required(operator_label, "Operator attribution label", 120)
    reason = _clean_required(reason, "Reason", 500)
    user = _find_user_for_update(db, email)
    if user.is_active:
        return {
            "status": "already_active",
            "user_id": user.id,
            "email": user.email,
        }
    user.is_active = True
    user.failed_login_count = 0
    user.locked_until = None
    record_operator_event(
        db,
        event_type=EVENT_REACTIVATED,
        operator_label=operator_label,
        reason=reason,
        target_user_id=user.id,
        metadata={"sessions_restored": False},
    )
    db.commit()
    return {
        "status": "reactivated",
        "user_id": user.id,
        "email": user.email,
        "sessions_restored": False,
    }


def reset_account_password(
    db: Session,
    *,
    email: str,
    new_password: str,
    operator_label: str,
    reason: str,
) -> dict[str, Any]:
    operator_label = _clean_required(operator_label, "Operator attribution label", 120)
    reason = _clean_required(reason, "Reason", 500)
    user = _find_user_for_update(db, email)
    try:
        validate_password(new_password, user.email)
    except ValueError as exc:
        db.rollback()
        raise AccountLifecycleError(str(exc)) from exc
    user.password_hash = hash_password(new_password)
    user.failed_login_count = 0
    user.locked_until = None
    revoked = revoke_all_sessions(db, user_id=user.id)
    record_operator_event(
        db,
        event_type=EVENT_OPERATOR_PASSWORD_RESET,
        operator_label=operator_label,
        reason=reason,
        target_user_id=user.id,
        metadata={"revoked_sessions": int(revoked)},
    )
    db.commit()
    return {
        "status": "password_reset",
        "user_id": user.id,
        "email": user.email,
        "revoked_sessions": int(revoked),
    }
