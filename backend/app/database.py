"""Database engine, session and SQLite operational configuration.

The application uses one process-wide engine. PostgreSQL is the supported
multi-worker production database; SQLite remains supported for local
development and controlled single-server use with one worker.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import declarative_base, sessionmaker

from backend.app.config import settings


# Keep this in lock-step with Alembic. The application refuses to start if the
# database is at another revision, rather than silently serving a mismatched
# schema.
ALEMBIC_HEAD = "0019"


def _sqlite_is_memory(database_url: str) -> bool:
    return ":memory:" in database_url or "mode=memory" in database_url


def _legacy_original_database_path() -> Path:
    return (Path(__file__).resolve().parents[2] / "bd_copilot.db").resolve()


def _normalized_sqlite_path(database: str) -> Path | None:
    """Resolve SQLAlchemy's SQLite database value, including URI forms."""
    raw = str(database or "").strip()
    if not raw or raw == ":memory:":
        return None
    if raw.lower().startswith("file:"):
        parsed = urlsplit(raw)
        if parsed.netloc and parsed.netloc.lower() not in {"", "localhost"}:
            return None
        raw = unquote(parsed.path or "")
        if os.name == "nt" and re.match(r"^/[A-Za-z]:/", raw):
            raw = raw[1:]
    raw = unquote(raw.split("?", 1)[0])
    if not raw or raw in {":memory:"}:
        return None
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return path.resolve()


def resolve_sqlite_database_path(database: str) -> Path | None:
    return _normalized_sqlite_path(database)


def is_protected_database_url(database_url: str) -> bool:
    """Return True when a URL resolves to the immutable legacy database."""
    if not database_url.startswith("sqlite") or _sqlite_is_memory(database_url):
        return False
    try:
        database = make_url(database_url).database
    except Exception:
        return False
    path = _normalized_sqlite_path(database)
    return path is not None and path == _legacy_original_database_path()


def _is_legacy_original_database(database_url: str) -> bool:
    return is_protected_database_url(database_url)


def assert_database_url_is_safe(database_url: str) -> None:
    if is_protected_database_url(database_url):
        raise RuntimeError(
            "The original bd_copilot.db is immutable and must not be opened "
            "by the application. Use a disposable migrated copy."
        )


def _engine_options(database_url: str) -> tuple[dict, dict]:
    """Return DBAPI connect arguments and SQLAlchemy engine options."""
    if database_url.startswith("sqlite"):
        connect_args = {
            "check_same_thread": False,
            "timeout": max(0.0, settings.SQLITE_BUSY_TIMEOUT_MS / 1000),
        }
        return connect_args, {"pool_pre_ping": True}
    return (
        {
            "connect_timeout": max(1, settings.DATABASE_CONNECT_TIMEOUT_SECONDS),
        },
        {
            "pool_pre_ping": True,
            "pool_size": max(1, settings.DATABASE_POOL_SIZE),
            "max_overflow": max(0, settings.DATABASE_MAX_OVERFLOW),
            "pool_timeout": max(1, settings.DATABASE_POOL_TIMEOUT_SECONDS),
            "pool_recycle": max(1, settings.DATABASE_POOL_RECYCLE_SECONDS),
        },
    )


def build_engine(database_url: str):
    """Create an engine with the exact configuration used by the app.

    This helper is used by tests to verify SQLite pragmas and PostgreSQL
    configuration without creating additional application engines.
    """
    connect_args, options = _engine_options(database_url)
    engine = create_engine(
        database_url,
        connect_args=connect_args,
        echo=False,
        **options,
    )
    if database_url.startswith("sqlite"):
        bind_sqlite_pragmas(engine, database_url)
    return engine


def bind_sqlite_pragmas(engine, database_url: str) -> None:
    """Enable foreign keys, busy timeout and (for files) WAL mode."""

    @event.listens_for(engine, "connect")
    def _configure_sqlite(dbapi_connection, connection_record):
        assert_database_url_is_safe(database_url)
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute(
                f"PRAGMA busy_timeout={max(0, int(settings.SQLITE_BUSY_TIMEOUT_MS))}"
            )
            if settings.SQLITE_WAL_ENABLED and not _sqlite_is_memory(database_url):
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
        finally:
            cursor.close()


engine = build_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_database_url_for_logs() -> str:
    """Return a safe dialect/host label without credentials or query values."""
    parsed = settings.DATABASE_URL
    if parsed.startswith("sqlite"):
        return "sqlite"
    # Avoid importing urlsplit twice and never include user/password/path.
    scheme = parsed.split("://", 1)[0]
    host = parsed.split("://", 1)[1].split("/", 1)[0].split("@", 1)[-1]
    return f"{scheme}://{host}"


def dispose_engine() -> None:
    """Dispose the process-wide pool; safe to call during shutdown/tests."""
    engine.dispose()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
