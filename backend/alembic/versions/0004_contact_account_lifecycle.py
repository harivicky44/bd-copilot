"""contact and account lifecycle soft deletion

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-26

Adds reversible soft-deletion markers to companies and leads. Existing rows are
preserved with ``deleted_at = NULL``. No unique constraints are introduced
because existing workspace data may contain legitimate duplicates; duplicate
checks are enforced in the application layer instead.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("companies") as batch:
        batch.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("deleted_by_user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_companies_deleted_by_user_id",
            "users",
            ["deleted_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index(
            "ix_companies_workspace_deleted",
            ["workspace_id", "deleted_at"],
            unique=False,
        )

    with op.batch_alter_table("leads") as batch:
        batch.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("deleted_by_user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_leads_deleted_by_user_id",
            "users",
            ["deleted_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index(
            "ix_leads_workspace_deleted",
            ["workspace_id", "deleted_at"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("leads") as batch:
        batch.drop_index("ix_leads_workspace_deleted")
        batch.drop_constraint("fk_leads_deleted_by_user_id", type_="foreignkey")
        batch.drop_column("deleted_by_user_id")
        batch.drop_column("deleted_at")

    with op.batch_alter_table("companies") as batch:
        batch.drop_index("ix_companies_workspace_deleted")
        batch.drop_constraint(
            "fk_companies_deleted_by_user_id",
            type_="foreignkey",
        )
        batch.drop_column("deleted_by_user_id")
        batch.drop_column("deleted_at")
