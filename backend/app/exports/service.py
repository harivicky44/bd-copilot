"""Secure, bounded workspace and account exports with durable job metadata."""

from __future__ import annotations

import base64
import csv
import datetime
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Optional

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from backend.app.services.audit_service import record_audit_event
from backend.app.config import settings
from backend.app.database import ALEMBIC_HEAD
from backend.app.exports.crypto import (
    ExportDecryptionError,
    ExportEncryptionError,
    decrypt_export_file,
    encrypt_export_file,
    export_encryption_status,
    load_export_keyring,
    sha256_file,
)
from backend.app.exports.errors import (
    DataLifecycleError,
    ExportConfigurationError,
    ExportConflictError,
    ExportExpiredError,
    ExportForbiddenError,
    ExportNotFoundError,
    ExportRateLimitError,
    ExportVerificationError,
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
    PlatformSecurityEvent,
    Setting,
    Signal,
    Task,
    User,
    UserSession,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
    utcnow,
)
from backend.app.services.security_events import (
    record_platform_security_event,
    record_user_event,
)


FORMAT_VERSION = "1.0"
_EXPORT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
_SENSITIVE_FIELDS = {
    "password_hash",
    "token_hash",
    "csrf_token_hash",
    "encrypted_secret",
    "encryption_key_version",
    "access_token_encrypted",
    "access_token_key_version",
    "refresh_token_encrypted",
    "refresh_token_key_version",
    "code_verifier_encrypted",
    "code_verifier_key_version",
    "encrypted_payload",
    "state_hash",
    "nonce",
    "deduplication_key",
    "ip_address",
    "user_agent",
}
_SECRET_KEY_PARTS = (
    "password",
    "passwd",
    "token",
    "secret",
    "api_key",
    "apikey",
    "credential",
    "private_key",
)
_WORKSPACE_ENTITIES: tuple[tuple[str, Any], ...] = (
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
    ("audit_events", AuditEvent),
    ("workspace_memberships", WorkspaceMembership),
    ("workspace_invitations", WorkspaceInvitation),
    ("ai_provider_credentials", AIProviderCredential),
    ("ai_usage_records", AIUsageRecord),
    ("ai_usage_policies", AIUsagePolicy),
    ("ai_crm_context_policies", AICrmContextPolicy),
    ("ai_usage_reservations", AIUsageReservation),
    ("ai_usage_alerts", AIUsageAlert),
    ("ai_evaluation_runs", AIEvaluationRun),
    ("linkedin_connections", LinkedInConnection),
    ("linkedin_post_publications", LinkedInPostPublication),
    ("email_outbox", EmailOutbox),
    ("data_exports", DataExport),
    ("deletion_requests", DeletionRequest),
)


@dataclass
class ExportResult:
    job: DataExport
    manifest: dict[str, Any]


def _json_safe(value: Any, *, key: str = "") -> Any:
    if isinstance(value, datetime.datetime):
        return value.isoformat() + ("Z" if value.tzinfo is None else "")
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, dict):
        return {
            str(item_key): (
                "[redacted]"
                if any(part in str(item_key).lower() for part in _SECRET_KEY_PARTS)
                else _json_safe(item_value, key=str(item_key))
            )
            for item_key, item_value in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_json_safe(item, key=key) for item in value]
    if isinstance(value, str) and key.endswith("_json"):
        try:
            return _json_safe(json.loads(value), key=key)
        except (TypeError, ValueError):
            return value
    if isinstance(value, float) and value != value:
        return None
    return value


@lru_cache(maxsize=64)
def _model_columns(model: Any) -> tuple[str, ...]:
    return tuple(column.name for column in inspect(model).columns)


def _safe_row(model: Any, obj: Any, *, extra: Optional[dict] = None) -> dict[str, Any]:
    row: dict[str, Any] = {}
    for name in _model_columns(model):
        if name in _SENSITIVE_FIELDS:
            continue
        value = getattr(obj, name, None)
        if name.endswith("_json") or name in {"value_json", "metadata_json"}:
            value = _json_safe(value, key=name)
        else:
            value = _json_safe(value)
        row[name] = value
    if extra:
        row.update({key: _json_safe(value) for key, value in extra.items()})
    return row


def _setting_row(setting: Setting) -> Optional[dict[str, Any]]:
    if any(part in setting.key.lower() for part in _SECRET_KEY_PARTS):
        return None
    row = _safe_row(Setting, setting)
    row["value_json"] = _json_safe(setting.value_json, key="value_json")
    return row


def _safe_user_profile(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "designation": user.designation,
        "timezone": user.timezone,
        "avatar": user.avatar,
        "email_verified": user.email_verified_at is not None,
        "email_verified_at": _json_safe(user.email_verified_at),
        "pending_email": user.pending_email,
        "is_active": bool(user.is_active),
        "deletion_requested_at": _json_safe(user.deletion_requested_at),
        "anonymized_at": _json_safe(user.anonymized_at),
        "created_at": _json_safe(user.created_at),
        "updated_at": _json_safe(user.updated_at),
        "last_login_at": _json_safe(user.last_login_at),
    }


