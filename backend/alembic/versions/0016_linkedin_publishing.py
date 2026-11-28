"""LinkedIn publishing consent state and safe publication metadata

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-28

Adds the explicit publishing-scope transaction purpose, connection-scoped
sharing state and a metadata-only publishing history. Post content and provider
response bodies are not stored.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0016"
down_revision: Union[str, None] = "0015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("linkedin_oauth_transactions") as batch:
        batch.add_column(
            sa.Column(
                "purpose",
                sa.String(30),
                nullable=False,
                server_default="connect",
            )
        )
        batch.add_column(sa.Column("connection_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_linkedin_oauth_transactions_connection_id",
            "linkedin_connections",
            ["connection_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("linkedin_connections") as batch:
        batch.add_column(sa.Column("sharing_authorized_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("sharing_revoked_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("last_sharing_error_code", sa.String(80), nullable=True))

    op.create_table(
        "linkedin_post_publications",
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
            "connection_id",
            sa.Integer(),
            sa.ForeignKey("linkedin_connections.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("idempotency_key", sa.String(80), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("content_length", sa.Integer(), nullable=False),
        sa.Column(
            "has_article",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("article_url_host", sa.String(255), nullable=True),
        sa.Column("article_url_sha256", sa.String(64), nullable=True),
        sa.Column("visibility", sa.String(20), nullable=False),
        sa.Column(
            "status",
            sa.String(30),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("provider_post_id", sa.String(255), nullable=True),
        sa.Column("provider_status_code", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(80), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint(
            "workspace_id",
            "user_id",
            "idempotency_key",
            name="uq_linkedin_post_publications_idempotency",
        ),
    )
    op.create_index(
        "ix_linkedin_post_publications_workspace_user_created",
        "linkedin_post_publications",
        ["workspace_id", "user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("linkedin_post_publications")
    with op.batch_alter_table("linkedin_connections") as batch:
        batch.drop_column("last_sharing_error_code")
        batch.drop_column("sharing_revoked_at")
        batch.drop_column("sharing_authorized_at")
    with op.batch_alter_table("linkedin_oauth_transactions") as batch:
        batch.drop_constraint(
            "fk_linkedin_oauth_transactions_connection_id",
            type_="foreignkey",
        )
        batch.drop_column("connection_id")
        batch.drop_column("purpose")
