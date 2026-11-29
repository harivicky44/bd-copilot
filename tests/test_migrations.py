import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _alembic_config(database_path: Path) -> Config:
    config = Config(str(PROJECT_ROOT / "backend" / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "backend" / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path.as_posix()}")
    return config


def _create_legacy_database(database_path: Path) -> None:
    config = _alembic_config(database_path)
    command.upgrade(config, "0001")

    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys=OFF")
    connection.execute(
        "INSERT INTO users (id, name, email, designation) VALUES (1, 'Legacy Owner', 'owner@example.test', 'BD Director')"
    )
    connection.execute(
        "INSERT INTO companies (id, company_code, company_name) VALUES (1, 'LEG001', 'Legacy Studio')"
    )
    connection.execute(
        """
        INSERT INTO leads (
            id, company_id, first_name, last_name, full_name, designation,
            email, owner_id, relationship_stage
        ) VALUES (1, 1, 'Legacy', 'Contact', 'Legacy Contact', 'Producer',
                  'contact@example.test', 1, 'In Conversation')
        """
    )
    connection.execute(
        """
        INSERT INTO activities (id, lead_id, company_id, activity_type, description)
        VALUES (1, 1, 1, 'Note', 'Legacy activity')
        """
    )
    connection.execute(
        """
        INSERT INTO opportunities (
            id, company_id, lead_id, opportunity_type, title, stage, status
        ) VALUES (1, 1, 1, 'Commercial VFX', 'Legacy Opportunity', 'Qualification', 'Active')
        """
    )
    connection.execute(
        """
        INSERT INTO tasks (id, lead_id, company_id, title, status, owner_id)
        VALUES (1, 1, 1, 'Legacy task', 'Pending', 1)
        """
    )
    connection.execute(
        "INSERT INTO goals (id, goal_key, title, target_value) VALUES (1, 'monthly_revenue', 'Revenue', 10000)"
    )
    connection.execute(
        """
        INSERT INTO signals (id, company_id, signal_type, title, description)
        VALUES (1, 1, 'Hiring', 'Legacy signal', 'Legacy signal description')
        """
    )
    connection.execute(
        """
        INSERT INTO settings (id, "key", value_json) VALUES (1, 'target_markets', '[]')
        """
    )
    connection.commit()
    connection.close()


def _upgraded_database(database_path: Path) -> None:
    _create_legacy_database(database_path)
    command.upgrade(_alembic_config(database_path), "head")


def test_fresh_database_creates_team_schema_without_inventing_a_workspace(tmp_path):
    database_path = tmp_path / "fresh.db"
    command.upgrade(_alembic_config(database_path), "head")

    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys=ON")

    assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("0019",)
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    assert {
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
        "data_provenance",
        "opportunity_history",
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
    } <= tables

    assert connection.execute("SELECT COUNT(*) FROM workspaces").fetchone()[0] == 0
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
        columns = {
            row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')
        }
        assert "workspace_id" in columns
        assert connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM data_provenance").fetchone()[0] == 0
    provenance_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("data_provenance")')
    }
    assert {"workspace_id", "updated_by_user_id"} <= provenance_columns
    for table in ("companies", "leads", "opportunities", "tasks", "activities"):
        columns = {
            row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')
        }
        assert {"deleted_at", "deleted_by_user_id", "version"} <= columns
    opportunity_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("opportunities")')
    }
    assert {"currency", "outcome_at", "outcome_reason", "outcome_by_user_id"} <= opportunity_columns
    task_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("tasks")')
    }
    activity_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("activities")')
    }
    assert "opportunity_id" in task_columns
    assert "opportunity_id" in activity_columns
    assert connection.execute("SELECT COUNT(*) FROM opportunity_history").fetchone()[0] == 0
    provider_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("ai_provider_credentials")')
    }
    assert {
        "workspace_id",
        "provider_key",
        "encrypted_secret",
        "encryption_key_version",
        "is_enabled",
        "allowed_models_json",
        "verification_status",
        "verification_checked_at",
        "verification_model",
        "verification_request_id",
        "verification_error_code",
        "verification_error_message",
    } <= provider_columns
    usage_columns = {
        row[1]: row
        for row in connection.execute('PRAGMA table_info("ai_usage_records")')
    }
    for column in (
        "input_tokens",
        "output_tokens",
        "cached_input_tokens",
        "cache_creation_input_tokens",
        "reasoning_tokens",
        "total_tokens",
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
    ):
        assert usage_columns[column][3] == 0
    policy_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("ai_usage_policies")')
    }
    assert {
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
    } <= policy_columns
    reservation_columns = {
        row[1]
        for row in connection.execute('PRAGMA table_info("ai_usage_reservations")')
    }
    assert {
        "workspace_id",
        "provider_key",
        "model_id",
        "status",
        "reserved_cost_usd",
        "reserved_total_tokens",
        "usage_record_id",
        "expires_at",
    } <= reservation_columns
    evaluation_columns = {
        row[1]
        for row in connection.execute('PRAGMA table_info("ai_evaluation_runs")')
    }
    assert {
        "workspace_id",
        "provider_key",
        "model_id",
        "dataset_version",
        "success_rate",
    } <= evaluation_columns
    assert "external_workspace_id" in provider_columns
    context_policy_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("ai_crm_context_policies")')
    }
    assert {
        "workspace_id",
        "provider_key",
        "policy_version",
        "approved_models_json",
        "crm_context_enabled",
        "terms_acknowledged_at",
        "retention_acknowledged_at",
        "paid_tier_acknowledged_at",
        "model_retention_acknowledged_at",
        "approved_by_user_id",
        "approved_at",
        "expires_at",
        "revoked_by_user_id",
        "revoked_at",
    } <= context_policy_columns
    assert connection.execute("SELECT COUNT(*) FROM ai_provider_credentials").fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM ai_usage_records").fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM ai_usage_policies").fetchone()[0] == 0
    linkedin_transaction_columns = {
        row[1]
        for row in connection.execute(
            'PRAGMA table_info("linkedin_oauth_transactions")'
        )
    }
    assert {
        "workspace_id",
        "user_id",
        "session_id",
        "client_id",
        "redirect_uri",
        "state_hash",
        "nonce",
        "code_verifier_encrypted",
        "consent_version",
        "status",
        "expires_at",
        "purpose",
        "connection_id",
    } <= linkedin_transaction_columns
    linkedin_connection_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("linkedin_connections")')
    }
    assert {
        "workspace_id",
        "user_id",
        "provider_subject",
        "scopes",
        "access_token_encrypted",
        "access_token_key_version",
        "refresh_token_encrypted",
        "refresh_token_key_version",
        "access_token_expires_at",
        "refresh_token_expires_at",
        "consent_version",
        "consented_at",
        "connected_at",
        "sharing_authorized_at",
        "sharing_revoked_at",
        "last_sharing_error_code",
    } <= linkedin_connection_columns
    assert {
        "name",
        "email",
        "picture",
    }.isdisjoint(linkedin_connection_columns)
    assert connection.execute(
        "SELECT COUNT(*) FROM linkedin_oauth_transactions"
    ).fetchone()[0] == 0
    assert connection.execute(
        "SELECT COUNT(*) FROM linkedin_connections"
    ).fetchone()[0] == 0
    publication_columns = {
        row[1]
        for row in connection.execute(
            'PRAGMA table_info("linkedin_post_publications")'
        )
    }
    assert {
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
        "provider_status_code",
        "error_code",
        "created_at",
        "completed_at",
    } <= publication_columns
    assert {"content", "text", "access_token", "article_url"}.isdisjoint(
        publication_columns
    )
    assert connection.execute(
        "SELECT COUNT(*) FROM linkedin_post_publications"
    ).fetchone()[0] == 0
    goal_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("goals")')
    }
    assert {"description", "start_date", "end_date", "owner_user_id", "archived_at", "archived_by_user_id", "version"} <= goal_columns
    lead_indexes = {
        row[1] for row in connection.execute('PRAGMA index_list("leads")')
    }
    assert "ix_leads_workspace_deleted_updated" in lead_indexes
    task_indexes = {
        row[1] for row in connection.execute('PRAGMA index_list("tasks")')
    }
    assert "ix_tasks_workspace_lead_deleted" in task_indexes
    signal_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("signals")')
    }
    assert {"deleted_at", "deleted_by_user_id"} <= signal_columns
    audit_indexes = {
        row[1] for row in connection.execute('PRAGMA index_list("audit_events")')
    }
    assert "ix_audit_events_workspace_entity_created" in audit_indexes
    assert connection.execute(
        "SELECT version FROM companies LIMIT 1"
    ).fetchone() in {None, (1,)}

    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()


