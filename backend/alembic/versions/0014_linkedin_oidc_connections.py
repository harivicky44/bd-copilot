"""LinkedIn OpenID Connect transactions and encrypted connections

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-28

Adds only LinkedIn OIDC connection state. No CRM record is created, rewritten
or linked. Tokens are stored as encrypted envelopes; no profile claim or picture
is persisted.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0014"
down_revision: Union[str, None] = "0013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "linkedin_oauth_transactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("user_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("client_id", sa.String(255), nullable=False),
        sa.Column("redirect_uri", sa.String(2048), nullable=False),
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("nonce", sa.String(128), nullable=False),
        sa.Column("code_verifier_encrypted", sa.Text(), nullable=True),
        sa.Column("code_verifier_key_version", sa.Integer(), nullable=True),
        sa.Column("scopes", sa.String(300), nullable=False),
        sa.Column("consent_version", sa.String(80), nullable=False),
        sa.Column("consented_at", sa.DateTime(), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("error_code", sa.String(80), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("consumed_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint(
            "state_hash",
            name="uq_linkedin_oauth_transactions_state_hash",
        ),
    )
    op.create_index(
        "ix_linkedin_oauth_transactions_session_status",
        "linkedin_oauth_transactions",
        ["session_id", "status"],
    )
    op.create_index(
        "ix_linkedin_oauth_transactions_workspace_user_created",
        "linkedin_oauth_transactions",
        ["workspace_id", "user_id", "created_at"],
    )

    op.create_table(
        "linkedin_connections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider_subject", sa.String(255), nullable=False),
        sa.Column("scopes", sa.String(300), nullable=False),
        sa.Column(
            "token_type",
            sa.String(40),
            nullable=False,
            server_default="Bearer",
        ),
        sa.Column("access_token_encrypted", sa.Text(), nullable=False),
        sa.Column("access_token_key_version", sa.Integer(), nullable=False),
        sa.Column("refresh_token_encrypted", sa.Text(), nullable=True),
        sa.Column("refresh_token_key_version", sa.Integer(), nullable=True),
        sa.Column("access_token_expires_at", sa.DateTime(), nullable=True),
        sa.Column("refresh_token_expires_at", sa.DateTime(), nullable=True),
        sa.Column("consent_version", sa.String(80), nullable=False),
        sa.Column("consented_at", sa.DateTime(), nullable=False),
        sa.Column("connected_at", sa.DateTime(), nullable=False),
        sa.Column("last_verified_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint(
            "workspace_id",
            "user_id",
            name="uq_linkedin_connections_workspace_user",
        ),
        sa.UniqueConstraint(
            "workspace_id",
            "provider_subject",
            name="uq_linkedin_connections_workspace_subject",
        ),
    )
    op.create_index(
        "ix_linkedin_connections_workspace_created",
        "linkedin_connections",
        ["workspace_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("linkedin_connections")
    op.drop_table("linkedin_oauth_transactions")
