"""transactional email outbox, verification tokens and pending email

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-29

Adds the durable email outbox, shared request cooldowns, email verification
binding metadata and pending email-change state. Bearer links live only in the
encrypted outbox payload; UserToken/WorkspaceInvitation retain hashes.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0018"
down_revision: Union[str, None] = "0017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("pending_email", sa.String(length=255), nullable=True))
    op.create_index(
        "uq_users_pending_email",
        "users",
        ["pending_email"],
        unique=True,
        sqlite_where=sa.text("pending_email IS NOT NULL"),
        postgresql_where=sa.text("pending_email IS NOT NULL"),
    )

    with op.batch_alter_table("user_tokens") as batch:
        batch.add_column(
            sa.Column("email_normalized", sa.String(length=255), nullable=True)
        )

    op.create_table(
        "email_outbox",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "invitation_id",
            sa.Integer(),
            sa.ForeignKey("workspace_invitations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "target_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("recipient_email", sa.String(length=255), nullable=False),
        sa.Column("template_type", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(), nullable=True),
        sa.Column("processing_started_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("last_error_category", sa.String(length=60), nullable=True),
        sa.Column("deduplication_key", sa.String(length=160), nullable=True),
        sa.Column("encrypted_payload", sa.Text(), nullable=True),
        sa.Column("encryption_key_version", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'sent', 'retry_scheduled', "
            "'failed', 'cancelled')",
            name="ck_email_outbox_status",
        ),
    )
    op.create_index(
        "ix_email_outbox_status_next",
        "email_outbox",
        ["status", "next_attempt_at"],
        unique=False,
    )
    op.create_index(
        "ix_email_outbox_recipient_created",
        "email_outbox",
        ["recipient_email", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_email_outbox_invitation_status",
        "email_outbox",
        ["invitation_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_email_outbox_dedupe_status",
        "email_outbox",
        ["deduplication_key", "status"],
        unique=False,
    )

    op.create_table(
        "email_request_cooldowns",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("key", sa.String(length=160), nullable=False),
        sa.Column("last_requested_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "key",
            name="uq_email_request_cooldowns_key",
        ),
    )
    op.create_index(
        "ix_email_request_cooldowns_last_requested",
        "email_request_cooldowns",
        ["last_requested_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_email_request_cooldowns_last_requested",
        table_name="email_request_cooldowns",
    )
    op.drop_table("email_request_cooldowns")
    op.drop_index("ix_email_outbox_dedupe_status", table_name="email_outbox")
    op.drop_index("ix_email_outbox_invitation_status", table_name="email_outbox")
    op.drop_index("ix_email_outbox_recipient_created", table_name="email_outbox")
    op.drop_index("ix_email_outbox_status_next", table_name="email_outbox")
    op.drop_table("email_outbox")
    with op.batch_alter_table("user_tokens") as batch:
        batch.drop_column("email_normalized")
    op.drop_index("uq_users_pending_email", table_name="users")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("pending_email")