def test_existing_database_upgrade_preserves_rows_ids_and_relationships(tmp_path):
    database_path = tmp_path / "legacy.db"
    _upgraded_database(database_path)

    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys=ON")

    assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("0019",)
    assert connection.execute("SELECT COUNT(*) FROM workspaces").fetchone()[0] == 1
    assert connection.execute("SELECT COUNT(*) FROM workspace_memberships").fetchone()[0] == 1
    assert connection.execute(
        "SELECT name, slug, owner_user_id, is_demo FROM workspaces"
    ).fetchone() == ("Default Workspace", "default", 1, 1)
    assert connection.execute(
        "SELECT workspace_id, user_id, role, status FROM workspace_memberships"
    ).fetchone() == (1, 1, "Owner", "active")

    expected_counts = {
        "users": 1,
        "companies": 1,
        "leads": 1,
        "activities": 1,
        "opportunities": 1,
        "tasks": 1,
        "goals": 1,
        "signals": 1,
        "settings": 1,
    }
    for table, expected in expected_counts.items():
        assert connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] == expected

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
            f'SELECT COUNT(*) FROM "{table}" WHERE workspace_id IS NULL'
        ).fetchone()[0] == 0
        assert connection.execute(
            f'SELECT DISTINCT workspace_id FROM "{table}"'
        ).fetchall() == [(1,)]

    assert connection.execute(
        "SELECT company_id, lead_id FROM opportunities WHERE id = 1"
    ).fetchone() == (1, 1)
    assert connection.execute(
        "SELECT company_id, lead_id FROM activities WHERE id = 1"
    ).fetchone() == (1, 1)

    # Legacy/demo values are preserved exactly and marked as unverified or
    # demonstration data rather than being replaced.
    assert connection.execute(
        "SELECT company_name FROM companies WHERE id = 1"
    ).fetchone() == ("Legacy Studio",)
    assert connection.execute(
        "SELECT relationship_stage FROM leads WHERE id = 1"
    ).fetchone() == ("In Conversation",)
    assert connection.execute(
        "SELECT source FROM data_provenance "
        "WHERE workspace_id = 1 AND entity_type = 'company' "
        "AND entity_id = 1 AND field_name = ''"
    ).fetchone() == ("demonstration",)
    assert connection.execute(
        "SELECT source FROM data_provenance "
        "WHERE workspace_id = 1 AND entity_type = 'lead' "
        "AND entity_id = 1 AND field_name = 'relationship_stage'"
    ).fetchone() == ("demonstration",)
    assert connection.execute(
        "SELECT COUNT(*) FROM data_provenance WHERE workspace_id = 1"
    ).fetchone()[0] > 0
    assert connection.execute(
        "SELECT deleted_at, deleted_by_user_id FROM companies WHERE id = 1"
    ).fetchone() == (None, None)
    assert connection.execute(
        "SELECT deleted_at, deleted_by_user_id FROM leads WHERE id = 1"
    ).fetchone() == (None, None)
    assert connection.execute(
        "SELECT COUNT(*) FROM opportunity_history WHERE opportunity_id = 1"
    ).fetchone()[0] == 1
    assert connection.execute(
        "SELECT event_type, from_stage, to_stage FROM opportunity_history "
        "WHERE opportunity_id = 1"
    ).fetchone() == ("legacy_snapshot", None, "Qualification")
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()


