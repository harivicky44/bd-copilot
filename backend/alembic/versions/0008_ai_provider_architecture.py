"""AI provider credentials, usage records and spending policy

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-27

Adds the Phase 3A provider-neutral AI architecture. Credentials are stored only
as authenticated ciphertext; the encryption key ring remains outside the
database. No CRM rows are rewritten and no provider API is called.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0008"
down_revision: Union[str, None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ai_provider_credentials",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider_key", sa.String(length=40), nullable=False),
        sa.Column("encrypted_secret", sa.Text(), nullable=True),
        sa.Column("encryption_key_version", sa.Integer(), nullable=True),
        sa.Column(
            "is_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "allowed_models_json",
            sa.Text(),
            nullable=False,
            server_default="[]",
        ),
        sa.Column(
            "created_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "updated_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint(
            "workspace_id",
            "provider_key",
            name="uq_ai_provider_credentials_workspace_provider",
        ),
    )
    op.create_index(
        "ix_ai_provider_credentials_workspace_enabled",
        "ai_provider_credentials",
        ["workspace_id", "is_enabled"],
        unique=False,
    )

    op.create_table(
        "ai_usage_records",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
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
        sa.Column("provider_key", sa.String(length=40), nullable=False),
        sa.Column("model_id", sa.String(length=120), nullable=False),
        sa.Column(
            "request_source",
            sa.String(length=80),
            nullable=False,
            server_default="nova",
        ),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "cached_input_tokens",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=30),
            nullable=False,
            server_default="success",
        ),
        sa.Column("provider_request_id", sa.String(length=255), nullable=True),
        sa.Column("usage_metadata_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_ai_usage_records_workspace_created",
        "ai_usage_records",
        ["workspace_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_ai_usage_records_workspace_provider_created",
        "ai_usage_records",
        ["workspace_id", "provider_key", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_ai_usage_records_workspace_user_created",
        "ai_usage_records",
        ["workspace_id", "user_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "ai_usage_policies",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("monthly_spending_limit_usd", sa.Float(), nullable=True),
        sa.Column(
            "currency",
            sa.String(length=3),
            nullable=False,
            server_default="USD",
        ),
        sa.Column(
            "hard_limit_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "created_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "updated_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("ai_usage_policies")
    op.drop_index(
        "ix_ai_usage_records_workspace_user_created",
        table_name="ai_usage_records",
    )
    op.drop_index(
        "ix_ai_usage_records_workspace_provider_created",
        table_name="ai_usage_records",
    )
    op.drop_index(
        "ix_ai_usage_records_workspace_created",
        table_name="ai_usage_records",
    )
    op.drop_table("ai_usage_records")
    op.drop_index(
        "ix_ai_provider_credentials_workspace_enabled",
        table_name="ai_provider_credentials",
    )
    op.drop_table("ai_provider_credentials")
