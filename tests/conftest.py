"""Pytest configuration.

By default every test run gets its own temporary SQLite database. Set
``BD_COPILOT_TEST_DATABASE_URL`` to a disposable PostgreSQL database to run the
same application suite against PostgreSQL instead.

The environment is set before ``backend.app.main`` is imported, so imports
triggered by test modules use the selected test database rather than the
developer's real ``bd_copilot.db``.
"""

import base64
import os
import secrets
import shutil
import tempfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

TEST_DB_DIR = Path(tempfile.mkdtemp(prefix="bd_copilot_tests_"))
TEST_DB_PATH = TEST_DB_DIR / "bd_copilot_test.db"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = os.environ.get("BD_COPILOT_TEST_DATABASE_URL", "").strip()
TEST_DATABASE_BACKEND = "sqlite"
_REMOTE_TEST_DB_OPT_IN = os.environ.get(
    "BD_COPILOT_TEST_ALLOW_REMOTE_DATABASE", ""
).strip() == "1"


def _prepare_postgres_test_database(database_url: str) -> None:
    """Reset only the guarded, disposable PostgreSQL test database schema."""
    parsed = make_url(database_url)
    if parsed.get_backend_name() != "postgresql":
        raise RuntimeError(
            "BD_COPILOT_TEST_DATABASE_URL must be a PostgreSQL URL."
        )
    database_name = parsed.database or ""
    if "test" not in database_name.lower():
        raise RuntimeError(
            "Refusing to reset PostgreSQL: the database name must contain "
            "'test'."
        )
    host = parsed.host or ""
    if host not in {"localhost", "127.0.0.1", "::1", ""} and not _REMOTE_TEST_DB_OPT_IN:
        raise RuntimeError(
            "Refusing to reset a remote PostgreSQL database. Set "
            "BD_COPILOT_TEST_ALLOW_REMOTE_DATABASE=1 only for a disposable "
            "test database."
        )

    import psycopg

    psycopg_url = database_url.replace(
        "postgresql+psycopg://", "postgresql://"
    ).replace("postgres://", "postgresql://")
    with psycopg.connect(psycopg_url, autocommit=True) as connection:
        connection.execute("DROP SCHEMA IF EXISTS public CASCADE")
        connection.execute("CREATE SCHEMA public")


