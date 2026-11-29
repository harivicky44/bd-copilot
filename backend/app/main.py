import os
from contextlib import asynccontextmanager
import hmac

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from sqlalchemy import inspect, text
from sqlalchemy.orm.exc import StaleDataError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.app.ai.credentials import CredentialEncryptionUnavailable
from backend.app.auth.dependencies import get_current_workspace
from backend.app.auth.permissions import require_permission
from backend.app.auth.roles import AI_USE
from backend.app.config import settings
from backend.app.database import (
    ALEMBIC_HEAD,
    SessionLocal,
    dispose_engine,
    engine,
    get_database_url_for_logs,
)
from backend.app.health import readiness_payload
from backend.app.observability import (
    RequestLoggingMiddleware,
    configure_logging,
    get_logger,
)
from backend.app.security import (
    OriginGuardMiddleware,
    ProxyHeaderGuardMiddleware,
    SecurityHeadersMiddleware,
)
from backend.app.services.seed_data import seed_database

# Import routers
from backend.app.routes import (
    auth as auth_routes,
    dashboard,
    leads,
    companies,
    opportunities,
    activities,
    tasks,
    goals,
    intelligence,
    reports,
    settings as settings_router,
    ai,
    search,
    import_export,
    workspaces,
    invitations,
    audit,
    ai_providers,
    linkedin_integrations,
    exports as exports_routes,
    data_lifecycle,
)

# Initialize database schema
# Migrations are the only supported schema path. Never call create_all() here:
# it cannot add tenancy columns to an existing database and would hide an
# un-migrated deployment.
def _ensure_database_schema() -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    required_tables = {
        "alembic_version",
        "users",
        "workspaces",
        "workspace_memberships",
        "workspace_invitations",
        "user_sessions",
        "user_tokens",
        "audit_events",
        "platform_security_events",
        "email_outbox",
        "email_request_cooldowns",
        "data_exports",
        "deletion_requests",
        "data_holds",
        "retention_policies",
        "companies",
        "leads",
        "activities",
        "opportunities",
        "tasks",
        "goals",
        "signals",
        "settings",
        "ai_provider_credentials",
        "ai_usage_records",
        "ai_usage_policies",
        "ai_crm_context_policies",
        "ai_usage_reservations",
        "ai_usage_alerts",
        "ai_evaluation_runs",
        "ai_evaluation_results",
        "linkedin_oauth_transactions",
        "linkedin_connections",
        "linkedin_post_publications",
    }
    missing_tables = required_tables - tables
    if missing_tables:
        raise RuntimeError(
            "Database schema is not migrated. Do not run the app against the original "
            "database. Back it up, apply migrations to a verified copy with "
            "`alembic -c backend/alembic.ini upgrade head`, then point DATABASE_URL at the copy. "
            f"Missing tables: {sorted(missing_tables)}"
        )

    required_columns = {
        "users": {"password_hash", "is_active", "failed_login_count"},
        "companies": {"workspace_id", "owner_id", "created_by_user_id", "version"},
        "leads": {"workspace_id", "created_by_user_id", "version"},
        "activities": {"workspace_id", "created_by_user_id", "version"},
        "opportunities": {"workspace_id", "owner_id", "created_by_user_id", "version"},
        "tasks": {"workspace_id", "created_by_user_id", "version"},
        "goals": {"workspace_id", "created_by_user_id", "version"},
        "signals": {"workspace_id", "created_by_user_id"},
        "settings": {"workspace_id", "updated_by_user_id"},
        "data_provenance": {"workspace_id", "updated_by_user_id"},
        "ai_provider_credentials": {
            "workspace_id",
            "provider_key",
            "encrypted_secret",
            "is_enabled",
            "verification_status",
            "verification_checked_at",
            "external_workspace_id",
        },
        "ai_usage_records": {
            "workspace_id",
            "user_id",
            "provider_key",
            "model_id",
            "reasoning_tokens",
            "cache_creation_input_tokens",
            "request_type",
            "context_category",
            "crm_record_count",
            "tool_call_count",
            "duration_ms",
            "usage_measurement",
            "reservation_id",
            "reserved_cost_usd",
            "pricing_catalog_version",
            "pricing_effective_date",
        },
        "ai_usage_policies": {
            "workspace_id",
            "monthly_spending_limit_usd",
            "provider_limits_json",
            "per_user_monthly_limit_usd",
            "daily_spending_limit_usd",
            "monthly_token_limit",
            "monthly_request_limit",
            "daily_request_limit",
            "per_request_input_token_cap",
            "per_request_output_token_cap",
            "warning_threshold_percent",
            "critical_threshold_percent",
        },
        "linkedin_oauth_transactions": {
            "workspace_id",
            "user_id",
            "session_id",
            "purpose",
            "connection_id",
            "state_hash",
            "nonce",
            "code_verifier_encrypted",
            "consent_version",
            "status",
            "expires_at",
        },
        "linkedin_connections": {
            "workspace_id",
            "user_id",
            "provider_subject",
            "scopes",
            "access_token_encrypted",
            "access_token_key_version",
            "refresh_token_encrypted",
            "access_token_expires_at",
            "consent_version",
            "connected_at",
            "sharing_authorized_at",
            "sharing_revoked_at",
            "last_sharing_error_code",
        },
        "linkedin_post_publications": {
            "workspace_id",
            "user_id",
            "connection_id",
            "idempotency_key",
            "content_sha256",
            "content_length",
            "has_article",
            "article_url_host",
            "article_url_sha256",
            "visibility",
            "status",
            "provider_post_id",
            "error_code",
            "created_at",
        },
    }
    for table_name, expected_columns in required_columns.items():
        existing_columns = {column["name"] for column in inspector.get_columns(table_name)}
        missing_columns = expected_columns - existing_columns
        if missing_columns:
            raise RuntimeError(
                f"Database table {table_name!r} is missing tenancy columns "
                f"{sorted(missing_columns)}. Apply the Alembic migrations to a backed-up copy."
            )

    try:
        with engine.connect() as connection:
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
    except Exception as exc:
        raise RuntimeError(
            "Database migration state could not be read. Apply the Alembic "
            "migrations to a backed-up copy before starting the application."
        ) from exc
    if revision != ALEMBIC_HEAD:
        raise RuntimeError(
            "Database migration head mismatch. The application requires "
            f"Alembic revision {ALEMBIC_HEAD!r}, but the database reports "
            f"{revision!r}. Apply migrations with "
            "`alembic -c backend/alembic.ini upgrade head` before starting."
        )


