"""Bounded liveness/readiness checks for operational probes.

Readiness intentionally performs only small local checks. It never contacts an
AI provider or LinkedIn. Failure details are stable codes, not exception
messages, connection strings or credential material.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

from backend.app.ai.credentials import encryption_status
from backend.app.config import settings
from backend.app.database import ALEMBIC_HEAD, engine as default_engine
from backend.app.email.crypto import email_encryption_status
from backend.app.email.transport import EmailConfigurationError, SMTPConfig


def email_readiness_status() -> dict:
    """Check configuration only; never send an email or contact SMTP."""
    if not settings.EMAIL_DELIVERY_ENABLED:
        return {"configured": False, "state": "disabled"}
    try:
        SMTPConfig.from_settings().validate()
    except EmailConfigurationError:
        return {"configured": False, "state": "configuration_invalid"}
    encryption = email_encryption_status()
    if not encryption.get("configured"):
        return {"configured": False, "state": "encryption_unavailable"}
    return {"configured": True, "state": "configured"}


def readiness_payload(
    *,
    engine: Optional[Engine] = None,
    require_encryption: Optional[bool] = None,
) -> dict:
    """Return a safe readiness payload and an overall ready boolean."""
    db_engine = engine or default_engine
    if require_encryption is None:
        require_encryption = (
            settings.is_production or settings.READINESS_REQUIRE_ENCRYPTION
        )

    checks: dict[str, str] = {}
    try:
        with db_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            checks["database"] = "ok"
            try:
                version = connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar_one_or_none()
                checks["schema"] = (
                    "ok" if version == ALEMBIC_HEAD else "mismatch"
                )
            except Exception:
                checks["schema"] = "unknown"
    except Exception:
        checks["database"] = "unavailable"
        checks["schema"] = "unknown"

    encryption = encryption_status()
    encryption_ready = bool(encryption.get("configured"))
    checks["encryption"] = "ok" if encryption_ready else "not_configured"

    email = email_readiness_status()
    checks["email"] = email["state"]
    email_ready = bool(email["configured"])
    require_email = settings.email_requires_configuration

    ready = (
        checks["database"] == "ok"
        and checks["schema"] == "ok"
        and (encryption_ready or not require_encryption)
        and (email_ready or not require_email)
    )
    return {
        "status": "ready" if ready else "not_ready",
        "ready": ready,
        "checks": checks,
        "required_encryption": bool(require_encryption),
        "required_email": bool(require_email),
    }
