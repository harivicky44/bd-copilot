"""measurable goals and individual ownership

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-27

Adds only the fields needed for calculated goals: descriptions, custom period
bounds, optional individual owner and archive metadata. Existing goal targets,
periods, units and legacy current_value are preserved. No actual progress is
backfilled or inferred.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("goals") as batch:
        # Replace workspace-only goal-key uniqueness with separate uniqueness for
        # shared goals (owner IS NULL) and individual goals (owner IS NOT NULL).
        batch.drop_constraint("uq_goals_workspace_goal_key", type_="unique")
        batch.add_column(sa.Column("description", sa.Text(), nullable=True))
        batch.add_column(sa.Column("start_date", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("end_date", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("owner_user_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("archived_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("archived_by_user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_goals_owner_user_id",
            "users",
            ["owner_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "fk_goals_archived_by_user_id",
            "users",
            ["archived_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index(
            "ix_goals_workspace_owner",
            ["workspace_id", "owner_user_id"],
            unique=False,
        )
        batch.create_index(
            "ix_goals_workspace_active",
            ["workspace_id", "is_active"],
            unique=False,
        )
    op.create_index(
        "uq_goals_workspace_goal_key_shared",
        "goals",
        ["workspace_id", "goal_key"],
        unique=True,
        sqlite_where=sa.text("owner_user_id IS NULL"),
        postgresql_where=sa.text("owner_user_id IS NULL"),
    )
    op.create_index(
        "uq_goals_workspace_goal_key_owner",
        "goals",
        ["workspace_id", "goal_key", "owner_user_id"],
        unique=True,
        sqlite_where=sa.text("owner_user_id IS NOT NULL"),
        postgresql_where=sa.text("owner_user_id IS NOT NULL"),
    )


def downgrade() -> None:
    duplicate = op.get_bind().execute(
        sa.text(
            "SELECT workspace_id, goal_key FROM goals "
            "GROUP BY workspace_id, goal_key HAVING COUNT(*) > 1 LIMIT 1"
        )
    ).first()
    if duplicate:
        raise RuntimeError(
            "Cannot downgrade measurable goals while multiple goals share "
            f"workspace {duplicate[0]} and key {duplicate[1]!r}. "
            "Archive or merge duplicates first."
        )
    op.drop_index("uq_goals_workspace_goal_key_owner", table_name="goals")
    op.drop_index("uq_goals_workspace_goal_key_shared", table_name="goals")
    with op.batch_alter_table("goals") as batch:
        batch.drop_index("ix_goals_workspace_active")
        batch.drop_index("ix_goals_workspace_owner")
        batch.drop_constraint("fk_goals_archived_by_user_id", type_="foreignkey")
        batch.drop_constraint("fk_goals_owner_user_id", type_="foreignkey")
        batch.create_unique_constraint(
            "uq_goals_workspace_goal_key",
            ["workspace_id", "goal_key"],
        )
        batch.drop_column("archived_by_user_id")
        batch.drop_column("archived_at")
        batch.drop_column("owner_user_id")
        batch.drop_column("end_date")
        batch.drop_column("start_date")
        batch.drop_column("description")