configure_logging()
_ensure_database_schema()

# Seed sample data only in explicit development/test environments. Production
# startup must not invent demo users or CRM records.
if settings.demo_seeding_enabled:
    with SessionLocal() as db:
        seed_database(db)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger = get_logger()
    logger.info(
        "application_start",
        extra={
            "environment": settings.ENVIRONMENT,
            "database": get_database_url_for_logs(),
        },
    )
    try:
        yield
    finally:
        dispose_engine()
        logger.info(
            "application_stop",
            extra={"environment": settings.ENVIRONMENT},
        )


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="StressFree BD Copilot - AI-powered Business Development Operating System for VFX & Creative Studios",
    lifespan=lifespan,
)


@app.exception_handler(StaleDataError)
async def stale_data_handler(request: Request, exc: StaleDataError):
    return JSONResponse(
        status_code=409,
        content={
            "detail": {
                "code": "version_conflict",
                "message": (
                    "This record changed in another session. Reload the latest "
                    "version before saving your changes."
                ),
            }
        },
    )


@app.exception_handler(CredentialEncryptionUnavailable)
async def credential_encryption_unavailable_handler(
    request: Request,
    exc: CredentialEncryptionUnavailable,
):
    return JSONResponse(
        status_code=503,
        content={
            "detail": {
                "code": "credential_encryption_unavailable",
                "message": "Server credential encryption is unavailable.",
            }
        },
    )


