"""scalability indexes and optimistic concurrency versions

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-27

Adds integer version columns for optimistic concurrency and indexes for the
workspace-scoped list, sort, audit and detail queries exercised by Phase 2F.
No CRM records are rewritten beyond the non-null version default of 1.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0007"
down_revision: Union[str, None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


VERSION_TABLES = ("companies", "leads", "activities", "opportunities", "tasks", "goals")

INDEXES = (
    ("ix_companies_workspace_deleted_updated", "companies", ["workspace_id", "deleted_at", "updated_at"]),
    ("ix_leads_workspace_deleted_updated", "leads", ["workspace_id", "deleted_at", "updated_at"]),
    ("ix_opportunities_workspace_deleted_updated", "opportunities", ["workspace_id", "deleted_at", "updated_at"]),
    ("ix_tasks_workspace_deleted_due", "tasks", ["workspace_id", "deleted_at", "due_date"]),
    ("ix_tasks_workspace_lead_deleted", "tasks", ["workspace_id", "lead_id", "deleted_at"]),
    ("ix_activities_workspace_deleted_date", "activities", ["workspace_id", "deleted_at", "activity_date"]),
    ("ix_opportunities_workspace_lead", "opportunities", ["workspace_id", "lead_id"]),
    ("ix_audit_events_workspace_entity_created", "audit_events", ["workspace_id", "entity_type", "entity_id", "created_at"]),
    ("ix_audit_events_workspace_action_created", "audit_events", ["workspace_id", "action", "created_at"]),
    ("ix_signals_workspace_company", "signals", ["workspace_id", "company_id"]),
)


def upgrade() -> None:
    for table_name in VERSION_TABLES:
        with op.batch_alter_table(table_name) as batch:
            batch.add_column(
                sa.Column("version", sa.Integer(), nullable=False, server_default="1")
            )
    with op.batch_alter_table("signals") as batch:
        batch.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("deleted_by_user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_signals_deleted_by_user_id",
            "users",
            ["deleted_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
    for name, table_name, columns in INDEXES:
        op.create_index(name, table_name, columns, unique=False)
    op.create_index(
        "ix_signals_workspace_deleted",
        "signals",
        ["workspace_id", "deleted_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_signals_workspace_deleted", table_name="signals")
    for name, table_name, columns in reversed(INDEXES):
        op.drop_index(name, table_name=table_name)
    with op.batch_alter_table("signals") as batch:
        batch.drop_constraint("fk_signals_deleted_by_user_id", type_="foreignkey")
        batch.drop_column("deleted_by_user_id")
        batch.drop_column("deleted_at")
    for table_name in reversed(VERSION_TABLES):
        with op.batch_alter_table(table_name) as batch:
            batch.drop_column("version")
