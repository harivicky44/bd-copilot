import os
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import inspect
from sqlalchemy.orm.exc import StaleDataError
from backend.app.ai.credentials import CredentialEncryptionUnavailable
from backend.app.auth.dependencies import get_current_workspace
from backend.app.auth.permissions import require_permission
from backend.app.auth.roles import AI_USE
from backend.app.config import settings
from backend.app.database import engine, SessionLocal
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


_ensure_database_schema()

# Seed sample data only in explicit development/test environments. Production
# startup must not invent demo users or CRM records.
if settings.ENVIRONMENT.lower() in {"development", "test", "local"}:
    with SessionLocal() as db:
        seed_database(db)

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="StressFree BD Copilot - AI-powered Business Development Operating System for VFX & Creative Studios"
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
                "message": str(exc),
            }
        },
    )

# Setup CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Authentication is public; the existing CRM surface requires a session and an
# active, verified workspace membership.
app.include_router(auth_routes.router, prefix=settings.API_V1_STR)
app.include_router(workspaces.router, prefix=settings.API_V1_STR)
app.include_router(invitations.router, prefix=settings.API_V1_STR)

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
def health_check():
    return {
        "status": "healthy",
        "app": settings.PROJECT_NAME,
        "version": settings.VERSION
    }
