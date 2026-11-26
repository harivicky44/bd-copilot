"""opportunity, task and activity workflow completion

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-26

Adds the minimum workflow data required by Phase 2D:
  * opportunity currency, outcome and soft-delete fields;
  * an immutable opportunity history table;
  * task/activity opportunity links and soft-delete retention fields.

Existing values are preserved. Legacy opportunities receive an honest snapshot
history row; no previous stage is invented. No default currency is fabricated.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("opportunities") as batch:
        batch.add_column(sa.Column("currency", sa.String(length=3), nullable=True))
        batch.add_column(sa.Column("outcome_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("outcome_reason", sa.Text(), nullable=True))
        batch.add_column(sa.Column("outcome_by_user_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("deleted_by_user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_opportunities_outcome_by_user_id",
            "users",
            ["outcome_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "fk_opportunities_deleted_by_user_id",
            "users",
            ["deleted_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index(
            "ix_opportunities_workspace_owner",
            ["workspace_id", "owner_id"],
            unique=False,
        )
        batch.create_index(
            "ix_opportunities_workspace_currency",
            ["workspace_id", "currency"],
            unique=False,
        )
        batch.create_index(
            "ix_opportunities_workspace_deleted",
            ["workspace_id", "deleted_at"],
            unique=False,
        )

    with op.batch_alter_table("tasks") as batch:
        batch.add_column(sa.Column("opportunity_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("deleted_by_user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_tasks_opportunity_id",
            "opportunities",
            ["opportunity_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "fk_tasks_deleted_by_user_id",
            "users",
            ["deleted_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index(
            "ix_tasks_workspace_opportunity",
            ["workspace_id", "opportunity_id"],
            unique=False,
        )
        batch.create_index(
            "ix_tasks_workspace_deleted",
            ["workspace_id", "deleted_at"],
            unique=False,
        )

    with op.batch_alter_table("activities") as batch:
        batch.add_column(sa.Column("opportunity_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("deleted_by_user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_activities_opportunity_id",
            "opportunities",
            ["opportunity_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "fk_activities_deleted_by_user_id",
            "users",
            ["deleted_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index(
            "ix_activities_workspace_opportunity",
            ["workspace_id", "opportunity_id"],
            unique=False,
        )
        batch.create_index(
            "ix_activities_workspace_deleted",
            ["workspace_id", "deleted_at"],
            unique=False,
        )

    op.create_table(
        "opportunity_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("opportunity_id", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("from_stage", sa.String(length=100), nullable=True),
        sa.Column("to_stage", sa.String(length=100), nullable=True),
        sa.Column("from_status", sa.String(length=50), nullable=True),
        sa.Column("to_status", sa.String(length=50), nullable=True),
        sa.Column("outcome_reason", sa.Text(), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("occurred_at", sa.DateTime(), nullable=True),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["opportunity_id"],
            ["opportunities.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_opportunity_history_workspace_opportunity",
        "opportunity_history",
        ["workspace_id", "opportunity_id", "occurred_at"],
        unique=False,
    )
    op.create_index(
        "ix_opportunity_history_workspace_event",
        "opportunity_history",
        ["workspace_id", "event_type"],
        unique=False,
    )

    connection = op.get_bind()
    connection.execute(
        sa.text(
            """
            INSERT INTO opportunity_history (
                workspace_id, opportunity_id, event_type,
                from_stage, to_stage, from_status, to_status,
                outcome_reason, note, occurred_at, actor_user_id, created_at
            )
            SELECT
                workspace_id, id, 'legacy_snapshot',
                NULL, stage, NULL, status,
                NULL,
                'State observed at Phase 2D migration; prior transitions are unknown.',
                COALESCE(updated_at, created_at, CURRENT_TIMESTAMP),
                created_by_user_id,
                CURRENT_TIMESTAMP
            FROM opportunities
            WHERE stage IS NOT NULL OR status IS NOT NULL
            """
        )
    )


def downgrade() -> None:
    op.drop_index(
        "ix_opportunity_history_workspace_event",
        table_name="opportunity_history",
    )
    op.drop_index(
        "ix_opportunity_history_workspace_opportunity",
        table_name="opportunity_history",
    )
    op.drop_table("opportunity_history")

    with op.batch_alter_table("activities") as batch:
        batch.drop_index("ix_activities_workspace_deleted")
        batch.drop_index("ix_activities_workspace_opportunity")
        batch.drop_constraint("fk_activities_deleted_by_user_id", type_="foreignkey")
        batch.drop_constraint("fk_activities_opportunity_id", type_="foreignkey")
        batch.drop_column("deleted_by_user_id")
        batch.drop_column("deleted_at")
        batch.drop_column("opportunity_id")

    with op.batch_alter_table("tasks") as batch:
        batch.drop_index("ix_tasks_workspace_deleted")
        batch.drop_index("ix_tasks_workspace_opportunity")
        batch.drop_constraint("fk_tasks_deleted_by_user_id", type_="foreignkey")
        batch.drop_constraint("fk_tasks_opportunity_id", type_="foreignkey")
        batch.drop_column("deleted_by_user_id")
        batch.drop_column("deleted_at")
        batch.drop_column("opportunity_id")

    with op.batch_alter_table("opportunities") as batch:
        batch.drop_index("ix_opportunities_workspace_deleted")
        batch.drop_index("ix_opportunities_workspace_currency")
        batch.drop_index("ix_opportunities_workspace_owner")
        batch.drop_constraint(
            "fk_opportunities_deleted_by_user_id",
            type_="foreignkey",
        )
        batch.drop_constraint(
            "fk_opportunities_outcome_by_user_id",
            type_="foreignkey",
        )
        batch.drop_column("deleted_by_user_id")
        batch.drop_column("deleted_at")
        batch.drop_column("outcome_by_user_id")
        batch.drop_column("outcome_reason")
        batch.drop_column("outcome_at")
        batch.drop_column("currency")
