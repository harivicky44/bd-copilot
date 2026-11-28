"""AI usage enforcement, evaluation and reservation metadata

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-27

Adds atomic budget reservations, threshold alerts, usage-measurement provenance
and persisted provider evaluation runs. No CRM record is rewritten.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0013"
down_revision: Union[str, None] = "0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("ai_usage_policies") as batch:
        batch.add_column(sa.Column("provider_limits_json", sa.Text(), nullable=True))
        batch.add_column(sa.Column("per_user_monthly_limit_usd", sa.Float(), nullable=True))
        batch.add_column(sa.Column("daily_spending_limit_usd", sa.Float(), nullable=True))
        batch.add_column(sa.Column("monthly_token_limit", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("monthly_request_limit", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("daily_request_limit", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("per_request_input_token_cap", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("per_request_output_token_cap", sa.Integer(), nullable=True))
        batch.add_column(
            sa.Column(
                "warning_threshold_percent",
                sa.Integer(),
                nullable=False,
                server_default="80",
            )
        )
        batch.add_column(
            sa.Column(
                "critical_threshold_percent",
                sa.Integer(),
                nullable=False,
                server_default="95",
            )
        )
    # Use a bound boolean. A literal ``1`` is accepted by SQLite but is not a
    # valid assignment to a PostgreSQL BOOLEAN column.
    op.execute(
        sa.text(
            "UPDATE ai_usage_policies SET hard_limit_enabled = :enabled "
            "WHERE monthly_spending_limit_usd IS NOT NULL"
        ).bindparams(enabled=True)
    )

    with op.batch_alter_table("ai_usage_records") as batch:
        batch.add_column(sa.Column("usage_measurement", sa.String(30), nullable=True))
        batch.add_column(sa.Column("reservation_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("reserved_cost_usd", sa.Float(), nullable=True))
        batch.add_column(sa.Column("pricing_catalog_version", sa.String(80), nullable=True))
        batch.add_column(sa.Column("pricing_effective_date", sa.String(20), nullable=True))
    op.create_index(
        "ix_ai_usage_records_reservation_id",
        "ai_usage_records",
        ["reservation_id"],
    )

    op.create_table(
        "ai_usage_reservations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("provider_key", sa.String(40), nullable=False),
        sa.Column("model_id", sa.String(120), nullable=False),
        sa.Column("request_source", sa.String(80), nullable=False, server_default="nova"),
        sa.Column("request_type", sa.String(40), nullable=True),
        sa.Column("context_category", sa.String(40), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="reserved"),
        sa.Column("reserved_input_tokens", sa.Integer(), nullable=True),
        sa.Column("reserved_output_tokens", sa.Integer(), nullable=True),
        sa.Column("reserved_total_tokens", sa.Integer(), nullable=True),
        sa.Column("reserved_cost_usd", sa.Float(), nullable=True),
        sa.Column("pricing_catalog_version", sa.String(80), nullable=True),
        sa.Column("pricing_effective_date", sa.String(20), nullable=True),
        sa.Column(
            "usage_record_id",
            sa.Integer(),
            sa.ForeignKey("ai_usage_records.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("settled_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_ai_usage_reservations_workspace_status_created",
        "ai_usage_reservations",
        ["workspace_id", "status", "created_at"],
    )
    op.create_index(
        "ix_ai_usage_reservations_workspace_user_created",
        "ai_usage_reservations",
        ["workspace_id", "user_id", "created_at"],
    )
    op.create_index(
        "ix_ai_usage_reservations_workspace_provider_created",
        "ai_usage_reservations",
        ["workspace_id", "provider_key", "created_at"],
    )

    op.create_table(
        "ai_usage_alerts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("period_start", sa.DateTime(), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("scope_key", sa.String(120), nullable=False, server_default=""),
        sa.Column("threshold_percent", sa.Integer(), nullable=False),
        sa.Column("triggered_at", sa.DateTime(), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.UniqueConstraint(
            "workspace_id",
            "period_start",
            "scope",
            "scope_key",
            "threshold_percent",
            name="uq_ai_usage_alerts_workspace_period_scope_threshold",
        ),
    )
    op.create_index(
        "ix_ai_usage_alerts_workspace_period",
        "ai_usage_alerts",
        ["workspace_id", "period_start"],
    )

    op.create_table(
        "ai_evaluation_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider_key", sa.String(40), nullable=False),
        sa.Column("model_id", sa.String(120), nullable=False),
        sa.Column("dataset_version", sa.String(80), nullable=False),
        sa.Column("prompt_version", sa.String(80), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False, server_default="live"),
        sa.Column("status", sa.String(30), nullable=False, server_default="running"),
        sa.Column("scenario_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("passed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("success_rate", sa.Float(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
        sa.Column("latency_ms_avg", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(80), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column(
            "created_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_ai_evaluation_runs_workspace_created",
        "ai_evaluation_runs",
        ["workspace_id", "created_at"],
    )
    op.create_index(
        "ix_ai_evaluation_runs_workspace_provider_model",
        "ai_evaluation_runs",
        ["workspace_id", "provider_key", "model_id"],
    )

    op.create_table(
        "ai_evaluation_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "run_id",
            sa.Integer(),
            sa.ForeignKey("ai_evaluation_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("scenario_key", sa.String(80), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("checks_json", sa.Text(), nullable=True),
        sa.Column("response_text", sa.Text(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
        sa.Column("tool_call_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_ai_evaluation_results_run",
        "ai_evaluation_results",
        ["run_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_ai_evaluation_results_run", table_name="ai_evaluation_results")
    op.drop_table("ai_evaluation_results")
    op.drop_index(
        "ix_ai_evaluation_runs_workspace_provider_model",
        table_name="ai_evaluation_runs",
    )
    op.drop_index(
        "ix_ai_evaluation_runs_workspace_created",
        table_name="ai_evaluation_runs",
    )
    op.drop_table("ai_evaluation_runs")
    op.drop_index("ix_ai_usage_alerts_workspace_period", table_name="ai_usage_alerts")
    op.drop_table("ai_usage_alerts")
    op.drop_index(
        "ix_ai_usage_reservations_workspace_provider_created",
        table_name="ai_usage_reservations",
    )
    op.drop_index(
        "ix_ai_usage_reservations_workspace_user_created",
        table_name="ai_usage_reservations",
    )
    op.drop_index(
        "ix_ai_usage_reservations_workspace_status_created",
        table_name="ai_usage_reservations",
    )
    op.drop_table("ai_usage_reservations")
    op.drop_index("ix_ai_usage_records_reservation_id", table_name="ai_usage_records")

    with op.batch_alter_table("ai_usage_records") as batch:
        batch.drop_column("pricing_effective_date")
        batch.drop_column("pricing_catalog_version")
        batch.drop_column("reserved_cost_usd")
        batch.drop_column("reservation_id")
        batch.drop_column("usage_measurement")

    with op.batch_alter_table("ai_usage_policies") as batch:
        batch.drop_column("critical_threshold_percent")
        batch.drop_column("warning_threshold_percent")
        batch.drop_column("per_request_output_token_cap")
        batch.drop_column("per_request_input_token_cap")
        batch.drop_column("daily_request_limit")
        batch.drop_column("monthly_request_limit")
        batch.drop_column("monthly_token_limit")
        batch.drop_column("daily_spending_limit_usd")
        batch.drop_column("per_user_monthly_limit_usd")
        batch.drop_column("provider_limits_json")