def _export_storage_dir() -> Path:
    path = Path(settings.EXPORT_STORAGE_PATH).expanduser().resolve()
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def _work_dir() -> Path:
    configured = (settings.EXPORT_WORK_DIR or "").strip()
    path = (
        Path(configured).expanduser().resolve()
        if configured
        else Path(tempfile.gettempdir()) / "bd_copilot_exports"
    )
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def cleanup_export_workdirs(*, older_than_seconds: int = 86400) -> int:
    cutoff = utcnow() - datetime.timedelta(seconds=max(3600, older_than_seconds))
    removed = 0
    for path in _work_dir().glob("bdcexport-*"):
        try:
            if path.is_dir() and datetime.datetime.fromtimestamp(
                path.stat().st_mtime, tz=datetime.timezone.utc
            ).replace(tzinfo=None) < cutoff:
                shutil.rmtree(path, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed


def _artifact_path(export_id: str) -> Path:
    if not _EXPORT_ID.match(export_id):
        raise ExportNotFoundError("The export ID is invalid.")
    return _export_storage_dir() / f"{export_id}.bdcx"


def _safe_export_id() -> str:
    return f"{utcnow().strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(8)}"


def _expiry() -> Optional[datetime.datetime]:
    hours = int(settings.EXPORT_ARTIFACT_TTL_HOURS)
    if hours <= 0:
        return None
    return utcnow() + datetime.timedelta(hours=hours)


def _enforce_export_policy(
    db: Session,
    *,
    scope: str,
    workspace_id: int | None = None,
    account_user_id: int | None = None,
) -> None:
    now = utcnow()
    cooldown = max(0, int(settings.EXPORT_REQUEST_COOLDOWN_SECONDS))
    query = db.query(DataExport).filter(DataExport.scope == scope)
    if scope == "workspace":
        query = query.filter(DataExport.workspace_id == workspace_id)
    else:
        query = query.filter(DataExport.account_user_id == account_user_id)
    recent = query.order_by(DataExport.created_at.desc()).first()
    if (
        recent is not None
        and cooldown > 0
        and recent.created_at is not None
        and (now - recent.created_at).total_seconds() < cooldown
    ):
        raise ExportRateLimitError(
            "Wait before requesting another export for this scope."
        )
    active_count = (
        query.filter(
            DataExport.status == "completed",
            (DataExport.expires_at.is_(None)) | (DataExport.expires_at > now),
        ).count()
    )
    if active_count >= max(1, int(settings.EXPORT_MAX_COMPLETED_PER_SCOPE)):
        raise ExportRateLimitError(
            "The export artifact limit for this scope is reached. Cancel or wait "
            "for older artifacts to expire."
        )


def _read_session():
    url = make_url(settings.DATABASE_URL)
    if url.get_backend_name() == "postgresql":
        engine = create_engine(
            url,
            poolclass=NullPool,
            isolation_level="REPEATABLE READ",
            connect_args={
                "connect_timeout": max(1, settings.DATABASE_CONNECT_TIMEOUT_SECONDS)
            },
        )
        session = Session(bind=engine)
        session.execute(text("SET TRANSACTION READ ONLY"))
        return session, engine
    if url.get_backend_name() == "sqlite":
        from backend.app.database import assert_database_url_is_safe

        try:
            assert_database_url_is_safe(settings.DATABASE_URL)
        except RuntimeError as exc:
            raise ExportConfigurationError(str(exc)) from exc
        engine = create_engine(
            url,
            poolclass=NullPool,
            connect_args={"check_same_thread": False},
        )
        session = Session(bind=engine)
        session.execute(text("PRAGMA query_only=ON"))
        return session, engine
    raise ExportConfigurationError("The configured database is not supported for export.")


def _workspace_query(session: Session, model: Any, workspace_id: int):
    return session.query(model).filter(model.workspace_id == workspace_id)


def _entity_rows(session: Session, entity: str, model: Any, workspace_id: int):
    if entity == "ai_evaluation_results":
        return (
            session.query(AIEvaluationResult)
            .join(AIEvaluationRun, AIEvaluationRun.id == AIEvaluationResult.run_id)
            .filter(AIEvaluationRun.workspace_id == workspace_id)
        )
    query = _workspace_query(session, model, workspace_id)
    if model is WorkspaceMembership:
        from sqlalchemy.orm import joinedload

        query = query.options(joinedload(WorkspaceMembership.user))
    if model is DataHold:
        query = query.filter(DataHold.status == "active")
    return query


def _counts_for_workspace(session: Session, workspace_id: int) -> dict[str, int]:
    counts: dict[str, int] = {}
    for entity, model in _WORKSPACE_ENTITIES:
        query = _entity_rows(session, entity, model, workspace_id)
        if model is DataHold:
            query = query.filter(DataHold.status == "active")
        counts[entity] = int(query.count())
    counts["ai_evaluation_results"] = int(
        session.query(AIEvaluationResult)
        .join(AIEvaluationRun, AIEvaluationRun.id == AIEvaluationResult.run_id)
        .filter(AIEvaluationRun.workspace_id == workspace_id)
        .count()
    )
    counts["workspace"] = 1
    return counts


def _entity_row(entity: str, model: Any, obj: Any) -> dict[str, Any]:
    if entity == "workspace_memberships":
        user = getattr(obj, "user", None)
        return _safe_row(
            model,
            obj,
            extra={
                "user_name": user.name if user else None,
                "user_email": user.email if user else None,
            },
        )
    if entity == "settings":
        return _setting_row(obj) or {}
    if entity == "ai_provider_credentials":
        row = _safe_row(model, obj)
        row["credential_configured"] = bool(obj.encrypted_secret)
        return row
    if entity == "linkedin_connections":
        row = _safe_row(model, obj)
        row["access_token_configured"] = bool(obj.access_token_encrypted)
        row["refresh_token_configured"] = bool(obj.refresh_token_encrypted)
        return row
    if entity == "data_exports":
        row = _safe_row(model, obj)
        row.pop("artifact_filename", None)
        return row
    return _safe_row(model, obj)


def _csv_cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return value


def _write_json_entity(
    archive: zipfile.ZipFile,
    entry: str,
    entity: str,
    rows: Iterable[dict[str, Any]],
    counts: dict[str, int],
) -> None:
    count = 0
    with archive.open(entry, "w") as raw:
        with io.TextIOWrapper(raw, encoding="utf-8", newline="") as output:
            output.write('{"entity":')
            output.write(json.dumps(entity))
            output.write(',"records":[')
            for row in rows:
                if count:
                    output.write(",")
                output.write(json.dumps(row, ensure_ascii=False, sort_keys=True))
                count += 1
            output.write("]}")
    counts[entity] = count


def _write_csv_entity(
    archive: zipfile.ZipFile,
    entry: str,
    rows: Iterable[dict[str, Any]],
) -> None:
    with archive.open(entry, "w") as raw:
        with io.TextIOWrapper(raw, encoding="utf-8", newline="") as output:
            writer = None
            for row in rows:
                if writer is None:
                    writer = csv.DictWriter(output, fieldnames=list(row.keys()))
                    writer.writeheader()
                writer.writerow({key: _csv_cell(value) for key, value in row.items()})
            if writer is None:
                writer = csv.DictWriter(output, fieldnames=["_empty"])
                writer.writeheader()


def _zip_entry_checksums(path: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    with zipfile.ZipFile(path, "r") as archive:
        for info in archive.infolist():
            if info.filename == "manifest.json":
                continue
            hasher = hashlib.sha256()
            with archive.open(info, "r") as handle:
                while True:
                    chunk = handle.read(1024 * 1024)
                    if not chunk:
                        break
                    hasher.update(chunk)
            entries.append(
                {
                    "path": info.filename,
                    "size": int(info.file_size),
                    "sha256": hasher.hexdigest(),
                }
            )
    return sorted(entries, key=lambda item: item["path"])


def _content_checksum(entries: list[dict[str, Any]]) -> str:
    hasher = hashlib.sha256()
    for entry in entries:
        hasher.update(entry["path"].encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(entry["sha256"].encode("ascii"))
        hasher.update(b"\n")
    return hasher.hexdigest()


def _build_workspace_zip(
    destination: Path,
    *,
    export_id: str,
    workspace: Workspace,
    requested_by: User,
    session: Session,
) -> dict[str, Any]:
    counts: dict[str, int] = {}
    all_rows: dict[str, list[dict[str, Any]]] = {}
    with zipfile.ZipFile(
        destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as archive:
        workspace_row = _safe_row(
            Workspace,
            workspace,
            extra={
                "export_note": (
                    "Shared workspace data. Archived records retain deleted_at."
                )
            },
        )
        _write_json_entity(
            archive,
            "json/workspace.json",
            "workspace",
            [workspace_row],
            counts,
        )
        for entity, model in _WORKSPACE_ENTITIES:
            rows = (
                _entity_row(entity, model, obj)
                for obj in _entity_rows(session, entity, model, workspace.id).yield_per(
                    max(1, settings.EXPORT_BATCH_SIZE)
                )
                if not (entity == "settings" and _setting_row(obj) is None)
            )
            _write_json_entity(
                archive,
                f"json/{entity}.json",
                entity,
                rows,
                counts,
            )
        evaluation_rows = (
            _safe_row(AIEvaluationResult, obj)
            for obj in _entity_rows(
                session, "ai_evaluation_results", AIEvaluationResult, workspace.id
            ).yield_per(max(1, settings.EXPORT_BATCH_SIZE))
        )
        _write_json_entity(
            archive,
            "json/ai_evaluation_results.json",
            "ai_evaluation_results",
            evaluation_rows,
            counts,
        )
        # CSV mirrors the principal business collections. JSON remains the
        # authoritative complete representation.
        for entity, model in (
            ("companies", Company),
            ("leads", Lead),
            ("opportunities", Opportunity),
            ("tasks", Task),
            ("activities", Activity),
            ("signals", Signal),
            ("goals", Goal),
            ("workspace_memberships", WorkspaceMembership),
            ("workspace_invitations", WorkspaceInvitation),
        ):
            rows = (
                _entity_row(entity, model, obj)
                for obj in _entity_rows(session, entity, model, workspace.id).yield_per(
                    max(1, settings.EXPORT_BATCH_SIZE)
                )
            )
            _write_csv_entity(archive, f"csv/{entity}.csv", rows)
        with archive.open("README.txt", "w") as raw:
            raw.write(
                (
                    "BD_Copilot workspace export\n"
                    f"Export ID: {export_id}\n"
                    f"Workspace ID: {workspace.id}\n"
                    "JSON files preserve identifiers and relationships. CSV files "
                    "are convenience views and use formula-safe text prefixes.\n"
                    "Secrets, password hashes, session tokens, OAuth tokens, AI "
                    "credentials and email bearer tokens are never exported.\n"
                ).encode("utf-8")
            )
    entries = _zip_entry_checksums(destination)
    manifest = {
        "format_version": FORMAT_VERSION,
        "export_id": export_id,
        "scope": "workspace",
        "workspace": {
            "id": workspace.id,
            "name": workspace.name,
            "slug": workspace.slug,
            "created_at": _json_safe(workspace.created_at),
        },
        "requested_by_user_id": requested_by.id,
        "created_at": _json_safe(utcnow()),
        "application_version": settings.VERSION,
        "alembic_head": ALEMBIC_HEAD,
        "counts": counts,
        "entries": entries,
        "content_sha256": _content_checksum(entries),
        "excluded": [
            "password_hash",
            "session tokens and hashes",
            "account and email bearer tokens",
            "AI provider secrets",
            "LinkedIn OAuth tokens",
            "email outbox encrypted payloads",
            "platform security events and operator metadata",
            "transient OAuth transactions and email cooldowns",
        ],
        "notes": [
            "Soft-deleted business records are included with deleted_at set.",
            "The export is a point-in-time logical copy, not a live sync.",
        ],
    }
    with zipfile.ZipFile(
        destination, "a", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as archive:
        archive.writestr(
            "manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True),
        )
    return manifest


def _account_json_entries(
    session: Session,
    *,
    user: User,
    export_id: str,
) -> tuple[dict[str, int], list[dict[str, Any]]]:
    counts: dict[str, int] = {}
    memberships = (
        session.query(WorkspaceMembership)
        .filter(WorkspaceMembership.user_id == user.id)
        .all()
    )
    events = (
        session.query(AuditEvent)
        .filter(AuditEvent.actor_user_id == user.id)
        .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
        .all()
    )
    sessions = (
        session.query(UserSession)
        .filter(UserSession.user_id == user.id)
        .order_by(UserSession.created_at.asc())
        .all()
    )
    exports = (
        session.query(DataExport)
        .filter(DataExport.account_user_id == user.id)
        .order_by(DataExport.created_at.asc())
        .all()
    )
    requests = (
        session.query(DeletionRequest)
        .filter(DeletionRequest.target_user_id == user.id)
        .order_by(DeletionRequest.requested_at.asc())
        .all()
    )
    credentials = (
        session.query(LinkedInConnection)
        .filter(LinkedInConnection.user_id == user.id)
        .all()
    )
    security_events = (
        session.query(PlatformSecurityEvent)
        .filter(
            PlatformSecurityEvent.actor_type == "user",
            PlatformSecurityEvent.actor_user_id == user.id,
        )
        .order_by(PlatformSecurityEvent.created_at.asc())
        .all()
    )
    data = {
        "profile": [_safe_user_profile(user)],
        "memberships": [
            _safe_row(
                WorkspaceMembership,
                membership,
                extra={
                    "workspace_name": membership.workspace.name if membership.workspace else None,
                },
            )
            for membership in memberships
        ],
        "audit_activity": [
            {
                "id": event.id,
                "workspace_id": event.workspace_id,
                "action": event.action,
                "entity_type": event.entity_type,
                "entity_id": event.entity_id,
                "created_at": _json_safe(event.created_at),
            }
            for event in events
        ],
        "sessions": [
            {
                "id": item.id,
                "created_at": _json_safe(item.created_at),
                "last_seen_at": _json_safe(item.last_seen_at),
                "expires_at": _json_safe(item.expires_at),
                "revoked_at": _json_safe(item.revoked_at),
                "active_workspace_id": item.active_workspace_id,
            }
            for item in sessions
        ],
        "security_events": [
            {
                "event_type": item.event_type,
                "workspace_id": item.workspace_id,
                "reason": item.reason,
                "created_at": _json_safe(item.created_at),
            }
            for item in security_events
        ],
        "linkedin_connections": [
            _entity_row("linkedin_connections", LinkedInConnection, item)
            for item in credentials
        ],
        "exports": [_entity_row("data_exports", DataExport, item) for item in exports],
        "deletion_requests": [
            _entity_row("deletion_requests", DeletionRequest, item)
            for item in requests
        ],
    }
    counts = {key: len(value) for key, value in data.items()}
    return counts, data


def _build_account_zip(
    destination: Path,
    *,
    export_id: str,
    user: User,
    session: Session,
) -> dict[str, Any]:
    counts, data = _account_json_entries(session, user=user, export_id=export_id)
    with zipfile.ZipFile(
        destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as archive:
        for entity, rows in data.items():
            _write_json_entity(
                archive,
                f"json/{entity}.json",
                entity,
                rows,
                counts,
            )
        for entity in ("memberships", "sessions"):
            _write_csv_entity(
                archive,
                f"csv/{entity}.csv",
                data.get(entity, []),
            )
        with archive.open("README.txt", "w") as raw:
            raw.write(
                (
                    "BD_Copilot personal account export\n"
                    f"Export ID: {export_id}\n"
                    f"Account ID: {user.id}\n"
                    "This contains your account data and safe references to shared "
                    "workspace activity. It does not contain full CRM records, "
                    "other users' data, tokens, credentials or platform operator "
                    "metadata.\n"
                ).encode("utf-8")
            )
    entries = _zip_entry_checksums(destination)
    manifest = {
        "format_version": FORMAT_VERSION,
        "export_id": export_id,
        "scope": "account",
        "account": {"user_id": user.id},
        "requested_by_user_id": user.id,
        "created_at": _json_safe(utcnow()),
        "application_version": settings.VERSION,
        "alembic_head": ALEMBIC_HEAD,
        "counts": counts,
        "entries": entries,
        "content_sha256": _content_checksum(entries),
        "excluded": [
            "password hashes",
            "session tokens and CSRF hashes",
            "email/account bearer tokens",
            "AI provider credentials",
            "LinkedIn OAuth tokens",
            "platform security events and operator-only metadata",
            "full CRM records from shared workspaces",
        ],
        "notes": [
            "Workspace audit activity is represented by safe action references only.",
            "Shared CRM records remain workspace data and are not copied here.",
        ],
    }
    with zipfile.ZipFile(
        destination, "a", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as archive:
        archive.writestr(
            "manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True),
        )
    return manifest


def _copy_artifact(source: Path, export_id: str) -> Path:
    target = _artifact_path(export_id)
    if target.exists():
        raise ExportConflictError("That export artifact already exists.")
    descriptor = os.open(str(target), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as output:
            with source.open("rb") as input_handle:
                shutil.copyfileobj(input_handle, output, length=1024 * 1024)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(target, 0o600)
    except Exception:
        try:
            target.unlink()
        except OSError:
            pass
        raise
    return target


def _verify_artifact(path: Path, expected_sha256: str, expected_size: int) -> None:
    if not path.exists():
        raise ExportVerificationError("The export artifact is missing.")
    if path.stat().st_size != expected_size:
        raise ExportVerificationError("The export artifact size is inconsistent.")
    if sha256_file(path) != expected_sha256:
        raise ExportVerificationError("The export artifact checksum is inconsistent.")


def _safe_failure(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, ExportConfigurationError):
        return "configuration", "Export encryption is not configured."
    if isinstance(exc, DataLifecycleError):
        return exc.code[:80], str(exc)[:300]
    if isinstance(exc, ExportEncryptionError):
        return "encryption", "The export artifact could not be encrypted."
    return "export_failed", "The export could not be completed safely."


def _raise_export_failure(exc: Exception) -> None:
    if isinstance(exc, DataLifecycleError):
        raise exc
    if isinstance(exc, ExportEncryptionError):
        raise ExportConfigurationError(
            "The export encryption configuration is unavailable."
        ) from exc
    if isinstance(exc, ExportDecryptionError):
        raise ExportVerificationError(
            "The export artifact could not be decrypted safely."
        ) from exc
    raise DataLifecycleError("The export could not be completed safely.") from exc


def create_workspace_export(
    db: Session,
    *,
    workspace: Workspace,
    user: User,
) -> DataExport:
    try:
        load_export_keyring()
    except ExportEncryptionError as exc:
        raise ExportConfigurationError(
            "Export encryption is not configured."
        ) from exc
    if not workspace.is_active or workspace.deleted_at is not None:
        raise ExportForbiddenError("The workspace is not available for export.")
    if workspace.owner_user_id != user.id:
        raise ExportForbiddenError("Only the workspace Owner can export the workspace.")
    active = (
        db.query(DataExport)
        .filter(
            DataExport.workspace_id == workspace.id,
            DataExport.status == "processing",
        )
        .first()
    )
    if active is not None:
        raise ExportConflictError("A workspace export is already processing.")
    _enforce_export_policy(db, scope="workspace", workspace_id=workspace.id)
    cleanup_export_workdirs()
    export_id = _safe_export_id()
    job = DataExport(
        export_id=export_id,
        scope="workspace",
        workspace_id=workspace.id,
        requested_by_user_id=user.id,
        status="processing",
        format_version=FORMAT_VERSION,
        created_at=utcnow(),
        expires_at=_expiry(),
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ExportConflictError(
            "A workspace export is already processing."
        ) from exc
    db.refresh(job)
    record_audit_event(
        db,
        action="export.requested",
        workspace_id=workspace.id,
        actor_user_id=user.id,
        entity_type="data_export",
        entity_id=job.id,
        metadata={"export_id": export_id, "format_version": FORMAT_VERSION},
    )
    db.commit()
    work = Path(tempfile.mkdtemp(prefix="bdcexport-", dir=_work_dir()))
    os.chmod(work, 0o700)
    zip_path = work / "export.zip"
    encrypted_path = work / "artifact.bdcx"
    uploaded = False
    try:
        read_session, engine = _read_session()
        try:
            manifest = _build_workspace_zip(
                zip_path,
                export_id=export_id,
                workspace=workspace,
                requested_by=user,
                session=read_session,
            )
        finally:
            read_session.close()
            engine.dispose()
        crypto = encrypt_export_file(
            zip_path,
            encrypted_path,
            export_id=export_id,
            scope="workspace",
            subject_id=workspace.id,
        )
        storage_path = _copy_artifact(encrypted_path, export_id)
        uploaded = True
        _verify_artifact(storage_path, crypto.artifact_sha256, crypto.artifact_size)
        job.status = "completed"
        job.artifact_filename = storage_path.name
        job.artifact_sha256 = crypto.artifact_sha256
        job.artifact_size = crypto.artifact_size
        job.encryption_key_version = crypto.key_version
        job.counts_json = json.dumps(manifest.get("counts", {}), sort_keys=True)
        job.completed_at = utcnow()
        job.expires_at = _expiry()
        record_audit_event(
            db,
            action="export.completed",
            workspace_id=workspace.id,
            actor_user_id=user.id,
            entity_type="data_export",
            entity_id=job.id,
            metadata={"export_id": export_id, "format_version": FORMAT_VERSION},
        )
        db.commit()
        db.refresh(job)
        return job
    except Exception as exc:
        db.rollback()
        if uploaded:
            try:
                _artifact_path(export_id).unlink()
            except OSError:
                pass
        job = db.query(DataExport).filter(DataExport.id == job.id).first()
        if job is not None:
            code, message = _safe_failure(exc)
            job.status = "failed"
            job.failure_code = code
            job.failure_message = message
            job.completed_at = utcnow()
            db.commit()
        _raise_export_failure(exc)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def create_account_export(db: Session, *, user: User) -> DataExport:
    try:
        load_export_keyring()
    except ExportEncryptionError as exc:
        raise ExportConfigurationError(
            "Export encryption is not configured."
        ) from exc
    if not user.is_active:
        raise ExportForbiddenError("The account is not available for export.")
    active = (
        db.query(DataExport)
        .filter(
            DataExport.account_user_id == user.id,
            DataExport.status == "processing",
        )
        .first()
    )
    if active is not None:
        raise ExportConflictError("An account export is already processing.")
    _enforce_export_policy(db, scope="account", account_user_id=user.id)
    cleanup_export_workdirs()
    export_id = _safe_export_id()
    job = DataExport(
        export_id=export_id,
        scope="account",
        account_user_id=user.id,
        requested_by_user_id=user.id,
        status="processing",
        format_version=FORMAT_VERSION,
        created_at=utcnow(),
        expires_at=_expiry(),
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ExportConflictError(
            "An account export is already processing."
        ) from exc
    db.refresh(job)
    record_user_event(
        db,
        event_type="account.export_requested",
        user_id=user.id,
        reason="user requested a personal account export",
        metadata={"export_id": export_id, "format_version": FORMAT_VERSION},
    )
    db.commit()
    work = Path(tempfile.mkdtemp(prefix="bdcexport-", dir=_work_dir()))
    os.chmod(work, 0o700)
    zip_path = work / "export.zip"
    encrypted_path = work / "artifact.bdcx"
    uploaded = False
    try:
        read_session, engine = _read_session()
        try:
            manifest = _build_account_zip(
                zip_path,
                export_id=export_id,
                user=user,
                session=read_session,
            )
        finally:
            read_session.close()
            engine.dispose()
        crypto = encrypt_export_file(
            zip_path,
            encrypted_path,
            export_id=export_id,
            scope="account",
            subject_id=user.id,
        )
        storage_path = _copy_artifact(encrypted_path, export_id)
        uploaded = True
        _verify_artifact(storage_path, crypto.artifact_sha256, crypto.artifact_size)
        job.status = "completed"
        job.artifact_filename = storage_path.name
        job.artifact_sha256 = crypto.artifact_sha256
        job.artifact_size = crypto.artifact_size
        job.encryption_key_version = crypto.key_version
        job.counts_json = json.dumps(manifest.get("counts", {}), sort_keys=True)
        job.completed_at = utcnow()
        job.expires_at = _expiry()
        record_user_event(
            db,
            event_type="account.export_completed",
            user_id=user.id,
            reason="user completed a personal account export",
            metadata={"export_id": export_id, "format_version": FORMAT_VERSION},
        )
        db.commit()
        db.refresh(job)
        return job
    except Exception as exc:
        db.rollback()
        if uploaded:
            try:
                _artifact_path(export_id).unlink()
            except OSError:
                pass
        job = db.query(DataExport).filter(DataExport.id == job.id).first()
        if job is not None:
            code, message = _safe_failure(exc)
            job.status = "failed"
            job.failure_code = code
            job.failure_message = message
            job.completed_at = utcnow()
            db.commit()
        _raise_export_failure(exc)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _job_out(job: DataExport) -> dict[str, Any]:
    return {
        "export_id": job.export_id,
        "scope": job.scope,
        "status": job.status,
        "format_version": job.format_version,
        "created_at": _json_safe(job.created_at),
        "completed_at": _json_safe(job.completed_at),
        "expires_at": _json_safe(job.expires_at),
        "artifact_sha256": job.artifact_sha256,
        "artifact_size": job.artifact_size,
        "counts": json.loads(job.counts_json or "{}"),
        "failure_code": job.failure_code,
        "failure_message": job.failure_message,
        "download_count": int(job.download_count or 0),
    }


def list_exports(
    db: Session,
    *,
    user: User,
    workspace: Optional[Workspace] = None,
) -> list[dict[str, Any]]:
    jobs = []
    if workspace is not None and workspace.owner_user_id == user.id:
        jobs.extend(
            db.query(DataExport)
            .filter(DataExport.workspace_id == workspace.id)
            .order_by(DataExport.created_at.desc())
            .limit(100)
            .all()
        )
    jobs.extend(
        db.query(DataExport)
        .filter(DataExport.account_user_id == user.id)
        .order_by(DataExport.created_at.desc())
        .limit(100)
        .all()
    )
    unique = {job.id: job for job in jobs}
    return [_job_out(job) for job in sorted(unique.values(), key=lambda x: x.id, reverse=True)]


def get_export(db: Session, export_id: str) -> DataExport:
    if not _EXPORT_ID.match(export_id or ""):
        raise ExportNotFoundError("Export not found.")
    job = db.query(DataExport).filter(DataExport.export_id == export_id).first()
    if job is None:
        raise ExportNotFoundError("Export not found.")
    return job


def _expire_if_needed(db: Session, job: DataExport) -> None:
    if job.status == "completed" and job.expires_at is not None and job.expires_at <= utcnow():
        job.status = "expired"
        job.failure_code = "expired"
        job.failure_message = "The export artifact has expired."
        db.commit()
        raise ExportExpiredError("The export artifact has expired.")
    if job.status == "expired":
        raise ExportExpiredError("The export artifact has expired.")


def authorize_download(
    db: Session,
    *,
    job: DataExport,
    user: User,
    current_workspace: Optional[Workspace],
) -> None:
    _expire_if_needed(db, job)
    if job.status != "completed" or not job.artifact_sha256:
        raise ExportNotFoundError("Export artifact is not available.")
    if job.requested_by_user_id != user.id:
        raise ExportForbiddenError("This export belongs to another user.")
    if job.scope == "workspace":
        if current_workspace is None or job.workspace_id != current_workspace.id:
            raise ExportForbiddenError(
                "Switch to the export's workspace before downloading it."
            )
        if current_workspace.owner_user_id != user.id:
            raise ExportForbiddenError("Only the workspace Owner can download this export.")
    elif job.scope == "account":
        if job.account_user_id != user.id:
            raise ExportForbiddenError("This account export belongs to another user.")
    else:
        raise ExportForbiddenError("The export scope is invalid.")


def prepare_download(db: Session, job: DataExport, *, user: User) -> tuple[Path, str, Path]:
    if job.status != "completed" or not job.artifact_filename or not job.artifact_sha256:
        raise ExportNotFoundError("Export artifact is not available.")
    _expire_if_needed(db, job)
    artifact = _artifact_path(job.export_id)
    _verify_artifact(artifact, job.artifact_sha256, int(job.artifact_size or 0))
    work = Path(tempfile.mkdtemp(prefix="bdcexport-download-", dir=_work_dir()))
    os.chmod(work, 0o700)
    zip_path = work / "export.zip"
    try:
        decrypt_export_file(
            artifact,
            zip_path,
            export_id=job.export_id,
            scope=job.scope,
            subject_id=int(job.workspace_id if job.scope == "workspace" else job.account_user_id),
            key_version=int(job.encryption_key_version),
        )
        with zipfile.ZipFile(zip_path, "r") as archive:
            if archive.testzip() is not None:
                raise ExportVerificationError("The decrypted export archive is corrupt.")
            manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        if manifest.get("export_id") != job.export_id or manifest.get("scope") != job.scope:
            raise ExportVerificationError("The export manifest identity is inconsistent.")
        job.downloaded_at = utcnow()
        job.download_count = int(job.download_count or 0) + 1
        if job.scope == "workspace" and job.workspace_id is not None:
            record_audit_event(
                db,
                action="export.downloaded",
                workspace_id=job.workspace_id,
                actor_user_id=user.id,
                entity_type="data_export",
                entity_id=job.id,
                metadata={"export_id": job.export_id, "scope": job.scope},
            )
        else:
            record_user_event(
                db,
                event_type="account.export_downloaded",
                user_id=user.id,
                reason="user downloaded a personal account export",
                metadata={"export_id": job.export_id},
            )
        db.commit()
        filename = (
            f"bd_copilot_workspace_{job.workspace_id}_{job.export_id}.zip"
            if job.scope == "workspace"
            else f"bd_copilot_account_{user.id}_{job.export_id}.zip"
        )
        return zip_path, filename, work
    except Exception as exc:
        shutil.rmtree(work, ignore_errors=True)
        _raise_export_failure(exc)


def cancel_export(db: Session, *, job: DataExport, user: User) -> dict[str, Any]:
    if job.requested_by_user_id != user.id:
        raise ExportForbiddenError("This export belongs to another user.")
    if job.status in {"cancelled", "expired"}:
        return _job_out(job)
    job.cancelled_at = utcnow()
    job.status = "cancelled"
    job.failure_code = "cancelled"
    job.failure_message = "The export was cancelled by the requester."
    try:
        _artifact_path(job.export_id).unlink()
    except OSError:
        pass
    if job.scope == "workspace" and job.workspace_id is not None:
        record_audit_event(
            db,
            action="export.cancelled",
            workspace_id=job.workspace_id,
            actor_user_id=user.id,
            entity_type="data_export",
            entity_id=job.id,
            metadata={"export_id": job.export_id},
        )
    else:
        record_user_event(
            db,
            event_type="account.export_cancelled",
            user_id=user.id,
            reason="user cancelled an account export",
            metadata={"export_id": job.export_id},
        )
    db.commit()
    db.refresh(job)
    return _job_out(job)


def cleanup_exports(
    db: Session,
    *,
    execute: bool = False,
    operator_label: str | None = None,
) -> dict[str, Any]:
    now = utcnow()
    stale_before = now - datetime.timedelta(
        minutes=max(1, settings.EXPORT_STALE_PROCESSING_MINUTES)
    )
    workspace_holds = db.query(DataHold.workspace_id).filter(
        DataHold.status == "active", DataHold.workspace_id.is_not(None)
    )
    account_holds = db.query(DataHold.target_user_id).filter(
        DataHold.status == "active", DataHold.target_user_id.is_not(None)
    )
    expired = (
        db.query(DataExport)
        .filter(
            (
                (DataExport.expires_at.is_not(None) & (DataExport.expires_at <= now))
                | (
                    (DataExport.status == "processing")
                    & (DataExport.created_at <= stale_before)
                )
            ),
            (DataExport.workspace_id.is_(None))
            | (~DataExport.workspace_id.in_(workspace_holds)),
            (DataExport.account_user_id.is_(None))
            | (~DataExport.account_user_id.in_(account_holds)),
        )
        .all()
    )
    result = []
    for job in expired:
        result.append(
            {
                "export_id": job.export_id,
                "scope": job.scope,
                "status": job.status,
                "action": "expire" if execute else "would_expire",
            }
        )
        if not execute:
            continue
        job.status = "failed" if job.status == "processing" else "expired"
        job.failure_code = "stale_processing" if job.status == "failed" else "expired"
        job.failure_message = (
            "Export processing did not complete."
            if job.status == "failed"
            else "The export artifact has expired."
        )
        job.completed_at = now if job.status == "failed" else job.completed_at
        try:
            _artifact_path(job.export_id).unlink()
        except OSError:
            pass
    if execute:
        cleanup_export_workdirs()
        record_platform_security_event(
            db,
            event_type="export.cleanup_completed",
            actor_type="operator",
            operator_label=operator_label or "export-cleanup",
            reason="expired or stale export artifacts cleaned",
            metadata={"count": len(result)},
        )
        db.commit()
    return {"mode": "execute" if execute else "dry_run", "candidates": result}


def delete_export_artifacts_for_workspace(db: Session, workspace_id: int) -> int:
    jobs = db.query(DataExport).filter(DataExport.workspace_id == workspace_id).all()
    count = 0
    for job in jobs:
        try:
            _artifact_path(job.export_id).unlink()
            count += 1
        except OSError:
            pass
        job.status = "cancelled"
        job.failure_code = "workspace_deleted"
        job.failure_message = "The workspace was deleted."
    db.flush()
    return count


def delete_export_artifacts_for_account(db: Session, user_id: int) -> int:
    jobs = db.query(DataExport).filter(DataExport.account_user_id == user_id).all()
    count = 0
    for job in jobs:
        try:
            _artifact_path(job.export_id).unlink()
            count += 1
        except OSError:
            pass
        job.status = "cancelled"
        job.failure_code = "account_deleted"
        job.failure_message = "The account was deleted."
    db.flush()
    return count


def export_status_summary() -> dict[str, Any]:
    return {
        "encryption": export_encryption_status(),
        "artifact_ttl_hours": int(settings.EXPORT_ARTIFACT_TTL_HOURS),
        "format_version": FORMAT_VERSION,
    }
