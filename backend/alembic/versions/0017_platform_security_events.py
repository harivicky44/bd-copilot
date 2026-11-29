"""platform security events for account lifecycle and operator actions

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-29

Adds an append-only, platform-level security event record for actions that may
not have an authenticated workspace user, such as operator CLI commands and
initial Owner bootstrap. It is intentionally separate from workspace audit
events so ordinary workspace members cannot read operator records.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0017"
down_revision: Union[str, None] = "0016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "platform_security_events",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("actor_type", sa.String(length=20), nullable=False),
        sa.Column(
            "actor_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("operator_label", sa.String(length=120), nullable=True),
        sa.Column(
            "target_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "actor_type IN ('user', 'operator', 'system')",
            name="ck_platform_security_events_actor_type",
        ),
        sa.CheckConstraint(
            "source IN ('api', 'cli', 'system')",
            name="ck_platform_security_events_source",
        ),
    )
    op.create_index(
        "ix_platform_security_events_type_created",
        "platform_security_events",
        ["event_type", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_platform_security_events_target_created",
        "platform_security_events",
        ["target_user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_platform_security_events_operator_created",
        "platform_security_events",
        ["operator_label", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_platform_security_events_operator_created",
        table_name="platform_security_events",
    )
    op.drop_index(
        "ix_platform_security_events_target_created",
        table_name="platform_security_events",
    )
    op.drop_index(
        "ix_platform_security_events_type_created",
        table_name="platform_security_events",
    )
    op.drop_table("platform_security_events")
