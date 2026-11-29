"""Phase 5B configuration: database URLs and production safety gates."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from backend.app.config import Settings, settings


def _production_settings(**overrides) -> Settings:
    values = {
        "ENVIRONMENT": "production",
        "SECRET_KEY": "p" * 48,
        "SESSION_COOKIE_SECURE": True,
        "SESSION_COOKIE_SAMESITE": "lax",
        "TRUSTED_HOSTS": "app.example.com",
        "CORS_ORIGINS": "https://app.example.com",
        "PUBLIC_APP_BASE_URL": "https://app.example.com",
        "DATABASE_URL": "postgresql+psycopg://app:secret@db.example.com:5432/app",
        # Clear values inherited from tests/conftest.py.
        "LINKEDIN_CLIENT_ID": "",
        "LINKEDIN_CLIENT_SECRET": "",
        "LINKEDIN_REDIRECT_URI": "",
        "ALLOW_SQLITE_PRODUCTION": False,
        "WEB_CONCURRENCY": 4,
    }
    values.update(overrides)
    return Settings(**values)


def test_database_url_normalizes_provider_postgres_schemes():
    from_postgres = Settings(DATABASE_URL="postgres://user:pass@db.example.com/app")
    assert from_postgres.DATABASE_URL == (
        "postgresql+psycopg://user:pass@db.example.com/app"
    )

    from_postgresql = Settings(
        DATABASE_URL="postgresql://user:pass@db.example.com/app"
    )
    assert from_postgresql.DATABASE_URL == (
        "postgresql+psycopg://user:pass@db.example.com/app"
    )


def test_database_url_rejects_unsupported_or_incomplete_values():
    with pytest.raises(ValidationError):
        Settings(DATABASE_URL="mysql://user:pass@db.example.com/app")
    with pytest.raises(ValidationError):
        Settings(DATABASE_URL="postgresql://db.example.com")
    with pytest.raises(ValidationError):
        Settings(DATABASE_URL="")


def test_production_accepts_postgresql_and_explicit_security_values():
    configured = _production_settings()
    assert configured.is_production is True
    assert configured.database_is_sqlite is False
    assert configured.trusted_host_list == ["app.example.com"]
    assert configured.demo_seeding_enabled is False


def test_production_rejects_weak_or_missing_secret():
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        _production_settings(SECRET_KEY="short")
    with pytest.raises(ValidationError, match="sample value"):
        _production_settings(SECRET_KEY="replace-with-a-generated-secret")


def test_production_requires_secure_cookies():
    with pytest.raises(ValidationError, match="SESSION_COOKIE_SECURE"):
        _production_settings(SESSION_COOKIE_SECURE=False)


def test_production_rejects_local_or_wildcard_trusted_hosts():
    with pytest.raises(ValidationError, match="local/test hosts"):
        _production_settings(TRUSTED_HOSTS="localhost")
    with pytest.raises(ValidationError, match="explicit hostnames"):
        _production_settings(TRUSTED_HOSTS="*")
    with pytest.raises(ValidationError, match="explicit hostnames"):
        _production_settings(TRUSTED_HOSTS="*.example.com")


def test_production_requires_https_cors_origins():
    with pytest.raises(ValidationError, match="HTTPS"):
        _production_settings(CORS_ORIGINS="http://app.example.com")


def test_production_sqlite_is_explicit_and_single_worker():
    with pytest.raises(ValidationError, match="ALLOW_SQLITE_PRODUCTION"):
        _production_settings(DATABASE_URL="sqlite:///./production.db")

    with pytest.raises(ValidationError, match="WEB_CONCURRENCY=1"):
        _production_settings(
            DATABASE_URL="sqlite:///./production.db",
            ALLOW_SQLITE_PRODUCTION=True,
            WEB_CONCURRENCY=2,
        )

    configured = _production_settings(
        DATABASE_URL="sqlite:///./production.db",
        ALLOW_SQLITE_PRODUCTION=True,
        WEB_CONCURRENCY=1,
    )
    assert configured.database_is_sqlite is True


def test_trusted_proxy_networks_are_validated():
    configured = Settings(TRUSTED_PROXY_IPS="10.0.0.0/8, 2001:db8::/32")
    assert configured.trusted_proxy_ip_list == ["10.0.0.0/8", "2001:db8::/32"]

    with pytest.raises(ValidationError, match="invalid address"):
        Settings(TRUSTED_PROXY_IPS="not-an-ip")


def test_log_format_and_level_are_bounded():
    assert Settings(LOG_FORMAT="JSON").LOG_FORMAT == "json"
    assert Settings(LOG_LEVEL="debug").LOG_LEVEL == "DEBUG"
    with pytest.raises(ValidationError):
        Settings(LOG_FORMAT="xml")
    with pytest.raises(ValidationError):
        Settings(LOG_LEVEL="verbose")


def test_default_production_csp_never_allows_eval_and_permits_google_fonts():
    configured = Settings()
    csp = configured.CSP_POLICY
    assert "'unsafe-eval'" not in csp
    assert "fonts.googleapis.com" in csp
    assert "fonts.gstatic.com" in csp
    assert "frame-ancestors 'none'" in csp


def test_production_launcher_requires_production_and_single_worker_sqlite(
    monkeypatch,
):
    from run_production import main

    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    assert main() == 2

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite:///./production.db")
    monkeypatch.setattr(settings, "WEB_CONCURRENCY", 2)
    assert main() == 2