def _prepare_test_database() -> None:
    global TEST_DATABASE_BACKEND
    if TEST_DATABASE_URL:
        _prepare_postgres_test_database(TEST_DATABASE_URL)
        TEST_DATABASE_BACKEND = "postgresql"
        os.environ["DATABASE_URL"] = TEST_DATABASE_URL
    else:
        TEST_DATABASE_BACKEND = "sqlite"
        os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"

    os.environ["ENVIRONMENT"] = "test"
    os.environ["BD_COPILOT_TEST_DATABASE_BACKEND"] = TEST_DATABASE_BACKEND
    os.environ["SESSION_COOKIE_SECURE"] = "false"
    os.environ["SESSION_COOKIE_SAMESITE"] = "lax"
    os.environ["DEV_OUTBOX_DIR"] = str(TEST_DB_DIR / "dev_outbox")
    # Generated per test run; never a hardcoded credential-encryption key.
    os.environ["AI_CREDENTIAL_ENCRYPTION_KEYS"] = (
        "1:" + base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    )
    os.environ["AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION"] = "1"
    os.environ["EMAIL_ENCRYPTION_KEYS"] = (
        "1:" + base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    )
    os.environ["EMAIL_ENCRYPTION_ACTIVE_KEY_VERSION"] = "1"
    os.environ["EMAIL_DELIVERY_ENABLED"] = "false"
    os.environ["EMAIL_REQUEST_COOLDOWN_SECONDS"] = "0"
    os.environ["BACKUP_ENCRYPTION_KEYS"] = (
        "1:" + base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    )
    os.environ["BACKUP_ENCRYPTION_ACTIVE_KEY_VERSION"] = "1"
    os.environ["BACKUP_STORAGE_BACKEND"] = "filesystem"
    os.environ["BACKUP_LOCAL_PATH"] = str(TEST_DB_DIR / "backups")
    os.environ["BACKUP_WORK_DIR"] = str(TEST_DB_DIR / "backup_work")
    os.environ["BACKUP_RETENTION_DAYS"] = "0"
    os.environ["BACKUP_RETENTION_MIN_COUNT"] = "3"
    os.environ["EXPORT_ENCRYPTION_KEYS"] = (
        "1:" + base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    )
    os.environ["EXPORT_ENCRYPTION_ACTIVE_KEY_VERSION"] = "1"
    os.environ["EXPORT_STORAGE_PATH"] = str(TEST_DB_DIR / "exports")
    os.environ["EXPORT_WORK_DIR"] = str(TEST_DB_DIR / "export_work")
    os.environ["EXPORT_ARTIFACT_TTL_HOURS"] = "24"
    os.environ["EXPORT_REQUEST_COOLDOWN_SECONDS"] = "0"
    os.environ["WORKSPACE_DELETION_ENABLED"] = "false"
    os.environ["WORKSPACE_DELETION_GRACE_PERIOD_HOURS"] = "0"
    os.environ["ACCOUNT_DELETION_ENABLED"] = "false"
    os.environ["ACCOUNT_DELETION_GRACE_PERIOD_HOURS"] = "0"

    # Fake deployment-level LinkedIn OIDC settings. These are not real
    # credentials and no live LinkedIn call is made; protocol tests override
    # the HTTP client.
    os.environ["LINKEDIN_CLIENT_ID"] = "test-linkedin-client"
    os.environ["LINKEDIN_CLIENT_SECRET"] = "test-linkedin-client-secret"
    os.environ["LINKEDIN_REDIRECT_URI"] = (
        "http://localhost:8000/api/integrations/linkedin/callback"
    )
    os.environ["LINKEDIN_PKCE_ENABLED"] = "false"
    os.environ["LINKEDIN_REQUIRE_ID_TOKEN_NONCE"] = "false"

    # The app refuses to start on an unmigrated schema. Run the real migrations
    # against the isolated test database before test modules import the app.
    alembic_config = Config(str(PROJECT_ROOT / "backend" / "alembic.ini"))
    alembic_config.set_main_option(
        "script_location", str(PROJECT_ROOT / "backend" / "alembic")
    )
    alembic_config.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    command.upgrade(alembic_config, "head")


_prepare_test_database()

TEST_PASSWORD = "CorrectHorseBatteryStaple!2026"


@pytest.fixture(scope="session")
def database_backend():
    return TEST_DATABASE_BACKEND


@pytest.fixture
def postgresql_database(database_backend):
    if database_backend != "postgresql":
        pytest.skip("Requires the PostgreSQL application test database")
    return True


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from backend.app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def sample_credentials(client):
    """Reset the seeded sample user to a known active test credential."""
    from backend.app.auth.passwords import hash_password
    from backend.app.auth.throttle import login_throttle
    from backend.app.database import SessionLocal
    from backend.app.models.models import User

    login_throttle.clear()
    with SessionLocal() as db:
        user = db.query(User).order_by(User.id).first()
        assert user is not None, "Seeded sample user is missing"
        user.password_hash = hash_password(TEST_PASSWORD)
        user.is_active = True
        user.failed_login_count = 0
        user.locked_until = None
        db.commit()
        return {
            "email": user.email,
            "password": TEST_PASSWORD,
            "user_id": user.id,
        }


@pytest.fixture
def auth_client(client, sample_credentials):
    response = client.post(
        "/api/auth/login",
        json={
            "email": sample_credentials["email"],
            "password": sample_credentials["password"],
        },
    )
    assert response.status_code == 200, response.text
    csrf_token = response.json()["csrf_token"]
    client.headers.update({"X-CSRF-Token": csrf_token})
    yield client
    client.headers.pop("X-CSRF-Token", None)
    client.cookies.clear()


def pytest_sessionfinish(session, exitstatus):
    """Dispose the engine and remove temporary non-database files."""
    try:
        from backend.app.database import engine

        engine.dispose()
    except Exception:
        pass

    shutil.rmtree(TEST_DB_DIR, ignore_errors=True)
