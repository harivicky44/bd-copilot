"""Gemini verification state and nullable usage measurements

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-27

Adds provider verification metadata and allows usage token fields to be NULL
when the provider does not report them. No CRM table or record is rewritten.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0009"
down_revision: Union[str, None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("ai_provider_credentials") as batch:
        batch.add_column(
            sa.Column(
                "verification_status",
                sa.String(length=30),
                nullable=False,
                server_default="unverified",
            )
        )
        batch.add_column(sa.Column("verification_checked_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("verification_model", sa.String(length=120), nullable=True))
        batch.add_column(
            sa.Column("verification_request_id", sa.String(length=255), nullable=True)
        )
        batch.add_column(
            sa.Column("verification_error_code", sa.String(length=80), nullable=True)
        )
        batch.add_column(
            sa.Column("verification_error_message", sa.String(length=500), nullable=True)
        )

    with op.batch_alter_table("ai_usage_records") as batch:
        for column in (
            "input_tokens",
            "output_tokens",
            "cached_input_tokens",
            "total_tokens",
        ):
            batch.alter_column(
                column,
                existing_type=sa.Integer(),
                nullable=True,
                server_default=None,
            )


def downgrade() -> None:
    for column in (
        "input_tokens",
        "output_tokens",
        "cached_input_tokens",
        "total_tokens",
    ):
        op.execute(
            f"UPDATE ai_usage_records SET {column} = 0 WHERE {column} IS NULL"
        )
    with op.batch_alter_table("ai_usage_records") as batch:
        for column in (
            "input_tokens",
            "output_tokens",
            "cached_input_tokens",
            "total_tokens",
        ):
            batch.alter_column(
                column,
                existing_type=sa.Integer(),
                nullable=False,
                server_default="0",
            )

    with op.batch_alter_table("ai_provider_credentials") as batch:
        batch.drop_column("verification_error_message")
        batch.drop_column("verification_error_code")
        batch.drop_column("verification_request_id")
        batch.drop_column("verification_model")
        batch.drop_column("verification_checked_at")
        batch.drop_column("verification_status")
