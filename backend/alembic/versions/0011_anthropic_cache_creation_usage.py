"""Anthropic cache-creation token usage

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-27

Adds a nullable provider-reported prompt-cache write measurement. Existing
``cached_input_tokens`` continues to represent cache reads. No CRM record or
existing usage measurement is rewritten.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0011"
down_revision: Union[str, None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("ai_usage_records") as batch:
        batch.add_column(
            sa.Column("cache_creation_input_tokens", sa.Integer(), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("ai_usage_records") as batch:
        batch.drop_column("cache_creation_input_tokens")