def test_upgrade_refuses_to_invent_an_owner_for_legacy_crm_rows(tmp_path):
    database_path = tmp_path / "no_owner.db"
    config = _alembic_config(database_path)
    command.upgrade(config, "0001")

    connection = sqlite3.connect(database_path)
    connection.execute(
        "INSERT INTO companies (id, company_name) VALUES (1, 'Unowned Studio')"
    )
    connection.commit()
    connection.close()

    with pytest.raises(RuntimeError, match="no user exists"):
        command.upgrade(config, "head")

    connection = sqlite3.connect(database_path)
    assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("0001",)
    assert connection.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 1
    assert connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='workspaces'"
    ).fetchone() is None
    connection.close()


def test_workspace_scoped_uniqueness_and_foreign_keys(tmp_path):
    database_path = tmp_path / "constraints.db"
    _upgraded_database(database_path)

    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys=ON")

    # Second workspace is allowed to reuse a setting/goal key.
    connection.execute(
        """
        INSERT INTO workspaces (name, slug, owner_user_id, is_demo, is_active)
        VALUES ('Second', 'second', 1, 0, 1)
        """
    )
    second_id = connection.execute(
        "SELECT id FROM workspaces WHERE slug = 'second'"
    ).fetchone()[0]
    connection.execute(
        'INSERT INTO settings (workspace_id, "key", value_json) VALUES (?, ?, ?)',
        (second_id, "target_markets", "[]"),
    )
    connection.execute(
        "INSERT INTO goals (workspace_id, goal_key, title) VALUES (?, ?, ?)",
        (second_id, "monthly_revenue", "Second Revenue"),
    )
    connection.commit()

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            'INSERT INTO settings (workspace_id, "key", value_json) VALUES (1, ?, ?)',
            ("target_markets", "[]"),
        )
    connection.rollback()

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO goals (workspace_id, goal_key, title) VALUES (1, ?, ?)",
            ("monthly_revenue", "Duplicate"),
        )
    connection.rollback()

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO companies (workspace_id, company_name) VALUES (999999, 'Orphan')"
        )
    connection.rollback()

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("DELETE FROM workspaces WHERE id = 1")
    connection.rollback()

    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()


