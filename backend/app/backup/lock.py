"""Cross-process backup exclusion."""

from __future__ import annotations

import contextlib
import datetime
import json
import os
import shutil
import socket
import tempfile
import uuid
from pathlib import Path
from typing import Iterator

from sqlalchemy.engine import make_url

from backend.app.backup.errors import BackupConfigurationError, BackupLockError
from backend.app.config import settings


LOCK_NAME = "bd_copilot_backup"


def backup_work_dir() -> Path:
    configured = (settings.BACKUP_WORK_DIR or "").strip()
    if configured:
        path = Path(configured).expanduser().resolve()
    else:
        path = Path(tempfile.gettempdir()) / "bd_copilot_backups"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def cleanup_stale_work_files(*, older_than_seconds: int = 86400) -> int:
    """Remove stale temporary files; only callers holding the backup lock do this."""
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(
        seconds=max(60, older_than_seconds)
    )
    removed = 0
    for path in backup_work_dir().glob("bdcb-*"):
        try:
            modified = datetime.datetime.fromtimestamp(
                path.stat().st_mtime, tz=datetime.timezone.utc
            )
            if modified < cutoff:
                if path.is_dir():
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    path.unlink()
                removed += 1
        except OSError:
            continue
    return removed


def _postgres_url(database_url: str) -> str:
    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        raise BackupConfigurationError(
            "PostgreSQL advisory backup locking requires a PostgreSQL database."
        )
    return url.render_as_string(hide_password=False).replace(
        "postgresql+psycopg://", "postgresql://"
    )


@contextlib.contextmanager
def _postgres_lock(database_url: str) -> Iterator[None]:
    import psycopg

    try:
        connection = psycopg.connect(
            _postgres_url(database_url),
            autocommit=True,
            connect_timeout=max(1, settings.DATABASE_CONNECT_TIMEOUT_SECONDS),
        )
    except Exception as exc:
        raise BackupConfigurationError(
            "Unable to connect to PostgreSQL to acquire the backup lock."
        ) from exc
    try:
        acquired = connection.execute(
            "SELECT pg_try_advisory_lock(hashtext(%s))", (LOCK_NAME,)
        ).fetchone()
        if not acquired or not acquired[0]:
            raise BackupLockError("Another backup job is already running.")
        try:
            yield
        finally:
            connection.execute(
                "SELECT pg_advisory_unlock(hashtext(%s))", (LOCK_NAME,)
            )
    finally:
        connection.close()


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _lock_is_stale(payload: dict, path: Path) -> bool:
    try:
        created = datetime.datetime.fromisoformat(
            str(payload.get("created_at", "")).replace("Z", "+00:00")
        )
    except ValueError:
        created = datetime.datetime.fromtimestamp(
            path.stat().st_mtime, tz=datetime.timezone.utc
        )
    if created.tzinfo is None:
        created = created.replace(tzinfo=datetime.timezone.utc)
    age = (
        datetime.datetime.now(datetime.timezone.utc) - created
    ).total_seconds()
    if age > max(60, settings.BACKUP_LOCK_STALE_SECONDS):
        return True
    if payload.get("hostname") == socket.gethostname():
        return not _pid_is_alive(int(payload.get("pid", 0) or 0))
    return False


@contextlib.contextmanager
def _filesystem_lock() -> Iterator[None]:
    lock_path = backup_work_dir() / "backup.lock"
    token = uuid.uuid4().hex
    payload = {
        "token": token,
        "pid": os.getpid(),
        "hostname": socket.gethostname(),
        "created_at": datetime.datetime.now(datetime.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
    }
    for attempt in range(2):
        try:
            descriptor = os.open(
                str(lock_path),
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
            break
        except FileExistsError:
            existing = {}
            try:
                existing = json.loads(lock_path.read_text("utf-8"))
            except (OSError, ValueError):
                existing = {}
            if attempt == 0 and _lock_is_stale(existing, lock_path):
                try:
                    lock_path.unlink()
                except OSError:
                    pass
                continue
            raise BackupLockError("Another backup job is already running.")
    else:
        raise BackupLockError("Another backup job is already running.")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, sort_keys=True))
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        yield
    finally:
        try:
            current = json.loads(lock_path.read_text("utf-8"))
            if current.get("token") == token:
                lock_path.unlink()
        except (OSError, ValueError):
            pass


@contextlib.contextmanager
def backup_lock(database_url: str | None = None) -> Iterator[None]:
    resolved_url = database_url or settings.DATABASE_URL
    url = make_url(resolved_url)
    if url.get_backend_name() == "postgresql":
        with _postgres_lock(resolved_url):
            yield
        return
    if url.get_backend_name() == "sqlite":
        with _filesystem_lock():
            yield
        return
    raise BackupConfigurationError("Unsupported database for backup locking.")
