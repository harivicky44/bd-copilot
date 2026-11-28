"""Phase 5B database engine, readiness and logging foundations."""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.pool import QueuePool

from backend.app.config import settings
from backend.app.database import (
    ALEMBIC_HEAD,
    _engine_options,
    build_engine,
    get_database_url_for_logs,
)
from backend.app.health import readiness_payload
from backend.app.observability import (
    JsonLogFormatter,
    get_logger,
    redact_for_log,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_sqlite_engine_enables_foreign_keys_wal_and_busy_timeout(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "SQLITE_WAL_ENABLED", True)
    monkeypatch.setattr(settings, "SQLITE_BUSY_TIMEOUT_MS", 7000)
    database_path = tmp_path / "phase5b-wal.db"
    engine = build_engine(f"sqlite:///{database_path.as_posix()}")
    try:
        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
            assert connection.execute(text("PRAGMA busy_timeout")).scalar() == 7000
            assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"
    finally:
        engine.dispose()


def test_in_memory_sqlite_keeps_foreign_keys_without_wal(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "SQLITE_BUSY_TIMEOUT_MS", 2500)
    engine = build_engine("sqlite://")
    try:
        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
            assert connection.execute(text("PRAGMA busy_timeout")).scalar() == 2500
    finally:
        engine.dispose()


def test_postgres_engine_options_are_pooled_and_bounded(monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_POOL_SIZE", 7)
    monkeypatch.setattr(settings, "DATABASE_MAX_OVERFLOW", 3)
    monkeypatch.setattr(settings, "DATABASE_POOL_TIMEOUT_SECONDS", 12)
    monkeypatch.setattr(settings, "DATABASE_POOL_RECYCLE_SECONDS", 900)
    monkeypatch.setattr(settings, "DATABASE_CONNECT_TIMEOUT_SECONDS", 8)

    connect_args, options = _engine_options(
        "postgresql+psycopg://app:secret@db.example.com:5432/app"
    )
    assert connect_args == {"connect_timeout": 8}
    assert options == {
        "pool_pre_ping": True,
        "pool_size": 7,
        "max_overflow": 3,
        "pool_timeout": 12,
        "pool_recycle": 900,
    }

    engine = build_engine("postgresql+psycopg://app:secret@db.example.com:5432/app")
    try:
        assert isinstance(engine.pool, QueuePool)
        assert engine.pool.size() == 7
        assert engine.pool._max_overflow == 3
        assert engine.pool._timeout == 12
        assert engine.pool._recycle == 900
    finally:
        engine.dispose()


def test_database_url_logging_never_includes_credentials(monkeypatch):
    monkeypatch.setattr(
        settings,
        "DATABASE_URL",
        "postgresql+psycopg://user:super-secret@db.example.com:5432/app",
    )
    assert get_database_url_for_logs() == (
        "postgresql+psycopg://db.example.com:5432"
    )

    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite:///./local.db")
    assert get_database_url_for_logs() == "sqlite"


def test_health_and_readiness_endpoints_report_real_checks(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"
    assert health.headers["Cache-Control"] == "no-store"
    assert health.headers["X-Request-ID"]

    ready = client.get("/ready")
    assert ready.status_code == 200, ready.text
    payload = ready.json()
    assert payload["ready"] is True
    assert payload["checks"]["database"] == "ok"
    assert payload["checks"]["schema"] == "ok"
    assert payload["checks"]["encryption"] == "ok"
    assert ready.headers["Cache-Control"] == "no-store"


def test_readiness_fails_closed_when_schema_is_missing(tmp_path, monkeypatch):
    engine = build_engine(f"sqlite:///{(tmp_path / 'empty.db').as_posix()}")
    try:
        payload = readiness_payload(engine=engine, require_encryption=False)
        assert payload["ready"] is False
        assert payload["status"] == "not_ready"
        assert payload["checks"]["database"] == "ok"
        assert payload["checks"]["schema"] == "unknown"
    finally:
        engine.dispose()


def test_readiness_detects_schema_revision_mismatch(tmp_path):
    engine = build_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    try:
        with engine.begin() as connection:
            connection.execute(
                text("CREATE TABLE alembic_version (version_num VARCHAR(32))")
            )
            connection.execute(
                text("INSERT INTO alembic_version (version_num) VALUES ('0001')")
            )
        payload = readiness_payload(engine=engine, require_encryption=False)
        assert payload["ready"] is False
        assert payload["checks"]["schema"] == "mismatch"
    finally:
        engine.dispose()


def test_readiness_can_require_encryption(monkeypatch):
    monkeypatch.setattr(settings, "AI_CREDENTIAL_ENCRYPTION_KEYS", "")
    payload = readiness_payload(require_encryption=True)
    assert payload["ready"] is False
    assert payload["checks"]["encryption"] == "not_configured"
    assert payload["required_encryption"] is True


def test_redaction_removes_secrets_prompts_and_crm_content():
    payload = {
        "request_id": "abc123",
        "password": "CorrectHorseBatteryStaple!",
        "authorization": "Bearer secret-token",
        "api_key": "sk-secret",
        "prompt": "Draft a message to a real prospect",
        "email": "person@example.com",
        "crm_notes": "Confidential account content",
        "linkedin_token": "token",
        "safe": "request metadata",
        "nested": {
            "cookie": "session=secret",
            "deep": {"deeper": {"too_deep": "value"}},
        },
    }
    redacted = redact_for_log(payload)
    assert redacted["request_id"] == "abc123"
    assert redacted["password"] == "[redacted]"
    assert redacted["authorization"] == "[redacted]"
    assert redacted["api_key"] == "[redacted]"
    assert redacted["prompt"] == "[redacted]"
    assert redacted["email"] == "[redacted]"
    assert redacted["crm_notes"] == "[redacted]"
    assert redacted["linkedin_token"] == "[redacted]"
    assert redacted["safe"] == "request metadata"
    assert redacted["nested"]["cookie"] == "[redacted]"
    assert redacted["nested"]["deep"]["deeper"] == "[truncated]"


def test_json_formatter_has_utc_timestamp_and_request_id():
    record = logging.LogRecord(
        name="bd_copilot.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="request_completed",
        args=(),
        exc_info=None,
    )
    record.request_id = "a" * 32
    record.http_method = "GET"
    record.path = "/api/leads"
    record.status_code = 200
    record.duration_ms = 4.2

    output = JsonLogFormatter().format(record)
    parsed = json.loads(output)
    assert parsed["timestamp"].endswith("Z")
    assert parsed["request_id"] == "a" * 32
    assert parsed["path"] == "/api/leads"
    assert parsed["status_code"] == 200
    assert "\n" not in output


def test_request_logging_omits_query_strings_and_bodies(client):
    logger = get_logger()
    previous_level = logger.level
    previous_disabled = logger.disabled
    logger.setLevel(logging.INFO)
    logger.disabled = False
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(JsonLogFormatter())
    logger.addHandler(handler)
    try:
        response = client.get(
            "/api/does-not-exist?token=query-secret-value",
            headers={"X-Request-ID": "client-supplied-id"},
        )
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)
        logger.disabled = previous_disabled

    assert response.status_code == 404
    assert response.headers["X-Request-ID"] != "client-supplied-id"
    log_output = stream.getvalue()
    assert "request_completed" in log_output
    assert "/api/does-not-exist" in log_output
    assert "query-secret-value" not in log_output


def test_alembic_head_constant_matches_revision_script():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config(str(PROJECT_ROOT / "backend" / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "backend" / "alembic"))
    assert ScriptDirectory.from_config(config).get_current_head() == ALEMBIC_HEAD