def test_downgrade_restores_legacy_shape_and_preserves_crm_rows(tmp_path):
    database_path = tmp_path / "rollback.db"
    _upgraded_database(database_path)
    command.downgrade(_alembic_config(database_path), "0001")

    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys=ON")

    assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("0001",)
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    assert {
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
        "data_provenance",
        "opportunity_history",
    }.isdisjoint(tables)

    expected_counts = {
        "users": 1,
        "companies": 1,
        "leads": 1,
        "activities": 1,
        "opportunities": 1,
        "tasks": 1,
        "goals": 1,
        "signals": 1,
        "settings": 1,
    }
    for table, expected in expected_counts.items():
        assert connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] == expected

    lead_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("leads")')
    }
    assert "workspace_id" not in lead_columns
    assert "created_by_user_id" not in lead_columns
    assert "deleted_at" not in lead_columns
    assert "deleted_by_user_id" not in lead_columns
    task_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("tasks")')
    }
    activity_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("activities")')
    }
    assert "opportunity_id" not in task_columns
    assert "opportunity_id" not in activity_columns
    assert "deleted_at" not in task_columns
    assert "deleted_at" not in activity_columns
    opportunity_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("opportunities")')
    }
    assert "currency" not in opportunity_columns
    assert "outcome_at" not in opportunity_columns
    assert "deleted_at" not in opportunity_columns
    goal_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("goals")')
    }
    assert "description" not in goal_columns
    assert "owner_user_id" not in goal_columns
    assert "archived_at" not in goal_columns
    assert "version" not in goal_columns
    company_columns = {
        row[1] for row in connection.execute('PRAGMA table_info("companies")')
    }
    assert "deleted_at" not in company_columns
    assert "deleted_by_user_id" not in company_columns
    settings_indexes = {
        row[1] for row in connection.execute('PRAGMA index_list("settings")')
    }
    assert "ix_settings_key" in settings_indexes
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()


def test_0013_boolean_backfill_on_sqlite(tmp_path):
    database_path = tmp_path / "boolean.db"
    config = _alembic_config(database_path)
    command.upgrade(config, "0001")

    connection = sqlite3.connect(database_path)
    connection.execute(
        "INSERT INTO users (id, name, email) "
        "VALUES (1, 'Owner', 'owner@example.test')"
    )
    connection.commit()
    connection.close()

    command.upgrade(config, "0012")

    connection = sqlite3.connect(database_path)
    connection.execute(
        "INSERT INTO ai_usage_policies "
        "(workspace_id, monthly_spending_limit_usd, currency) "
        "VALUES (1, 100.0, 'USD')"
    )
    connection.commit()
    connection.close()

    command.upgrade(config, "0013")

    connection = sqlite3.connect(database_path)
    assert connection.execute(
        "SELECT hard_limit_enabled FROM ai_usage_policies"
    ).fetchone() == (1,)
    connection.close()
