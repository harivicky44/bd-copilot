"""Record the user who supplied or updated field-level provenance

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-28

Null for legacy provenance rows. New user-entered and imported values can
identify the actor without overloading the external-verification fields.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0015"
down_revision: Union[str, None] = "0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("data_provenance") as batch:
        batch.add_column(sa.Column("updated_by_user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_data_provenance_updated_by_user_id",
            "users",
            ["updated_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("data_provenance") as batch:
        batch.drop_constraint(
            "fk_data_provenance_updated_by_user_id",
            type_="foreignkey",
        )
        batch.drop_column("updated_by_user_id")
