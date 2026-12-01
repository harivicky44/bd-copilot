"""Transactionally consistent SQLite/PostgreSQL snapshots and restore checks."""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import subprocess
import sys
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.pool import NullPool

from backend.app.backup.errors import (
    BackupConfigurationError,
    BackupRestoreError,
    BackupValidationError,
    BackupVerificationError,
)
from backend.app.config import settings
from backend.app.database import (
    assert_database_url_is_safe,
    resolve_sqlite_database_path,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
LEGACY_ORIGINAL_DATABASE = (PROJECT_ROOT / "bd_copilot.db").resolve()
ESSENTIAL_TABLES = (
    "alembic_version",
    "users",
    "workspaces",
    "workspace_memberships",
    "companies",
    "leads",
    "opportunities",
    "activities",
    "tasks",
    "audit_events",
    "platform_security_events",
    "email_outbox",
)


@dataclass
class DatabaseSnapshot:
    path: Path
    dialect: str
    database_version: str
    alembic_head: str
    pg_tool_version: str = ""
    verification: dict[str, Any] = field(default_factory=dict)


def parsed_database_url(database_url: str | None = None) -> URL:
    return make_url(database_url or settings.DATABASE_URL)


def sqlite_path_from_url(database_url: str | None = None) -> Path:
    resolved_url = database_url or settings.DATABASE_URL
    url = parsed_database_url(resolved_url)
    if url.get_backend_name() != "sqlite":
        raise BackupConfigurationError("The database URL is not SQLite.")
    try:
        assert_database_url_is_safe(resolved_url)
    except RuntimeError as exc:
        raise BackupConfigurationError(str(exc)) from exc
    path = resolve_sqlite_database_path(url.database or "")
    if path is None:
        raise BackupConfigurationError(
            "SQLite in-memory databases cannot be backed up by this workflow."
        )
    return path


def guard_protected_database_path(path: Path) -> None:
    resolved = Path(path).expanduser().resolve()
    if resolved == LEGACY_ORIGINAL_DATABASE:
        raise BackupConfigurationError(
            "The original demo bd_copilot.db is immutable and cannot be used as "
            "a backup source or restore target. Use a disposable copy."
        )


def _sqlite_readonly_uri(path: Path) -> str:
    encoded = urllib.parse.quote(path.as_posix(), safe="/:")
    return f"file:{encoded}?mode=ro"


def _sqlite_metadata(connection: sqlite3.Connection) -> tuple[str, str, dict]:
    try:
        head = connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone()
    except sqlite3.DatabaseError as exc:
        raise BackupVerificationError(
            "The SQLite database does not contain a readable Alembic revision."
        ) from exc
    if head is None or not head[0]:
        raise BackupVerificationError("The SQLite database has no Alembic revision.")
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    missing = sorted(set(ESSENTIAL_TABLES) - tables)
    if missing:
        raise BackupVerificationError(
            "The SQLite database is missing essential tables: "
            + ", ".join(missing)
        )
    return str(head[0]), f"SQLite {sqlite3.sqlite_version}", {"tables": sorted(tables)}


def verify_sqlite_database(path: Path, *, expected_head: str | None = None) -> dict:
    database_path = Path(path).resolve()
    if not database_path.exists():
        raise BackupVerificationError("The SQLite snapshot is missing.")
    connection = sqlite3.connect(f"file:{urllib.parse.quote(database_path.as_posix(), safe='/')}?mode=ro", uri=True)
    try:
        connection.execute("PRAGMA query_only=ON")
        integrity = connection.execute("PRAGMA integrity_check").fetchall()
        integrity_values = [row[0] for row in integrity]
        if integrity_values != ["ok"]:
            raise BackupVerificationError(
                "The SQLite snapshot failed PRAGMA integrity_check."
            )
        foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
        if foreign_keys:
            raise BackupVerificationError(
                "The SQLite snapshot failed PRAGMA foreign_key_check."
            )
        head, version, metadata = _sqlite_metadata(connection)
        if expected_head is not None and head != expected_head:
            raise BackupVerificationError(
                "The SQLite snapshot Alembic revision does not match the manifest."
            )
    finally:
        connection.close()
    return {
        "integrity_check": "ok",
        "foreign_key_check": "ok",
        "alembic_head": head,
        "database_version": version,
        "essential_tables": list(ESSENTIAL_TABLES),
        "table_count": len(metadata["tables"]),
    }


def _sqlite_snapshot(destination: Path, database_url: str | None = None) -> DatabaseSnapshot:
    source_path = sqlite_path_from_url(database_url)
    guard_protected_database_path(source_path)
    if not source_path.exists():
        raise BackupConfigurationError("The configured SQLite database file is missing.")
    try:
        source = sqlite3.connect(
            _sqlite_readonly_uri(source_path),
            uri=True,
            timeout=max(1.0, settings.SQLITE_BUSY_TIMEOUT_MS / 1000),
        )
    except sqlite3.Error as exc:
        raise BackupConfigurationError(
            "Unable to open the SQLite database read-only for a consistent snapshot."
        ) from exc
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(
        str(destination),
        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        0o600,
    )
    os.close(descriptor)
    try:
        target = sqlite3.connect(str(destination))
        try:
            source.execute("PRAGMA query_only=ON")
            source.backup(target)
            target.commit()
        finally:
            target.close()
        os.chmod(destination, 0o600)
        head, version, _ = _sqlite_metadata(source)
    finally:
        source.close()
    verification = verify_sqlite_database(destination, expected_head=head)
    return DatabaseSnapshot(
        path=destination,
        dialect="sqlite",
        database_version=version,
        alembic_head=head,
        verification=verification,
    )


def _find_pg_tool(name: str) -> Path:
    configured = {
        "pg_dump": settings.BACKUP_PG_DUMP_PATH,
        "pg_restore": settings.BACKUP_PG_RESTORE_PATH,
    }.get(name, "")
    candidates: list[Path] = []
    if configured.strip():
        candidates.append(Path(configured.strip()).expanduser())
    found = shutil.which(name)
    if found:
        candidates.append(Path(found))
    try:
        import pgserver

        candidates.append(
            Path(pgserver.__file__).resolve().parent / "pginstall" / "bin" / (
                f"{name}.exe" if sys.platform == "win32" else name
            )
        )
    except Exception:
        pass
    if sys.platform == "win32":
        candidates.extend(Path("C:/Program Files/PostgreSQL").glob(f"*/bin/{name}.exe"))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise BackupConfigurationError(
        f"The PostgreSQL {name} utility was not found. Install PostgreSQL client "
        "tools or set the documented BACKUP_PG_* path."
    )


def pg_tool_version(name: str) -> str:
    tool = _find_pg_tool(name)
    try:
        result = subprocess.run(
            [str(tool), "--version"],
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return (result.stdout or result.stderr or "").strip()[:160]


def _parse_pg_tool_major(tool_version: str, tool_name: str) -> int:
    match = re.search(r"\(PostgreSQL\)\s+(\d+)(?:\.\d+)?", tool_version or "")
    if not match:
        raise BackupConfigurationError(
            f"Unable to determine the {tool_name} major version from its "
            "--version output. Install a supported PostgreSQL client and verify "
            f"`{tool_name} --version`."
        )
    return int(match.group(1))


def _parse_pg_server_major(server_version: str) -> int:
    match = re.match(r"\s*(?:PostgreSQL\s+)?(\d+)(?:\.\d+)?", server_version or "")
    if not match:
        raise BackupConfigurationError(
            "Unable to determine the PostgreSQL server major version. Verify the "
            "database connection and server version."
        )
    return int(match.group(1))


def validate_pg_dump_compatibility(
    *, server_version: str, dump_tool_version: str
) -> None:
    server_major = _parse_pg_server_major(server_version)
    dump_major = _parse_pg_tool_major(dump_tool_version, "pg_dump")
    if dump_major != server_major:
        raise BackupConfigurationError(
            f"pg_dump major version {dump_major} does not match the PostgreSQL "
            f"server major version {server_major}. Install matching PostgreSQL "
            "client tools before creating a backup."
        )


def validate_pg_restore_compatibility(
    *,
    dump_tool_version: str,
    restore_tool_version: str,
    target_server_version: str,
) -> None:
    dump_major = _parse_pg_tool_major(dump_tool_version, "pg_dump archive")
    restore_major = _parse_pg_tool_major(restore_tool_version, "pg_restore")
    target_major = _parse_pg_server_major(target_server_version)
    if target_major < dump_major:
        raise BackupRestoreError(
            f"The PostgreSQL target major version {target_major} is older than "
            f"the archive dump major version {dump_major}. Restore into a "
            "matching or newer PostgreSQL server."
        )
    if restore_major != target_major:
        raise BackupConfigurationError(
            f"pg_restore major version {restore_major} does not match the "
            f"PostgreSQL target major version {target_major}. Install matching "
            "PostgreSQL client tools before restoring."
        )


def postgres_server_major(database_url: str) -> int:
    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        raise BackupConfigurationError("The restore target is not PostgreSQL.")
    engine = create_engine(
        url,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": max(1, settings.DATABASE_CONNECT_TIMEOUT_SECONDS)
        },
    )
    try:
        with engine.connect() as connection:
            version = connection.execute(text("SHOW server_version")).scalar_one()
    except Exception as exc:
        raise BackupConfigurationError(
            "Unable to determine the PostgreSQL target server version."
        ) from exc
    finally:
        engine.dispose()
    return _parse_pg_server_major(str(version))


def validate_postgres_restore_compatibility(
    target_url: str, *, dump_tool_version: str
) -> None:
    validate_pg_restore_compatibility(
        dump_tool_version=dump_tool_version,
        restore_tool_version=pg_tool_version("pg_restore"),
        target_server_version=str(postgres_server_major(target_url)),
    )


def _pg_connection_args(url: URL) -> tuple[list[str], dict[str, str]]:
    if url.get_backend_name() != "postgresql":
        raise BackupConfigurationError("The database URL is not PostgreSQL.")
    host = url.host or ""
    port = url.port or 5432
    user = url.username or ""
    database = url.database or ""
    if not database:
        raise BackupConfigurationError("The PostgreSQL URL has no database name.")
    args = ["-p", str(port), "-d", database]
    if host:
        args.extend(["-h", host])
    if user:
        args.extend(["-U", user])
    env = os.environ.copy()
    if url.password:
        env["PGPASSWORD"] = str(url.password)
    query = dict(url.query)
    if query.get("sslmode"):
        env["PGSSLMODE"] = str(query["sslmode"])
    if query.get("sslrootcert"):
        env["PGSSLROOTCERT"] = str(query["sslrootcert"])
    env["PGCONNECT_TIMEOUT"] = str(max(1, settings.DATABASE_CONNECT_TIMEOUT_SECONDS))
    env["PGAPPNAME"] = "bd_copilot_backup"
    return args, env


def _safe_pg_error(stderr: str) -> str:
    cleaned = re.sub(r"(?i)password[=:]\s*\S+", "password=<redacted>", stderr or "")
    cleaned = re.sub(r"://[^@\s]+@", "://<redacted>@", cleaned)
    cleaned = cleaned.strip().replace("\r", " ").replace("\n", " ")
    return cleaned[:400] or "no diagnostic output"


def _source_server_info(url: URL) -> tuple[str, str]:
    engine = create_engine(
        url,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": max(1, settings.DATABASE_CONNECT_TIMEOUT_SECONDS)
        },
    )
    try:
        with engine.connect() as connection:
            version = connection.execute(text("SHOW server_version")).scalar_one()
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
            if not revision:
                raise BackupVerificationError(
                    "The PostgreSQL database has no Alembic revision."
                )
            tables = set(inspect(connection).get_table_names())
            missing = sorted(set(ESSENTIAL_TABLES) - tables)
            if missing:
                raise BackupVerificationError(
                    "The PostgreSQL database is missing essential tables: "
                    + ", ".join(missing)
                )
            return str(version), str(revision)
    finally:
        engine.dispose()


