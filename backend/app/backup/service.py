"""Provider-neutral backup creation, verification, restore and pruning."""

from __future__ import annotations

import datetime
import os
import secrets
import shutil
import tempfile
from pathlib import Path
from typing import Any, Optional

from backend.app.backup.crypto import (
    MANIFEST_LIMIT,
    decrypt_artifact,
    encrypt_artifact,
    load_backup_keyring,
    read_encrypted_manifest_bytes,
    sha256_file,
    write_encrypted_manifest,
)
from backend.app.backup.errors import (
    BackupConfigurationError,
    BackupRestoreError,
    BackupValidationError,
    BackupVerificationError,
)
from backend.app.backup.lock import (
    backup_lock,
    backup_work_dir,
    cleanup_stale_work_files,
)
from backend.app.backup.manifest import (
    BACKUP_CIPHER,
    BACKUP_FORMAT_VERSION,
    BACKUP_STATUS_COMPLETE,
    BackupManifest,
    utc_timestamp,
    validate_backup_id,
)
from backend.app.backup.snapshots import (
    create_snapshot,
    drop_postgres_database,
    guard_protected_database_path,
    guard_restore_target,
    postgres_database_is_empty,
    restore_postgres_archive,
    restore_sqlite_snapshot,
    validate_postgres_restore_compatibility,
    verify_postgres_archive,
    verify_postgres_database,
    verify_sqlite_database,
)
from backend.app.backup.storage import (
    BackupStorage,
    build_backup_storage,
    storage_description,
)
from backend.app.config import settings
from backend.app.database import ALEMBIC_HEAD


ARTIFACT_SUFFIX = ".bdcb"
MANIFEST_SUFFIX = ".manifest.bdc"


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _new_backup_id() -> str:
    stamp = _utcnow().strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{secrets.token_hex(4)}"


def _application_commit() -> str:
    configured = (settings.BACKUP_APPLICATION_COMMIT or "").strip()
    if configured:
        return configured[:80]
    try:
        import subprocess

        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[3],
            capture_output=True,
            text=True,
            timeout=5,
            shell=False,
            check=False,
        )
        if result.returncode == 0:
            return (result.stdout or "").strip()[:80]
    except Exception:
        pass
    return ""


def _artifact_key(backup_id: str) -> str:
    return f"{backup_id}{ARTIFACT_SUFFIX}"


def _manifest_key(backup_id: str) -> str:
    return f"{backup_id}{MANIFEST_SUFFIX}"


def _reject_target_password(target: str) -> None:
    if "://" not in target:
        return
    from sqlalchemy.engine import make_url

    try:
        url = make_url(target)
    except Exception as exc:
        raise BackupValidationError("The restore target URL is invalid.") from exc
    if url.password:
        raise BackupValidationError(
            "Do not put a database password in the restore target. Use "
            "PGPASSWORD, .pgpass or the deployment secret store."
        )


