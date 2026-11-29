#!/usr/bin/env python
"""Start the FastAPI app against a disposable, fully migrated E2E database."""

import base64
import json
import os
import secrets
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

RUN_DIR = Path(os.environ["BD_E2E_RUN_DIR"])
RUN_DIR.mkdir(parents=True, exist_ok=True)
DATABASE = RUN_DIR / "bd_copilot_e2e.db"
OUTBOX = RUN_DIR / "dev_outbox"
PORT = int(os.environ.get("BD_E2E_PORT", "8137"))
RUNTIME = RUN_DIR / "runtime.json"

os.environ["DATABASE_URL"] = f"sqlite:///{DATABASE.as_posix()}"
os.environ["ENVIRONMENT"] = "test"
os.environ["SESSION_COOKIE_SECURE"] = "false"
os.environ["SESSION_COOKIE_SAMESITE"] = "lax"
os.environ["DEV_OUTBOX_DIR"] = str(OUTBOX)
os.environ["SECRET_KEY"] = "e2e-only-secret-not-for-production-0123456789"
os.environ["CORS_ORIGINS"] = f"http://127.0.0.1:{PORT}"
os.environ["LOGIN_THROTTLE_ATTEMPTS"] = "500"
os.environ["INVITATION_EXPIRY_DAYS"] = "7"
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
os.environ["EXPORT_ENCRYPTION_KEYS"] = (
    "1:" + base64.b64encode(secrets.token_bytes(32)).decode("ascii")
)
os.environ["EXPORT_ENCRYPTION_ACTIVE_KEY_VERSION"] = "1"
os.environ["EXPORT_STORAGE_PATH"] = str(RUN_DIR / "exports")
os.environ["EXPORT_WORK_DIR"] = str(RUN_DIR / "export_work")
os.environ["EXPORT_REQUEST_COOLDOWN_SECONDS"] = "0"
# Browser tests must not depend on a developer's real LinkedIn app or .env.
# The LinkedIn UI tests intercept all LinkedIn API calls in Playwright.
os.environ["LINKEDIN_CLIENT_ID"] = ""
os.environ["LINKEDIN_CLIENT_SECRET"] = ""
os.environ["LINKEDIN_REDIRECT_URI"] = ""
os.environ["LINKEDIN_SHARE_PRODUCT_ENABLED"] = "false"
os.environ["LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID"] = "false"

if not DATABASE.exists():
    from alembic import command
    from alembic.config import Config

    config = Config(str(PROJECT_ROOT / "backend" / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "backend" / "alembic"))
    config.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    command.upgrade(config, "head")

    from backend.app.database import SessionLocal
    from backend.app.models.models import User
    from e2e.scripts.fixtures import seed_fixtures

    with SessionLocal() as db:
        # Never let the application's development seed run in E2E. The
        # deterministic fixtures below are the only records used by tests.
        if db.query(User).first() is None:
            seed_fixtures(db)

RUNTIME.write_text(
    json.dumps(
        {
            "run_dir": str(RUN_DIR),
            "database": str(DATABASE),
            "outbox": str(OUTBOX),
            "port": PORT,
            "base_url": f"http://127.0.0.1:{PORT}",
            "pid": os.getpid(),
        },
        indent=2,
    ),
    encoding="utf-8",
)

import uvicorn  # noqa: E402

from backend.app.main import app  # noqa: E402

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
