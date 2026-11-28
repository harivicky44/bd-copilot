"""Local development launcher.

This launcher binds to localhost and opens a browser. Production must use
``run_production.py`` (or an equivalent ASGI process manager) with an explicit
``ENVIRONMENT=production`` configuration.

The checked-in ``bd_copilot.db`` is a legacy demo database without an Alembic
revision. To keep the original file untouched, the first local launch copies it
to ``bd_copilot.dev.db``, stamps the copy at the baseline revision and upgrades
the copy to the current head. Later launches reuse that copy.
"""

import os
import shutil
import sqlite3
import sys
import webbrowser
import threading
import time
from pathlib import Path


def _env_file_value(project_dir: Path, key: str) -> str:
    env_path = project_dir / ".env"
    if not env_path.exists():
        return ""
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if not stripped.startswith(f"{key}="):
                continue
            value = stripped.split("=", 1)[1].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            return value
    except OSError:
        return ""
    return ""


def _configured_environment(project_dir: Path) -> str:
    return (
        os.environ.get("ENVIRONMENT")
        or _env_file_value(project_dir, "ENVIRONMENT")
        or "development"
    ).strip().lower()


def _configured_database_url(project_dir: Path) -> str:
    return (
        os.environ.get("DATABASE_URL")
        or _env_file_value(project_dir, "DATABASE_URL")
    ).strip()


def _database_url_targets_path(database_url: str, database_path: Path) -> bool:
    """Return true when a SQLite URL points at the given local file."""
    try:
        from sqlalchemy.engine import make_url

        parsed = make_url(database_url)
        if parsed.get_backend_name() != "sqlite" or not parsed.database:
            return False
        return Path(parsed.database).expanduser().resolve() == database_path.resolve()
    except Exception:
        return False


def _sqlite_revision(database_path: Path):
    """Return an Alembic revision, '' for a legacy unversioned DB, or None."""
    if not database_path.exists():
        return None
    try:
        with sqlite3.connect(
            f"file:{database_path.as_posix()}?mode=ro", uri=True
        ) as connection:
            row = connection.execute(
                "SELECT version_num FROM alembic_version"
            ).fetchone()
            return row[0] if row else ""
    except sqlite3.DatabaseError:
        # The database exists but has no alembic_version table.
        return ""
    except OSError:
        return None


def _alembic_paths(project_dir: Path):
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config(str(project_dir / "backend" / "alembic.ini"))
    config.set_main_option(
        "script_location", str(project_dir / "backend" / "alembic")
    )
    head = ScriptDirectory.from_config(config).get_current_head()
    return config, head


def _prepare_local_database(project_dir: Path) -> None:
    """Point local development at a migrated copy without touching the demo DB.

    An explicit DATABASE_URL (environment or .env) always wins. E2E and tests
    set their own temporary database and never enter this path.
    """
    original = project_dir / "bd_copilot.db"
    working = project_dir / "bd_copilot.dev.db"
    configured_url = _configured_database_url(project_dir)
    if configured_url and not _database_url_targets_path(configured_url, original):
        return
    if not original.exists():
        return

    config, head = _alembic_paths(project_dir)
    original_revision = _sqlite_revision(original)
    if original_revision is None:
        return
    if original_revision == head:
        # An explicitly migrated local database is safe to use in place.
        os.environ["DATABASE_URL"] = f"sqlite:///{original.as_posix()}"
        return

    # A .env copied from .env.example may still point at the legacy original.
    # The copy is the only usable local target, so override that default only.
    if configured_url:
        print(
            "The configured local SQLite database is the un-migrated demo file. "
            "Using the migrated bd_copilot.dev.db copy instead."
        )

    if not working.exists():
        shutil.copy2(original, working)

    working_revision = _sqlite_revision(working)
    os.environ["DATABASE_URL"] = f"sqlite:///{working.as_posix()}"

    from alembic import command

    if working_revision == "":
        # The legacy demo database predates Alembic. Stamp the copy at the
        # baseline revision, then apply the real chain across the copy.
        command.stamp(config, "0001")
    command.upgrade(config, "head")
    print(
        "Using the migrated local copy bd_copilot.dev.db. "
        "The original bd_copilot.db was not modified."
    )


def start_server():
    import uvicorn

    uvicorn.run("backend.app.main:app", host="127.0.0.1", port=8000, reload=False)


def open_browser():
    time.sleep(1.5)
    print("\n========================================================")
    print("StressFree BD Copilot v1.0 is running successfully!")
    print("URL: http://localhost:8000")
    print("========================================================")
    webbrowser.open("http://localhost:8000")


if __name__ == "__main__":
    # Ensure current directory is in sys.path
    project_dir = Path(__file__).resolve().parent
    if str(project_dir) not in sys.path:
        sys.path.insert(0, str(project_dir))

    if _configured_environment(project_dir) == "production":
        print(
            "ENVIRONMENT=production requires run_production.py or an ASGI "
            "process manager; run.py is for local development only.",
            file=sys.stderr,
        )
        raise SystemExit(2)

    _prepare_local_database(project_dir)

    # Settings are imported only after DATABASE_URL points at the chosen local
    # database, so the process-wide engine cannot bind to the legacy file.
    from backend.app.config import settings

    if settings.is_production:
        print(
            "ENVIRONMENT=production requires run_production.py or an ASGI "
            "process manager; run.py is for local development only.",
            file=sys.stderr,
        )
        raise SystemExit(2)

    # Launch browser thread
    threading.Thread(target=open_browser, daemon=True).start()

    # Start FastAPI server
    start_server()
