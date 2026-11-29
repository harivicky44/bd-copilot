"""PostgreSQL portability and migration coverage.

These tests run only when ``BD_COPILOT_POSTGRES_TEST_URL`` points at a disposable
PostgreSQL database. CI supplies that database as a service. They never connect
to the developer's SQLite database and never call an external AI/LinkedIn API.
"""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.pool import QueuePool

from backend.app.database import build_engine
from backend.app.health import readiness_payload

PROJECT_ROOT = Path(__file__).resolve().parents[1]
POSTGRES_URL = os.environ.get("BD_COPILOT_POSTGRES_TEST_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="BD_COPILOT_POSTGRES_TEST_URL is not configured",
)


def _psycopg_url() -> str:
    return (
        POSTGRES_URL.replace("postgresql+psycopg://", "postgresql://")
        .replace("postgres://", "postgresql://")
    )


def _alembic_config() -> Config:
    config = Config(str(PROJECT_ROOT / "backend" / "alembic.ini"))
    config.set_main_option(
        "script_location", str(PROJECT_ROOT / "backend" / "alembic")
    )
    config.set_main_option("sqlalchemy.url", POSTGRES_URL)
    return config


def _reset_public_schema() -> None:
    with psycopg.connect(_psycopg_url(), autocommit=True) as connection:
        connection.execute("DROP SCHEMA IF EXISTS public CASCADE")
        connection.execute("CREATE SCHEMA public")


@pytest.fixture
def clean_postgres():
    _reset_public_schema()
    yield


def _insert_legacy_rows(connection) -> None:
    connection.execute(
        "INSERT INTO users (id, name, email, designation) "
        "VALUES (1, 'Legacy Owner', 'owner@example.test', 'BD Director')"
    )
    connection.execute(
        "INSERT INTO companies (id, company_code, company_name) "
        "VALUES (1, 'LEG001', 'Legacy Studio')"
    )
    connection.execute(
        "INSERT INTO leads (id, company_id, first_name, last_name, full_name, "
        "designation, email, owner_id, relationship_stage) "
        "VALUES (1, 1, 'Legacy', 'Contact', 'Legacy Contact', 'Producer', "
        "'contact@example.test', 1, 'In Conversation')"
    )
    connection.execute(
        "INSERT INTO activities (id, lead_id, company_id, activity_type, description) "
        "VALUES (1, 1, 1, 'Note', 'Legacy activity')"
    )
    connection.execute(
        "INSERT INTO opportunities "
        "(id, company_id, lead_id, opportunity_type, title, stage, status) "
        "VALUES (1, 1, 1, 'Commercial VFX', 'Legacy Opportunity', "
        "'Qualification', 'Active')"
    )
    connection.execute(
        "INSERT INTO tasks (id, lead_id, company_id, title, status, owner_id) "
        "VALUES (1, 1, 1, 'Legacy task', 'Pending', 1)"
    )
    connection.execute(
        "INSERT INTO goals (id, goal_key, title, target_value) "
        "VALUES (1, 'monthly_revenue', 'Revenue', 10000)"
    )
    connection.execute(
        "INSERT INTO signals (id, company_id, signal_type, title, description) "
        "VALUES (1, 1, 'Hiring', 'Legacy signal', 'Legacy signal description')"
    )
    connection.execute(
        "INSERT INTO settings (id, key, value_json) VALUES (1, 'target_markets', '[]')"
    )