class BackupService:
    def __init__(self, storage: Optional[BackupStorage] = None):
        self.storage = storage or build_backup_storage()

    @property
    def is_off_host(self) -> bool:
        return bool(self.storage.is_off_host)

    def _read_manifest(self, backup_id: str) -> BackupManifest:
        validate_backup_id(backup_id)
        data = self.storage.read_bytes(
            _manifest_key(backup_id),
            limit=MANIFEST_LIMIT,
        )
        manifest = read_encrypted_manifest_bytes(data)
        if manifest.backup_id != backup_id:
            raise BackupVerificationError(
                "The backup manifest ID does not match its storage key."
            )
        if manifest.storage_key != _artifact_key(backup_id):
            raise BackupVerificationError(
                "The backup manifest storage key is inconsistent."
            )
        if manifest.storage_backend != self.storage.name:
            raise BackupVerificationError(
                "The backup manifest storage backend is inconsistent."
            )
        return manifest

    def list_backups(self) -> tuple[list[BackupManifest], list[dict[str, str]]]:
        manifests: list[BackupManifest] = []
        errors: list[dict[str, str]] = []
        for key in self.storage.list_keys():
            if not key.endswith(MANIFEST_SUFFIX):
                continue
            backup_id = key[: -len(MANIFEST_SUFFIX)]
            try:
                manifest = self._read_manifest(backup_id)
                self.storage.stat(_artifact_key(backup_id))
            except Exception as exc:
                errors.append(
                    {
                        "backup_id": backup_id,
                        "code": getattr(exc, "code", "backup_list_error"),
                        "message": str(exc)[:200],
                    }
                )
                continue
            manifests.append(manifest)
        manifests.sort(key=lambda item: item.created_at, reverse=True)
        return manifests, errors

    def create(
        self,
        *,
        database_url: Optional[str] = None,
        backup_id: Optional[str] = None,
        label: str = "",
        backup_type: str = "manual",
        preserved: bool = False,
    ) -> BackupManifest:
        source_url = database_url or settings.DATABASE_URL
        if backup_type not in {"manual", "scheduled", "incident"}:
            raise BackupValidationError("The backup type is invalid.")
        if len(label or "") > 120 or any(ord(char) < 32 for char in label or ""):
            raise BackupValidationError("The backup label is invalid.")
        load_backup_keyring()
        backup_id = validate_backup_id(backup_id) if backup_id else _new_backup_id()
        artifact_key = _artifact_key(backup_id)
        manifest_key = _manifest_key(backup_id)
        if self.storage.list_keys(f"{backup_id}."):
            raise BackupValidationError("That backup ID already exists.")

        with backup_lock(source_url):
            cleanup_stale_work_files(
                older_than_seconds=settings.BACKUP_LOCK_STALE_SECONDS
            )
            if self.storage.list_keys(f"{backup_id}."):
                raise BackupValidationError("That backup ID already exists.")
            work_parent = backup_work_dir()
            work_dir = Path(tempfile.mkdtemp(prefix="bdcb-job-", dir=work_parent))
            os.chmod(work_dir, 0o700)
            plaintext_path = work_dir / "snapshot.dump"
            artifact_path = work_dir / "artifact.bdcb"
            manifest_path = work_dir / "manifest.bdc"
            artifact_uploaded = False
            manifest_uploaded = False
            try:
                snapshot = create_snapshot(plaintext_path, source_url)
                crypto = encrypt_artifact(
                    plaintext_path,
                    artifact_path,
                    backup_id=backup_id,
                )
                manifest = BackupManifest(
                    backup_id=backup_id,
                    created_at=utc_timestamp(),
                    status=BACKUP_STATUS_COMPLETE,
                    database_dialect=snapshot.dialect,
                    database_version=snapshot.database_version,
                    application_version=settings.VERSION,
                    application_commit=_application_commit(),
                    alembic_head=snapshot.alembic_head,
                    backup_format_version=BACKUP_FORMAT_VERSION,
                    encryption_key_version=crypto.key_version,
                    cipher=BACKUP_CIPHER,
                    chunk_size=crypto.chunk_size,
                    chunk_count=crypto.chunk_count,
                    plaintext_size=crypto.plaintext_size,
                    encrypted_size=crypto.artifact_size,
                    checksum=crypto.artifact_sha256,
                    checksum_algorithm="sha256",
                    plaintext_sha256=crypto.plaintext_sha256,
                    storage_backend=self.storage.name,
                    storage_key=artifact_key,
                    backup_type=backup_type,
                    preserved=bool(preserved),
                    label=label.strip(),
                    pg_tool_version=snapshot.pg_tool_version,
                )
                manifest.validate()
                write_encrypted_manifest(manifest, manifest_path)
                self.storage.put_file(
                    artifact_key,
                    artifact_path,
                    metadata={
                        "bdcb-sha256": crypto.artifact_sha256,
                        "bdcb-backup-id": backup_id,
                    },
                )
                artifact_uploaded = True
                self.storage.verify(
                    artifact_key,
                    size=crypto.artifact_size,
                    sha256=crypto.artifact_sha256,
                )
                self.storage.put_bytes(
                    manifest_key,
                    manifest_path.read_bytes(),
                    metadata={
                        "bdcb-sha256": sha256_file(manifest_path),
                        "bdcb-backup-id": backup_id,
                    },
                )
                manifest_uploaded = True
                stored = self._read_manifest(backup_id)
                if stored.to_dict() != manifest.to_dict():
                    raise BackupVerificationError(
                        "The stored backup manifest does not match the created manifest."
                    )
                return manifest
            except Exception:
                if manifest_uploaded:
                    try:
                        self.storage.delete(manifest_key)
                    except Exception:
                        pass
                if artifact_uploaded:
                    try:
                        self.storage.delete(artifact_key)
                    except Exception:
                        pass
                raise
            finally:
                shutil.rmtree(work_dir, ignore_errors=True)

    def _download_artifact(self, manifest: BackupManifest, work_dir: Path) -> Path:
        artifact_path = work_dir / "artifact.bdcb"
        self.storage.get_file(manifest.storage_key, artifact_path)
        actual_size = artifact_path.stat().st_size
        if actual_size != manifest.encrypted_size:
            raise BackupVerificationError(
                "The downloaded backup artifact size does not match the manifest."
            )
        if sha256_file(artifact_path) != manifest.checksum:
            raise BackupVerificationError(
                "The downloaded backup artifact checksum does not match the manifest."
            )
        return artifact_path

    def verify(self, backup_id: str) -> dict:
        manifest = self._read_manifest(backup_id)
        work_dir = Path(tempfile.mkdtemp(prefix="bdcb-verify-", dir=backup_work_dir()))
        os.chmod(work_dir, 0o700)
        try:
            artifact_path = self._download_artifact(manifest, work_dir)
            plaintext_path = work_dir / "snapshot.dump"
            plaintext_sha, plaintext_size = decrypt_artifact(
                artifact_path,
                manifest,
                destination_path=plaintext_path,
            )
            if manifest.database_dialect == "sqlite":
                structure = verify_sqlite_database(
                    plaintext_path,
                    expected_head=manifest.alembic_head,
                )
            else:
                structure = verify_postgres_archive(plaintext_path)
            return {
                "backup_id": manifest.backup_id,
                "status": "verified",
                "storage_backend": self.storage.name,
                "remote_capable_storage": self.is_off_host,
                "off_host_verified": False,
                "checks": {
                    "artifact_size": "ok",
                    "artifact_checksum": "ok",
                    "manifest_authentication": "ok",
                    "artifact_authentication": "ok",
                    "plaintext_checksum": "ok",
                    "plaintext_size": "ok",
                    "database_structure": "ok",
                },
                "plaintext_size": plaintext_size,
                "plaintext_sha256": plaintext_sha,
                "alembic_head": manifest.alembic_head,
                "database_dialect": manifest.database_dialect,
                "structure": structure,
            }
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def _decrypt_to_work_dir(
        self,
        manifest: BackupManifest,
        work_dir: Path,
    ) -> Path:
        artifact_path = self._download_artifact(manifest, work_dir)
        plaintext_path = work_dir / "snapshot.dump"
        decrypt_artifact(artifact_path, manifest, destination_path=plaintext_path)
        return plaintext_path

    def _encryption_dependency_report(self) -> dict[str, bool]:
        report: dict[str, bool] = {
            "backup_encryption_keys": bool(
                load_backup_keyring().keys
            ),
            "session_secret": bool(settings.SECRET_KEY),
            "ai_credential_encryption": False,
            "email_encryption": False,
            "linkedin_client_configuration": settings.linkedin_oauth_configured,
        }
        try:
            from backend.app.ai.credentials import encryption_status

            report["ai_credential_encryption"] = bool(
                encryption_status().get("configured")
            )
        except Exception:
            pass
        try:
            from backend.app.email.crypto import email_encryption_status

            report["email_encryption"] = bool(
                email_encryption_status().get("configured")
            )
        except Exception:
            pass
        return report

    def _require_restorable_head(self, manifest: BackupManifest) -> None:
        if manifest.alembic_head != ALEMBIC_HEAD:
            raise BackupRestoreError(
                f"The backup Alembic head {manifest.alembic_head} does not match "
                f"the application head {ALEMBIC_HEAD}. Deploy the matching "
                "application version and perform a controlled migration."
            )

    def restore_verify(
        self,
        backup_id: str,
        *,
        verification_database_url: Optional[str] = None,
        drop_verification_database: bool = True,
    ) -> dict:
        manifest = self._read_manifest(backup_id)
        self._require_restorable_head(manifest)
        if verification_database_url:
            _reject_target_password(verification_database_url)
        work_dir = Path(tempfile.mkdtemp(prefix="bdcb-drill-", dir=backup_work_dir()))
        os.chmod(work_dir, 0o700)
        cleanup: dict[str, Any] = {"attempted": False, "dropped": False}
        try:
            plaintext_path = self._decrypt_to_work_dir(manifest, work_dir)
            if manifest.database_dialect == "sqlite":
                verification = verify_sqlite_database(
                    plaintext_path,
                    expected_head=manifest.alembic_head,
                )
                target_label = "disposable SQLite snapshot"
            else:
                if not verification_database_url:
                    raise BackupConfigurationError(
                        "PostgreSQL restore verification requires "
                        "--verification-database-url pointing at a disposable database."
                    )
                target_name = guard_restore_target(
                    verification_database_url,
                    source_url=settings.DATABASE_URL,
                    confirm_target=_database_name(verification_database_url),
                    require_disposable_name=True,
                )
                validate_postgres_restore_compatibility(
                    verification_database_url,
                    dump_tool_version=manifest.pg_tool_version,
                )
                if not postgres_database_is_empty(verification_database_url):
                    raise BackupRestoreError(
                        "The PostgreSQL verification database is not empty."
                    )
                restore_postgres_archive(plaintext_path, verification_database_url)
                verification = verify_postgres_database(
                    verification_database_url,
                    expected_head=manifest.alembic_head,
                )
                target_label = f"disposable PostgreSQL database {target_name}"
                if drop_verification_database:
                    cleanup["attempted"] = True
                    try:
                        drop_postgres_database(verification_database_url, target_name)
                        cleanup["dropped"] = True
                    except Exception as exc:
                        cleanup["error"] = str(exc)[:200]
            return {
                "backup_id": manifest.backup_id,
                "status": "restore_verified",
                "target": target_label,
                "checks": verification,
                "encryption_dependencies": self._encryption_dependency_report(),
                "cleanup": cleanup,
            }
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def restore(
        self,
        backup_id: str,
        *,
        target: str,
        confirm_target: str,
    ) -> dict:
        manifest = self._read_manifest(backup_id)
        self._require_restorable_head(manifest)
        _reject_target_password(target)
        work_dir = Path(tempfile.mkdtemp(prefix="bdcb-restore-", dir=backup_work_dir()))
        os.chmod(work_dir, 0o700)
        try:
            plaintext_path = self._decrypt_to_work_dir(manifest, work_dir)
            if manifest.database_dialect == "sqlite":
                target_path = Path(target).expanduser().resolve()
                if confirm_target != target_path.name:
                    raise BackupValidationError(
                        "Restore confirmation must exactly match the target file name."
                    )
                guard_protected_database_path(target_path)
                if target_path.exists():
                    raise BackupRestoreError(
                        "The SQLite restore target already exists; refusing to overwrite it."
                    )
                restore_sqlite_snapshot(plaintext_path, target_path)
                verification = verify_sqlite_database(
                    target_path,
                    expected_head=manifest.alembic_head,
                )
                return {
                    "backup_id": manifest.backup_id,
                    "status": "restored",
                    "target": str(target_path),
                    "checks": verification,
                }
            target_name = guard_restore_target(
                target,
                source_url=settings.DATABASE_URL,
                confirm_target=confirm_target,
            )
            validate_postgres_restore_compatibility(
                target,
                dump_tool_version=manifest.pg_tool_version,
            )
            if not postgres_database_is_empty(target):
                raise BackupRestoreError(
                    "The PostgreSQL restore target is not empty. Restore into a "
                    "new isolated database and perform a controlled cutover."
                )
            restore_postgres_archive(plaintext_path, target)
            verification = verify_postgres_database(
                target,
                expected_head=manifest.alembic_head,
            )
            return {
                "backup_id": manifest.backup_id,
                "status": "restored",
                "target": f"PostgreSQL database {target_name}",
                "checks": verification,
            }
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def prune(self, *, execute: bool = False) -> dict:
        policy_days = int(settings.BACKUP_RETENTION_DAYS)
        if policy_days <= 0:
            raise BackupConfigurationError(
                "Backup pruning is disabled. Set an owner-approved "
                "BACKUP_RETENTION_DAYS policy before enabling pruning."
            )
        minimum = max(1, int(settings.BACKUP_RETENTION_MIN_COUNT))
        cutoff = _utcnow() - datetime.timedelta(days=policy_days)
        manifests, errors = self.list_backups()
        ordered = sorted(manifests, key=lambda item: item.created_at, reverse=True)
        protected_ids = {item.backup_id for item in ordered[:minimum]}
        candidates = []
        for manifest in ordered[minimum:]:
            if manifest.backup_id in protected_ids or manifest.preserved:
                continue
            created = datetime.datetime.fromisoformat(
                manifest.created_at.replace("Z", "+00:00")
            )
            if created >= cutoff:
                continue
            candidates.append(manifest)
        deleted = []
        failures = []
        for manifest in candidates:
            if not execute:
                deleted.append(
                    {
                        "backup_id": manifest.backup_id,
                        "created_at": manifest.created_at,
                        "would_delete": True,
                    }
                )
                continue
            try:
                # Remove the completion marker first: an interrupted prune can
                # leave an orphan artifact, but never a manifest that claims a
                # deleted backup is complete.
                self.storage.delete(_manifest_key(manifest.backup_id))
                self.storage.delete(manifest.storage_key)
                deleted.append(
                    {
                        "backup_id": manifest.backup_id,
                        "created_at": manifest.created_at,
                        "deleted": True,
                    }
                )
            except Exception as exc:
                failures.append(
                    {
                        "backup_id": manifest.backup_id,
                        "code": getattr(exc, "code", "backup_prune_error"),
                        "message": str(exc)[:200],
                    }
                )
        return {
            "mode": "execute" if execute else "dry_run",
            "retention_days": policy_days,
            "minimum_protected": minimum,
            "candidates": deleted,
            "failures": failures,
            "manifest_errors": errors,
        }


def _database_name(url: str) -> str:
    from sqlalchemy.engine import make_url

    return str(make_url(url).database or "")


def backup_capability_report() -> dict:
    """Safe, non-sensitive backup capability summary for operators."""
    status = {
        "storage_backend": settings.BACKUP_STORAGE_BACKEND,
        "remote_capable_storage": settings.backup_storage_is_off_host,
        "local_only": not settings.backup_storage_is_off_host,
        "off_host_verified": False,
        "retention_configured": settings.BACKUP_RETENTION_DAYS > 0,
    }
    try:
        storage = build_backup_storage()
        status["storage"] = storage_description(storage)
    except Exception as exc:
        status["storage_error"] = str(exc)[:200]
    try:
        keyring = load_backup_keyring()
        status["encryption_configured"] = True
        status["active_key_version"] = keyring.active_version
        status["available_key_versions"] = sorted(keyring.keys)
    except Exception:
        status["encryption_configured"] = False
    return status
