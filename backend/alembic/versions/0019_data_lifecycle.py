"""data exports, staged deletion, holds and retention policies

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0019"
down_revision: Union[str, None] = "0018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("deletion_requested_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("anonymized_at", sa.DateTime(), nullable=True))

    with op.batch_alter_table("workspaces") as batch:
        batch.add_column(sa.Column("deletion_requested_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("deletion_scheduled_for", sa.DateTime(), nullable=True))
        batch.add_column(
            sa.Column(
                "deletion_requested_by_user_id",
                sa.Integer(),
                sa.ForeignKey(
                    "users.id",
                    ondelete="SET NULL",
                    name="fk_workspaces_deletion_requested_by_user_id",
                ),
                nullable=True,
            )
        )
        batch.add_column(sa.Column("deletion_reason", sa.String(length=500), nullable=True))
        batch.add_column(sa.Column("deletion_cancelled_at", sa.DateTime(), nullable=True))

    op.create_table(
        "data_exports",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("export_id", sa.String(length=64), nullable=False),
        sa.Column("scope", sa.String(length=20), nullable=False),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "requested_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "account_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("format_version", sa.String(length=20), nullable=False),
        sa.Column("artifact_filename", sa.String(length=255), nullable=True),
        sa.Column("artifact_sha256", sa.String(length=64), nullable=True),
        sa.Column("artifact_size", sa.Integer(), nullable=True),
        sa.Column("encryption_key_version", sa.Integer(), nullable=True),
        sa.Column("counts_json", sa.Text(), nullable=True),
        sa.Column("failure_code", sa.String(length=80), nullable=True),
        sa.Column("failure_message", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("downloaded_at", sa.DateTime(), nullable=True),
        sa.Column("download_count", sa.Integer(), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "scope IN ('workspace', 'account')",
            name="ck_data_exports_scope",
        ),
        sa.CheckConstraint(
            "status IN ('processing', 'completed', 'failed', 'cancelled', 'expired')",
            name="ck_data_exports_status",
        ),
        sa.UniqueConstraint("export_id", name="uq_data_exports_export_id"),
    )
    op.create_index("ix_data_exports_export_id", "data_exports", ["export_id"])
    op.create_index(
        "ix_data_exports_workspace_created",
        "data_exports",
        ["workspace_id", "created_at"],
    )
    op.create_index(
        "ix_data_exports_account_created",
        "data_exports",
        ["account_user_id", "created_at"],
    )
    op.create_index(
        "uq_data_exports_active_workspace",
        "data_exports",
        ["workspace_id"],
        unique=True,
        sqlite_where=sa.text("status = 'processing' AND workspace_id IS NOT NULL"),
        postgresql_where=sa.text("status = 'processing' AND workspace_id IS NOT NULL"),
    )
    op.create_index(
        "uq_data_exports_active_account",
        "data_exports",
        ["account_user_id"],
        unique=True,
        sqlite_where=sa.text("status = 'processing' AND account_user_id IS NOT NULL"),
        postgresql_where=sa.text("status = 'processing' AND account_user_id IS NOT NULL"),
    )

    op.create_table(
        "deletion_requests",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("scope", sa.String(length=20), nullable=False),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "target_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "requested_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("impact_json", sa.Text(), nullable=True),
        sa.Column("requested_at", sa.DateTime(), nullable=False),
        sa.Column("grace_until", sa.DateTime(), nullable=True),
        sa.Column("executed_at", sa.DateTime(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(), nullable=True),
        sa.Column("failure_code", sa.String(length=80), nullable=True),
        sa.Column("failure_message", sa.String(length=300), nullable=True),
        sa.CheckConstraint(
            "scope IN ('workspace', 'account')",
            name="ck_deletion_requests_scope",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'cancelled', 'completed', 'failed')",
            name="ck_deletion_requests_status",
        ),
        sa.UniqueConstraint("request_id", name="uq_deletion_requests_request_id"),
    )
    op.create_index("ix_deletion_requests_request_id", "deletion_requests", ["request_id"])
    op.create_index(
        "ix_deletion_requests_workspace_status",
        "deletion_requests",
        ["workspace_id", "status"],
    )
    op.create_index(
        "ix_deletion_requests_user_status",
        "deletion_requests",
        ["target_user_id", "status"],
    )
    op.create_index(
        "uq_deletion_requests_pending_workspace",
        "deletion_requests",
        ["workspace_id"],
        unique=True,
        sqlite_where=sa.text("status = 'pending' AND workspace_id IS NOT NULL"),
        postgresql_where=sa.text("status = 'pending' AND workspace_id IS NOT NULL"),
    )
    op.create_index(
        "uq_deletion_requests_pending_account",
        "deletion_requests",
        ["target_user_id"],
        unique=True,
        sqlite_where=sa.text(
            "scope = 'account' AND status = 'pending' AND target_user_id IS NOT NULL"
        ),
        postgresql_where=sa.text(
            "scope = 'account' AND status = 'pending' AND target_user_id IS NOT NULL"
        ),
    )

    op.create_table(
        "data_holds",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("hold_id", sa.String(length=64), nullable=False),
        sa.Column("scope", sa.String(length=20), nullable=False),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "target_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_by_operator", sa.String(length=120), nullable=True),
        sa.Column("released_by_operator", sa.String(length=120), nullable=True),
        sa.Column("release_reason", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("released_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "scope IN ('workspace', 'account')",
            name="ck_data_holds_scope",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'released')",
            name="ck_data_holds_status",
        ),
        sa.UniqueConstraint("hold_id", name="uq_data_holds_hold_id"),
    )
    op.create_index("ix_data_holds_hold_id", "data_holds", ["hold_id"])
    op.create_index(
        "ix_data_holds_workspace_status",
        "data_holds",
        ["workspace_id", "status"],
    )
    op.create_index(
        "ix_data_holds_user_status",
        "data_holds",
        ["target_user_id", "status"],
    )

    op.create_table(
        "retention_policies",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("category", sa.String(length=60), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("retention_days", sa.Integer(), nullable=True),
        sa.Column("minimum_retained", sa.Integer(), nullable=False),
        sa.Column(
            "updated_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("category", name="uq_retention_policies_category"),
    )
    op.create_index(
        "ix_retention_policies_category",
        "retention_policies",
        ["category"],
    )
    op.create_index(
        "ix_retention_policies_enabled",
        "retention_policies",
        ["enabled"],
    )


def downgrade() -> None:
    op.drop_index("ix_retention_policies_enabled", table_name="retention_policies")
    op.drop_index("ix_retention_policies_category", table_name="retention_policies")
    op.drop_table("retention_policies")

    op.drop_index("ix_data_holds_user_status", table_name="data_holds")
    op.drop_index("ix_data_holds_workspace_status", table_name="data_holds")
    op.drop_index("ix_data_holds_hold_id", table_name="data_holds")
    op.drop_table("data_holds")

    op.drop_index(
        "uq_deletion_requests_pending_account", table_name="deletion_requests"
    )
    op.drop_index(
        "uq_deletion_requests_pending_workspace", table_name="deletion_requests"
    )
    op.drop_index("ix_deletion_requests_user_status", table_name="deletion_requests")
    op.drop_index(
        "ix_deletion_requests_workspace_status", table_name="deletion_requests"
    )
    op.drop_index("ix_deletion_requests_request_id", table_name="deletion_requests")
    op.drop_table("deletion_requests")

    op.drop_index("uq_data_exports_active_account", table_name="data_exports")
    op.drop_index("uq_data_exports_active_workspace", table_name="data_exports")
    op.drop_index("ix_data_exports_account_created", table_name="data_exports")
    op.drop_index("ix_data_exports_workspace_created", table_name="data_exports")
    op.drop_index("ix_data_exports_export_id", table_name="data_exports")
    op.drop_table("data_exports")

    with op.batch_alter_table("workspaces") as batch:
        batch.drop_column("deletion_cancelled_at")
        batch.drop_column("deletion_reason")
        batch.drop_column("deletion_requested_by_user_id")
        batch.drop_column("deletion_scheduled_for")
        batch.drop_column("deletion_requested_at")

    with op.batch_alter_table("users") as batch:
        batch.drop_column("anonymized_at")
        batch.drop_column("deletion_requested_at")