def _postgres_snapshot(destination: Path, database_url: str | None = None) -> DatabaseSnapshot:
    url = parsed_database_url(database_url)
    if url.get_backend_name() != "postgresql":
        raise BackupConfigurationError("The configured database is not PostgreSQL.")
    dump_tool = _find_pg_tool("pg_dump")
    client_version = pg_tool_version("pg_dump")
    server_version, head = _source_server_info(url)
    validate_pg_dump_compatibility(
        server_version=server_version,
        dump_tool_version=client_version,
    )
    args, env = _pg_connection_args(url)
    command = [
        str(dump_tool),
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        "--file",
        str(destination),
        *args,
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=max(1, settings.BACKUP_PG_TIMEOUT_SECONDS),
            shell=False,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise BackupRestoreError("The PostgreSQL backup timed out.") from exc
    except OSError as exc:
        raise BackupConfigurationError(
            "Unable to execute the PostgreSQL backup utility."
        ) from exc
    if result.returncode != 0:
        raise BackupRestoreError(
            "PostgreSQL backup failed: " + _safe_pg_error(result.stderr)
        )
    if not destination.exists() or destination.stat().st_size <= 0:
        raise BackupRestoreError("PostgreSQL produced an empty backup artifact.")
    os.chmod(destination, 0o600)
    verification = verify_postgres_archive(destination)
    return DatabaseSnapshot(
        path=destination,
        dialect="postgresql",
        database_version=f"PostgreSQL {server_version}",
        alembic_head=head,
        pg_tool_version=client_version,
        verification=verification,
    )


def verify_postgres_archive(path: Path) -> dict:
    if not Path(path).exists() or Path(path).stat().st_size <= 0:
        raise BackupVerificationError("The PostgreSQL archive is missing or empty.")
    tool = _find_pg_tool("pg_restore")
    try:
        result = subprocess.run(
            [str(tool), "--list", str(path)],
            capture_output=True,
            text=True,
            timeout=max(1, settings.BACKUP_PG_TIMEOUT_SECONDS),
            shell=False,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise BackupVerificationError(
            "Unable to inspect the PostgreSQL archive."
        ) from exc
    if result.returncode != 0:
        raise BackupVerificationError(
            "The PostgreSQL archive failed pg_restore --list inspection."
        )
    listing = result.stdout or ""
    for table in ESSENTIAL_TABLES:
        if table not in listing:
            raise BackupVerificationError(
                "The PostgreSQL archive is missing an essential table."
            )
    return {
        "archive_listing": "ok",
        "essential_tables": list(ESSENTIAL_TABLES),
    }


def create_snapshot(
    destination: Path,
    database_url: str | None = None,
) -> DatabaseSnapshot:
    url = parsed_database_url(database_url)
    if url.get_backend_name() == "sqlite":
        return _sqlite_snapshot(Path(destination), database_url)
    if url.get_backend_name() == "postgresql":
        return _postgres_snapshot(Path(destination), database_url)
    raise BackupConfigurationError("Unsupported database dialect for backup.")


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def verify_postgres_database(
    database_url: str,
    *,
    expected_head: str | None = None,
) -> dict:
    url = make_url(database_url)
    engine = create_engine(
        url,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": max(1, settings.DATABASE_CONNECT_TIMEOUT_SECONDS)
        },
    )
    foreign_key_orphans = 0
    foreign_key_count = 0
    try:
        with engine.connect() as connection:
            version = connection.execute(text("SHOW server_version")).scalar_one()
            own_revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
            revision_count = connection.execute(
                text("SELECT COUNT(*) FROM alembic_version")
            ).scalar_one()
            if revision_count != 1 or not own_revision:
                raise BackupVerificationError(
                    "The restored PostgreSQL database has an invalid Alembic state."
                )
            if expected_head is not None and str(own_revision) != expected_head:
                raise BackupVerificationError(
                    "The restored PostgreSQL Alembic revision does not match the manifest."
                )
            tables = set(inspect(connection).get_table_names())
            missing = sorted(set(ESSENTIAL_TABLES) - tables)
            if missing:
                raise BackupVerificationError(
                    "The restored PostgreSQL database is missing essential tables: "
                    + ", ".join(missing)
                )
            fk_rows = connection.execute(
                text(
                    """
                    SELECT n.nspname, child.relname, parent.relname,
                           con.conname, con.conkey, con.confkey, con.convalidated
                    FROM pg_constraint con
                    JOIN pg_class child ON child.oid = con.conrelid
                    JOIN pg_class parent ON parent.oid = con.confrelid
                    JOIN pg_namespace n ON n.oid = con.connamespace
                    WHERE con.contype = 'f' AND n.nspname = 'public'
                    """
                )
            ).fetchall()
            if not fk_rows:
                raise BackupVerificationError(
                    "The restored PostgreSQL database has no foreign-key constraints."
                )
            for row in fk_rows:
                if not row[6]:
                    raise BackupVerificationError(
                        "The restored PostgreSQL database has an unvalidated "
                        "foreign-key constraint."
                    )
                foreign_key_count += 1
            # Re-read catalog column names with an explicit, ordinality-aware query.
            fk_details = connection.execute(
                text(
                    """
                    SELECT con.conname,
                           child.relname AS child_table,
                           parent.relname AS parent_table,
                           a.attname AS child_column,
                           pa.attname AS parent_column
                    FROM pg_constraint con
                    JOIN pg_class child ON child.oid = con.conrelid
                    JOIN pg_class parent ON parent.oid = con.confrelid
                    JOIN pg_namespace n ON n.oid = con.connamespace
                    JOIN unnest(con.conkey) WITH ORDINALITY AS ck(attnum, ord)
                      ON TRUE
                    JOIN unnest(con.confkey) WITH ORDINALITY AS pk(attnum, ord)
                      ON pk.ord = ck.ord
                    JOIN pg_attribute a ON a.attrelid = child.oid AND a.attnum = ck.attnum
                    JOIN pg_attribute pa ON pa.attrelid = parent.oid AND pa.attnum = pk.attnum
                    WHERE con.contype = 'f' AND n.nspname = 'public'
                    ORDER BY child.relname, con.conname, ck.ord
                    """
                )
            ).fetchall()
            grouped: dict[tuple[str, str, str], list[tuple[str, str]]] = {}
            for conname, child_table, parent_table, child_column, parent_column in fk_details:
                grouped.setdefault((child_table, parent_table, conname), []).append(
                    (child_column, parent_column)
                )
            for (child_table, parent_table, _conname), pairs in grouped.items():
                join = " AND ".join(
                    f"child.{_quote_identifier(child_col)} = parent.{_quote_identifier(parent_col)}"
                    for child_col, parent_col in pairs
                )
                nonnull = " AND ".join(
                    f"child.{_quote_identifier(child_col)} IS NOT NULL"
                    for child_col, _ in pairs
                )
                parent_null = " AND ".join(
                    f"parent.{_quote_identifier(parent_col)} IS NULL"
                    for _, parent_col in pairs
                )
                query = (
                    f"SELECT COUNT(*) FROM {_quote_identifier(child_table)} child "
                    f"LEFT JOIN {_quote_identifier(parent_table)} parent ON {join} "
                    f"WHERE {nonnull} AND {parent_null}"
                )
                foreign_key_orphans += int(
                    connection.execute(text(query)).scalar_one()
                )
            if foreign_key_orphans:
                raise BackupVerificationError(
                    "The restored PostgreSQL database has orphaned foreign-key rows."
                )
            return {
                "alembic_head": str(own_revision),
                "database_version": f"PostgreSQL {version}",
                "essential_tables": list(ESSENTIAL_TABLES),
                "table_count": len(tables),
                "foreign_key_count": foreign_key_count,
                "foreign_key_orphans": 0,
            }
    finally:
        engine.dispose()


def postgres_database_is_empty(database_url: str) -> bool:
    url = make_url(database_url)
    engine = create_engine(
        url,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": max(1, settings.DATABASE_CONNECT_TIMEOUT_SECONDS)
        },
    )
    try:
        with engine.connect() as connection:
            inspector = inspect(connection)
            tables = {
                f"public.{name}" for name in inspector.get_table_names(schema="public")
            }
            for schema in inspector.get_schema_names():
                if schema.startswith("pg_") or schema == "information_schema":
                    continue
                if schema == "public":
                    continue
                tables.update(
                    f"{schema}.{name}"
                    for name in inspector.get_table_names(schema=schema)
                )
            return not tables
    finally:
        engine.dispose()


