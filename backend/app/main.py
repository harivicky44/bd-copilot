import os
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy import inspect
from backend.app.auth.dependencies import block_unsupported_crm_writes, get_current_user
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
    import_export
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
        "companies": {"workspace_id", "owner_id", "created_by_user_id"},
        "leads": {"workspace_id", "created_by_user_id"},
        "activities": {"workspace_id", "created_by_user_id"},
        "opportunities": {"workspace_id", "owner_id", "created_by_user_id"},
        "tasks": {"workspace_id", "created_by_user_id"},
        "goals": {"workspace_id", "created_by_user_id"},
        "signals": {"workspace_id", "created_by_user_id"},
        "settings": {"workspace_id", "updated_by_user_id"},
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

# Setup CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Authentication is public; the existing CRM surface requires a session.
app.include_router(auth_routes.router, prefix=settings.API_V1_STR)

# Read-only CRM routers require an authenticated session.
for router_module in (dashboard, intelligence, reports, search):
    app.include_router(
        router_module.router,
        prefix=settings.API_V1_STR,
        dependencies=[Depends(get_current_user)],
    )

# Routers containing legacy write endpoints authenticate first, then return a
# controlled 409 until workspace-aware CRUD is implemented in Slice 1D.
for router_module in (
    leads,
    companies,
    opportunities,
    activities,
    tasks,
    goals,
    settings_router,
    import_export,
):
    app.include_router(
        router_module.router,
        prefix=settings.API_V1_STR,
        dependencies=[Depends(block_unsupported_crm_writes)],
    )

# Nova currently performs read-only template generation; it is authenticated
# but deliberately not treated as a workspace-aware write surface.
app.include_router(
    ai.router,
    prefix=settings.API_V1_STR,
    dependencies=[Depends(get_current_user)],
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
