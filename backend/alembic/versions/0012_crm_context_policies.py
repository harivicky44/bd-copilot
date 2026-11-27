"""CRM context policies and AI request metadata

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-27

Adds workspace/provider CRM-context approvals, an optional Anthropic workspace
identifier, and bounded request-attribution fields. No CRM record is rewritten.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0012"
down_revision: Union[str, None] = "0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("ai_provider_credentials") as batch:
        batch.add_column(sa.Column("external_workspace_id", sa.String(120), nullable=True))

    with op.batch_alter_table("ai_usage_records") as batch:
        batch.add_column(sa.Column("request_type", sa.String(40), nullable=True))
        batch.add_column(sa.Column("context_category", sa.String(40), nullable=True))
        batch.add_column(sa.Column("crm_record_count", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("tool_call_count", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("duration_ms", sa.Integer(), nullable=True))

    op.create_table(
        "ai_crm_context_policies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider_key", sa.String(40), nullable=False),
        sa.Column("policy_version", sa.String(80), nullable=False),
        sa.Column("approved_models_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("crm_context_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("terms_acknowledged_at", sa.DateTime(), nullable=True),
        sa.Column("retention_acknowledged_at", sa.DateTime(), nullable=True),
        sa.Column("paid_tier_acknowledged_at", sa.DateTime(), nullable=True),
        sa.Column("model_retention_acknowledged_at", sa.DateTime(), nullable=True),
        sa.Column("approved_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("updated_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint(
            "workspace_id",
            "provider_key",
            name="uq_ai_crm_context_policies_workspace_provider",
        ),
    )
    op.create_index(
        "ix_ai_crm_context_policies_workspace_enabled",
        "ai_crm_context_policies",
        ["workspace_id", "crm_context_enabled"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_ai_crm_context_policies_workspace_enabled",
        table_name="ai_crm_context_policies",
    )
    op.drop_table("ai_crm_context_policies")

    with op.batch_alter_table("ai_usage_records") as batch:
        batch.drop_column("duration_ms")
        batch.drop_column("tool_call_count")
        batch.drop_column("crm_record_count")
        batch.drop_column("context_category")
        batch.drop_column("request_type")

    with op.batch_alter_table("ai_provider_credentials") as batch:
        batch.drop_column("external_workspace_id")