def _database_name(url: URL) -> str:
    return str(url.database or "")


def guard_restore_target(
    target_url: str,
    *,
    source_url: str | None = None,
    confirm_target: str,
    require_disposable_name: bool = False,
) -> str:
    target = make_url(target_url)
    if target.get_backend_name() != "postgresql":
        raise BackupValidationError("The restore target must be a PostgreSQL database.")
    target_name = _database_name(target)
    if confirm_target != target_name:
        raise BackupValidationError(
            "Restore confirmation must exactly match the target database name."
        )
    source = make_url(source_url or settings.DATABASE_URL)
    source_name = _database_name(source)
    source_host = (source.host or "").lower()
    if (
        target_name == source_name
        and (target.host or "").lower() == source_host
        and (target.port or 5432) == (source.port or 5432)
    ):
        raise BackupValidationError(
            "The restore target must not be the currently configured database."
        )
    if require_disposable_name:
        lowered = target_name.lower()
        if not any(token in lowered for token in settings.backup_verify_name_tokens):
            raise BackupValidationError(
                "Restore verification requires a disposable target database name "
                "containing one of: "
                + ", ".join(settings.backup_verify_name_tokens)
            )
    return target_name


def restore_postgres_archive(archive: Path, target_url: str) -> None:
    target = make_url(target_url)
    if not postgres_database_is_empty(target_url):
        raise BackupRestoreError(
            "The PostgreSQL restore target is not empty. Restore into a new "
            "isolated database and perform a controlled cutover."
        )
    tool = _find_pg_tool("pg_restore")
    args, env = _pg_connection_args(target)
    command = [
        str(tool),
        "--no-owner",
        "--no-privileges",
        "--exit-on-error",
        "--single-transaction",
        *args,
        str(archive),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=max(1, settings.BACKUP_PG_TIMEOUT_SECONDS),
            shell=False,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise BackupRestoreError("The PostgreSQL restore timed out.") from exc
    except OSError as exc:
        raise BackupRestoreError(
            "Unable to execute the PostgreSQL restore utility."
        ) from exc
    if result.returncode != 0:
        raise BackupRestoreError(
            "PostgreSQL restore failed: " + _safe_pg_error(result.stderr)
        )


def restore_sqlite_snapshot(source: Path, target_path: Path) -> None:
    resolved = Path(target_path).expanduser().resolve()
    guard_protected_database_path(resolved)
    if resolved.exists():
        raise BackupRestoreError(
            "The SQLite restore target already exists; refusing to overwrite it."
        )
    resolved.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(str(resolved), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as output:
            with Path(source).open("rb") as input_handle:
                shutil.copyfileobj(input_handle, output, length=1024 * 1024)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(resolved, 0o600)
        verify_sqlite_database(resolved)
    except Exception:
        try:
            resolved.unlink()
        except OSError:
            pass
        raise


def drop_postgres_database(database_url: str, database_name: str) -> None:
    import psycopg
    from psycopg import sql

    url = make_url(database_url)
    if database_name != _database_name(url):
        raise BackupValidationError(
            "The database name does not match the maintenance connection target."
        )
    configured_source_name = _database_name(make_url(settings.DATABASE_URL))
    if database_name == configured_source_name:
        raise BackupValidationError("Refusing to drop the configured source database.")
    lowered = database_name.lower()
    if not any(token in lowered for token in settings.backup_verify_name_tokens):
        raise BackupValidationError("Refusing to drop a non-disposable database name.")
    maintenance = url.set(database="postgres")
    psycopg_url = maintenance.render_as_string(hide_password=False).replace(
        "postgresql+psycopg://", "postgresql://"
    )
    with psycopg.connect(psycopg_url, autocommit=True) as connection:
        connection.execute(
            sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database_name))
        )
