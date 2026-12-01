"""Phase 5F PostgreSQL logical backup and disposable restore tests."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.pool import NullPool

from backend.app.backup.errors import (
    BackupLockError,
    BackupRestoreError,
    BackupValidationError,
)
from backend.app.backup.lock import backup_lock
from backend.app.backup.snapshots import (
    postgres_database_is_empty,
    verify_postgres_database,
)
from backend.app.backup.service import BackupService
from backend.app.config import settings
from backend.app.database import ALEMBIC_HEAD


pytestmark = pytest.mark.usefixtures("postgresql_database")


def _pg_tools() -> tuple[Path, Path]:
    try:
        import pgserver

        base = Path(pgserver.__file__).resolve().parent / "pginstall" / "bin"
        dump = base / ("pg_dump.exe" if os.name == "nt" else "pg_dump")
        restore = base / ("pg_restore.exe" if os.name == "nt" else "pg_restore")
        if dump.exists() and restore.exists():
            return dump, restore
    except Exception:
        pass
    import shutil

    dump_path = shutil.which("pg_dump")
    restore_path = shutil.which("pg_restore")
    if dump_path and restore_path:
        return Path(dump_path), Path(restore_path)
    pytest.skip("PostgreSQL client tools pg_dump/pg_restore are unavailable")


@pytest.fixture
def pg_settings(monkeypatch, tmp_path):
    dump, restore = _pg_tools()
    monkeypatch.setattr(settings, "BACKUP_STORAGE_BACKEND", "filesystem")
    monkeypatch.setattr(settings, "BACKUP_LOCAL_PATH", str(tmp_path / "backups"))
    monkeypatch.setattr(settings, "BACKUP_WORK_DIR", str(tmp_path / "work"))
    monkeypatch.setattr(settings, "BACKUP_PG_DUMP_PATH", str(dump))
    monkeypatch.setattr(settings, "BACKUP_PG_RESTORE_PATH", str(restore))
    monkeypatch.setattr(settings, "BACKUP_PG_TIMEOUT_SECONDS", 300)
    source_password = make_url(settings.DATABASE_URL).password
    if source_password:
        monkeypatch.setenv("PGPASSWORD", str(source_password))
    return tmp_path


def _maintenance_url(database_url: str) -> str:
    url = make_url(database_url).set(database="postgres")
    return url.render_as_string(hide_password=False).replace(
        "postgresql+psycopg://", "postgresql://"
    )


def _passwordless_url(database_url: str, database: str | None = None) -> str:
    url = make_url(database_url)
    return URL.create(
        drivername=url.drivername,
        username=url.username,
        password=None,
        host=url.host,
        port=url.port,
        database=database if database is not None else url.database,
        query=url.query,
    ).render_as_string(hide_password=False)


def _create_database(database_url: str, name: str) -> str:
    import psycopg
    from psycopg import sql

    with psycopg.connect(_maintenance_url(database_url), autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    target_url = _passwordless_url(database_url, name)
    assert make_url(target_url).password is None
    return target_url


def _drop_database(database_url: str, name: str) -> None:
    import psycopg
    from psycopg import sql

    with psycopg.connect(_maintenance_url(database_url), autocommit=True) as connection:
        connection.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                sql.Identifier(name)
            )
        )


def _database_exists(database_url: str, name: str) -> bool:
    import psycopg

    with psycopg.connect(_maintenance_url(database_url), autocommit=True) as connection:
        return bool(
            connection.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (name,)
            ).fetchone()
        )


def _sequence_state(database_url: str) -> tuple[int, bool]:
    engine = create_engine(database_url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            row = connection.execute(
                text("SELECT last_value, is_called FROM leads_id_seq")
            ).one()
            return int(row[0]), bool(row[1])
    finally:
        engine.dispose()


def _count(database_url: str, table: str) -> int:
    engine = create_engine(database_url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            return int(connection.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar_one())
    finally:
        engine.dispose()


def test_postgresql_backup_and_restore_preserves_schema_sequences_and_foreign_keys(
    pg_settings, monkeypatch
):
    source_url = settings.DATABASE_URL
    service = BackupService()
    source_sequence = _sequence_state(source_url)
    source_users = _count(source_url, "users")
    source_companies = _count(source_url, "companies")

    manifest = service.create(label="postgres restore test")
    assert manifest.database_dialect == "postgresql"
    assert manifest.alembic_head == ALEMBIC_HEAD
    assert "PostgreSQL" in manifest.database_version
    assert manifest.pg_tool_version
    assert service.verify(manifest.backup_id)["status"] == "verified"

    target_name = f"bdc_restore_test_{uuid.uuid4().hex[:8]}"
    target_url = _create_database(source_url, target_name)
    try:
        assert postgres_database_is_empty(target_url)
        result = service.restore(
            manifest.backup_id,
            target=target_url,
            confirm_target=target_name,
        )
        assert result["status"] == "restored"
        checks = verify_postgres_database(target_url, expected_head=ALEMBIC_HEAD)
        assert checks["foreign_key_count"] > 0
        assert checks["foreign_key_orphans"] == 0
        assert _sequence_state(target_url) == source_sequence
        assert _count(target_url, "users") == source_users
        assert _count(target_url, "companies") == source_companies
        target_engine = create_engine(target_url, poolclass=NullPool)
        try:
            with target_engine.connect() as connection:
                assert connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar_one() == ALEMBIC_HEAD
        finally:
            target_engine.dispose()
    finally:
        _drop_database(source_url, target_name)


def test_postgresql_restore_verification_uses_and_drops_disposable_database(
    pg_settings,
):
    source_url = settings.DATABASE_URL
    service = BackupService()
    manifest = service.create(label="postgres drill")
    target_name = f"bdc_verify_test_{uuid.uuid4().hex[:8]}"
    target_url = _create_database(source_url, target_name)
    try:
        report = service.restore_verify(
            manifest.backup_id,
            verification_database_url=target_url,
            drop_verification_database=True,
        )
        assert report["status"] == "restore_verified"
        assert report["checks"]["foreign_key_orphans"] == 0
        assert report["cleanup"]["dropped"] is True, report["cleanup"]
        assert not _database_exists(source_url, target_name)
    finally:
        _drop_database(source_url, target_name)


def test_postgresql_restore_safeguards_refuse_source_and_nonempty_targets(
    pg_settings,
):
    source_url = settings.DATABASE_URL
    service = BackupService()
    manifest = service.create(label="postgres safeguards")
    source_name = make_url(source_url).database

    with pytest.raises(
        BackupValidationError,
        match="must not be the currently configured database",
    ):
        service.restore(
            manifest.backup_id,
            target=_passwordless_url(source_url),
            confirm_target=source_name,
        )
    with pytest.raises(
        BackupValidationError,
        match="confirmation must exactly match",
    ):
        service.restore(
            manifest.backup_id,
            target=_passwordless_url(source_url, source_name + "_other"),
            confirm_target="wrong-name",
        )

    target_name = f"bdc_restore_existing_test_{uuid.uuid4().hex[:8]}"
    target_url = _create_database(source_url, target_name)
    try:
        import psycopg

        target_psycopg = make_url(target_url).render_as_string(
            hide_password=False
        ).replace("postgresql+psycopg://", "postgresql://")
        with psycopg.connect(target_psycopg, autocommit=True) as connection:
            connection.execute("CREATE TABLE existing_data (id INTEGER PRIMARY KEY)")
        target_hash_before = _count(target_url, "existing_data")
        with pytest.raises(BackupRestoreError, match="not empty"):
            service.restore(
                manifest.backup_id,
                target=target_url,
                confirm_target=target_name,
            )
        assert _count(target_url, "existing_data") == target_hash_before
    finally:
        _drop_database(source_url, target_name)


def test_postgresql_backup_lock_and_large_database_backup(pg_settings):
    source_url = settings.DATABASE_URL
    service = BackupService()

    with backup_lock(source_url):
        with pytest.raises(BackupLockError):
            service.create(label="overlap")

    import psycopg

    psycopg_url = source_url.replace("postgresql+psycopg://", "postgresql://")
    large_marker = "LARGE-POSTGRES-BACKUP-MARKER"
    payload = large_marker + ":" + os.urandom(3 * 1024 * 1024).hex()
    suffix = uuid.uuid4().hex[:8]
    with psycopg.connect(psycopg_url) as connection:
        user_id = connection.execute(
            "INSERT INTO users (name, email, is_active, failed_login_count) "
            "VALUES (%s, %s, TRUE, 0) RETURNING id",
            ("Large Backup User", f"large-{suffix}@example.test"),
        ).fetchone()[0]
        workspace_id = connection.execute(
            "INSERT INTO workspaces (name, slug, owner_user_id, is_demo, is_active) "
            "VALUES (%s, %s, %s, FALSE, TRUE) RETURNING id",
            ("Large Backup Workspace", f"large-{suffix}", user_id),
        ).fetchone()[0]
        company_id = connection.execute(
            "INSERT INTO companies (workspace_id, company_name, company_description) "
            "VALUES (%s, %s, %s) RETURNING id",
            (workspace_id, "Large Backup Co", payload),
        ).fetchone()[0]
        connection.commit()
    try:
        manifest = service.create(label="large postgres")
        assert manifest.plaintext_size > 3 * 1024 * 1024
        assert service.verify(manifest.backup_id)["status"] == "verified"
    finally:
        with psycopg.connect(psycopg_url) as connection:
            connection.execute("DELETE FROM companies WHERE id = %s", (company_id,))
            connection.execute("DELETE FROM workspaces WHERE id = %s", (workspace_id,))
            connection.execute("DELETE FROM users WHERE id = %s", (user_id,))
            connection.commit()