def test_clean_database_full_chain_and_schema(clean_postgres):
    command.upgrade(_alembic_config(), "head")

    with psycopg.connect(_psycopg_url()) as connection:
        assert connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone() == ("0019",)

        boolean_columns = {
            ("ai_usage_policies", "hard_limit_enabled"),
            ("workspaces", "is_demo"),
            ("workspaces", "is_active"),
            ("users", "is_active"),
            ("goals", "is_active"),
        }
        for table, column in boolean_columns:
            data_type = connection.execute(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = %s "
                "AND column_name = %s",
                (table, column),
            ).fetchone()
            assert data_type == ("boolean",), (table, column, data_type)

        for index_name, predicate in (
            ("uq_goals_workspace_goal_key_shared", "owner_user_id IS NULL"),
            ("uq_goals_workspace_goal_key_owner", "owner_user_id IS NOT NULL"),
        ):
            index_definition = connection.execute(
                "SELECT indexdef FROM pg_indexes WHERE indexname = %s",
                (index_name,),
            ).fetchone()[0]
            assert "UNIQUE INDEX" in index_definition
            assert predicate in index_definition

        foreign_keys = {
            row[0]
            for row in connection.execute(
                "SELECT conname FROM pg_constraint WHERE contype = 'f'"
            ).fetchall()
        }
        assert "fk_companies_workspace_id_workspaces" in foreign_keys
        assert "fk_goals_workspace_id_workspaces" in foreign_keys
        assert "fk_settings_updated_by_user_id_users" in foreign_keys

        settings_constraints = {
            row[0]
            for row in connection.execute(
                "SELECT conname FROM pg_constraint "
                "WHERE conrelid = 'settings'::regclass"
            ).fetchall()
        }
        assert "uq_settings_workspace_key" in settings_constraints

        assert connection.execute(
            "SELECT COUNT(*) FROM goals WHERE workspace_id IS NULL"
        ).fetchone() == (0,)


def test_legacy_data_upgrade_preserves_ids_and_backfills_workspace(clean_postgres):
    config = _alembic_config()
    command.upgrade(config, "0001")

    with psycopg.connect(_psycopg_url()) as connection:
        _insert_legacy_rows(connection)

    command.upgrade(config, "head")

    with psycopg.connect(_psycopg_url()) as connection:
        assert connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone() == ("0019",)
        assert connection.execute(
            "SELECT name, slug, owner_user_id, is_demo FROM workspaces"
        ).fetchone() == ("Default Workspace", "default", 1, True)
        assert connection.execute(
            "SELECT workspace_id, user_id, role, status FROM workspace_memberships"
        ).fetchone() == (1, 1, "Owner", "active")

        for table in (
            "companies",
            "leads",
            "activities",
            "opportunities",
            "tasks",
            "goals",
            "signals",
            "settings",
        ):
            assert connection.execute(
                f'SELECT COUNT(*), COUNT(DISTINCT workspace_id) FROM "{table}"'
            ).fetchone() == (1, 1)
            assert connection.execute(
                f'SELECT COUNT(*) FROM "{table}" WHERE workspace_id IS NULL'
            ).fetchone() == (0,)

        assert connection.execute(
            "SELECT event_type, from_stage, to_stage FROM opportunity_history "
            "WHERE opportunity_id = 1"
        ).fetchone() == ("legacy_snapshot", None, "Qualification")
        assert connection.execute(
            "SELECT COUNT(*) FROM data_provenance WHERE workspace_id = 1"
        ).fetchone()[0] > 0
        assert connection.execute(
            "SELECT source FROM data_provenance "
            "WHERE workspace_id = 1 AND entity_type = 'company' "
            "AND entity_id = 1 AND field_name = ''"
        ).fetchone() == ("demonstration",)

        # Explicit legacy IDs must not collide with future SERIAL inserts.
        connection.execute(
            "INSERT INTO companies (workspace_id, company_name) "
            "VALUES (1, 'New Studio')"
        )
        assert connection.execute(
            "SELECT MAX(id) FROM companies"
        ).fetchone() == (2,)
        connection.execute(
            "INSERT INTO goals (workspace_id, goal_key, title) "
            "VALUES (1, 'new_goal', 'New goal')"
        )
        assert connection.execute(
            "SELECT MAX(id) FROM goals"
        ).fetchone() == (2,)