@app.exception_handler(RequestValidationError)
async def safe_validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
):
    # FastAPI's default body can include submitted input values. Do not echo
    # passwords, API keys, prompt text or CRM content back in a validation
    # error.
    safe_errors = [
        {
            "type": str(error.get("type", "validation_error"))[:80],
            "loc": list(error.get("loc", [])),
            "msg": str(error.get("msg", "Invalid request."))[:300],
        }
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={"detail": safe_errors},
    )


# Explicit host and proxy trust. The production launcher must also disable
# Uvicorn's implicit proxy-header rewriting so this policy is the single trust
# boundary.
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=settings.trusted_host_list,
)
app.add_middleware(ProxyHeaderGuardMiddleware)
app.add_middleware(OriginGuardMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Accept", "Content-Type", "X-CSRF-Token"],
)
app.add_middleware(RequestLoggingMiddleware)
# Keep security headers outermost so even rejected requests receive them.
app.add_middleware(SecurityHeadersMiddleware)

# Authentication is public; the existing CRM surface requires a session and an
# active, verified workspace membership.
app.include_router(auth_routes.router, prefix=settings.API_V1_STR)
app.include_router(workspaces.router, prefix=settings.API_V1_STR)
app.include_router(invitations.router, prefix=settings.API_V1_STR)
app.include_router(exports_routes.router, prefix=settings.API_V1_STR)
app.include_router(data_lifecycle.router, prefix=settings.API_V1_STR)

for router_module in (
    dashboard,
    leads,
    companies,
    opportunities,
    activities,
    tasks,
    goals,
    intelligence,
    reports,
    settings_router,
    search,
    import_export,
    audit,
    ai_providers,
):
    app.include_router(
        router_module.router,
        prefix=settings.API_V1_STR,
        dependencies=[Depends(get_current_workspace)],
    )

# LinkedIn OIDC uses explicit per-route context checks. The callback must bind
# the transaction to the exact authenticated session rather than relying on a
# client-supplied workspace ID.
app.include_router(
    linkedin_integrations.router,
    prefix=settings.API_V1_STR,
)

# Nova is read-only template generation here. Viewer roles are denied by the
# ai.use permission, and every context query is workspace-scoped in Slice 1C.
app.include_router(
    ai.router,
    prefix=settings.API_V1_STR,
    dependencies=[Depends(require_permission(AI_USE))],
)

# Mount Frontend static files
frontend_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "frontend")
if os.path.exists(frontend_dir):
    app.mount("/static", StaticFiles(directory=frontend_dir), name="static")

    @app.get("/")
    def serve_frontend():
        return FileResponse(os.path.join(frontend_dir, "index.html"))

@app.get("/health")
def health_check(response: Response):
    response.headers["Cache-Control"] = "no-store"
    # Keep the historical "healthy" value for API compatibility. This endpoint
    # is liveness only; database/schema/encryption checks live at /ready.
    return {
        "status": "healthy",
        "app": settings.PROJECT_NAME,
        "version": settings.VERSION,
    }


@app.get("/ready")
def readiness_check(response: Response):
    payload = readiness_payload()
    response.status_code = 200 if payload["ready"] else 503
    response.headers["Cache-Control"] = "no-store"
    return payload


@app.get("/metrics", include_in_schema=False)
def metrics_endpoint(request: Request):
    """Operator-only aggregate metrics; disabled unless METRICS_TOKEN is set."""
    token = (settings.METRICS_TOKEN or "").strip()
    if not token:
        raise HTTPException(status_code=404, detail="Not found")
    supplied = request.headers.get("Authorization", "")
    if supplied.lower().startswith("bearer "):
        supplied = supplied[7:].strip()
    if not supplied or not hmac.compare_digest(supplied, token):
        raise HTTPException(status_code=403, detail="Forbidden")
    from backend.app.metrics import render_metrics
    from backend.app.database import SessionLocal

    with SessionLocal() as db:
        body = render_metrics(db)
    return PlainTextResponse(
        body,
        media_type="text/plain; version=0.0.4",
        headers={"Cache-Control": "no-store"},
    )
