"""Pytest configuration.

Every test run gets its own temporary SQLite database. The environment is set
before ``backend.app.main`` is imported, so imports triggered by test modules
use the isolated database rather than the developer's real ``bd_copilot.db``.
"""

import os
import shutil
import tempfile
from pathlib import Path

TEST_DB_DIR = Path(tempfile.mkdtemp(prefix="bd_copilot_tests_"))
TEST_DB_PATH = TEST_DB_DIR / "bd_copilot_test.db"

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["ENVIRONMENT"] = "test"


def pytest_sessionfinish(session, exitstatus):
    """Dispose the engine and remove the temporary database after the run."""
    try:
        from backend.app.database import engine

        engine.dispose()
    except Exception:
        pass

    shutil.rmtree(TEST_DB_DIR, ignore_errors=True)