def test_0013_backfills_boolean_from_monthly_limit(clean_postgres):
    config = _alembic_config()
    command.upgrade(config, "0001")

    with psycopg.connect(_psycopg_url()) as connection:
        connection.execute(
            "INSERT INTO users (id, name, email) "
            "VALUES (1, 'Owner', 'owner@example.test')"
        )

    command.upgrade(config, "0012")

    with psycopg.connect(_psycopg_url()) as connection:
        workspace_id = connection.execute("SELECT id FROM workspaces").fetchone()[0]
        connection.execute(
            "INSERT INTO ai_usage_policies "
            "(workspace_id, monthly_spending_limit_usd, currency) "
            "VALUES (%s, 100.0, 'USD')",
            (workspace_id,),
        )
        assert connection.execute(
            "SELECT hard_limit_enabled FROM ai_usage_policies"
        ).fetchone() == (False,)

    command.upgrade(config, "0013")

    with psycopg.connect(_psycopg_url()) as connection:
        assert connection.execute(
            "SELECT hard_limit_enabled, monthly_spending_limit_usd "
            "FROM ai_usage_policies"
        ).fetchone() == (True, 100.0)


def test_partial_uniqueness_foreign_keys_and_transaction_rollback(clean_postgres):
    command.upgrade(_alembic_config(), "head")

    with psycopg.connect(_psycopg_url(), autocommit=True) as connection:
        connection.execute(
            "INSERT INTO users (id, name, email) "
            "VALUES (1, 'Owner', 'owner@example.test')"
        )
        connection.execute(
            "INSERT INTO workspaces "
            "(id, name, slug, owner_user_id, is_demo, is_active) "
            "VALUES (1, 'Workspace', 'workspace', 1, FALSE, TRUE)"
        )
        connection.execute(
            "INSERT INTO companies (id, workspace_id, company_name) "
            "VALUES (1, 1, 'Studio')"
        )
        connection.execute(
            "INSERT INTO goals (workspace_id, goal_key, title) "
            "VALUES (1, 'monthly_revenue', 'Shared goal')"
        )
        connection.execute(
            "INSERT INTO goals (workspace_id, goal_key, title, owner_user_id) "
            "VALUES (1, 'monthly_revenue', 'Individual goal', 1)"
        )

        with pytest.raises(psycopg.errors.UniqueViolation):
            connection.execute(
                "INSERT INTO goals (workspace_id, goal_key, title) "
                "VALUES (1, 'monthly_revenue', 'Duplicate shared goal')"
            )
        with pytest.raises(psycopg.errors.UniqueViolation):
            connection.execute(
                "INSERT INTO goals (workspace_id, goal_key, title, owner_user_id) "
                "VALUES (1, 'monthly_revenue', 'Duplicate individual goal', 1)"
            )

        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            connection.execute(
                "INSERT INTO companies (id, workspace_id, company_name) "
                "VALUES (2, 999999, 'Orphan')"
            )
        assert connection.execute(
            "SELECT COUNT(*) FROM companies WHERE workspace_id = 999999"
        ).fetchone() == (0,)

        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            connection.execute("DELETE FROM workspaces WHERE id = 1")


def test_downgrade_to_baseline_and_reupgrade(clean_postgres):
    config = _alembic_config()
    command.upgrade(config, "head")
    command.downgrade(config, "0001")

    with psycopg.connect(_psycopg_url()) as connection:
        assert connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone() == ("0001",)
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
            ).fetchall()
        }
        assert {
            "workspaces",
            "workspace_memberships",
            "user_sessions",
            "audit_events",
            "data_provenance",
        }.isdisjoint(tables)

    command.upgrade(config, "head")
    with psycopg.connect(_psycopg_url()) as connection:
        assert connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone() == ("0019",)


def test_postgres_engine_pool_and_readiness(clean_postgres):
    command.upgrade(_alembic_config(), "head")
    engine = build_engine(POSTGRES_URL)
    try:
        assert isinstance(engine.pool, QueuePool)
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar() == 1
        payload = readiness_payload(engine=engine, require_encryption=False)
        assert payload["ready"] is True
        assert payload["checks"]["database"] == "ok"
        assert payload["checks"]["schema"] == "ok"
    finally:
        engine.dispose()
