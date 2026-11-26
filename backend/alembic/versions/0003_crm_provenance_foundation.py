"""CRM provenance and truthful-data foundation

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-26

Adds a field-level provenance ledger. Existing values are preserved exactly;
legacy values are marked as unverified (or demonstration for demo workspaces).
No CRM values are cleared or shifted by this migration.
"""
from typing import Sequence, Union

import datetime

from alembic import op
import sqlalchemy as sa


revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEMO_SOURCE = "demonstration"
LEGACY_SOURCE = "legacy_unverified"

COMPANY_FIELDS = (
    "company_size",
    "estimated_revenue",
    "ownership",
    "target_tier",
    "priority",
    "relationship_status",
    "account_health_score",
    "founded_year",
    "outsourcing_model",
    "preferred_regions",
    "country",
    "city",
    "industry",
)
COMPANY_KNOWN_DEFAULTS = {
    "country": "United Kingdom",
    "city": "London",
    "industry": "Advertising / Commercial Production",
    "company_size": "51 - 200",
    "estimated_revenue": "$10M - $50M",
    "ownership": "Private",
    "target_tier": "Tier 1",
    "priority": "High",
    "relationship_status": "Active",
    "account_health_score": 85,
    "founded_year": "2006",
    "outsourcing_model": "Project Based",
    "preferred_regions": "Europe, North America, APAC",
}
OPPORTUNITY_FIELDS = (
    "estimated_value",
    "probability",
    "stage",
    "status",
    "fit_score",
    "confidence",
    "expected_close_date",
)
GOAL_FIELDS = ("target_value", "current_value", "period", "unit")
LEAD_FIELDS = ("location", "priority", "relationship_stage", "owner_id")
SIGNAL_FIELDS = ("relevance_score", "signal_date")

ENTITY_TABLES = {
    "company": "companies",
    "lead": "leads",
    "activity": "activities",
    "opportunity": "opportunities",
    "task": "tasks",
    "goal": "goals",
    "signal": "signals",
    "setting": "settings",
}


def upgrade() -> None:
    op.create_table(
        "data_provenance",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("entity_type", sa.String(length=60), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("field_name", sa.String(length=100), nullable=False),
        sa.Column("source", sa.String(length=30), nullable=False),
        sa.Column("source_detail", sa.String(length=500), nullable=True),
        sa.Column("verified_at", sa.DateTime(), nullable=True),
        sa.Column("verified_by_user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["verified_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id",
            "entity_type",
            "entity_id",
            "field_name",
            name="uq_data_provenance_workspace_entity_field",
        ),
    )
    op.create_index(
        "ix_data_provenance_workspace_entity",
        "data_provenance",
        ["workspace_id", "entity_type", "entity_id"],
        unique=False,
    )

    connection = op.get_bind()
    workspaces = connection.execute(
        sa.text("SELECT id, is_demo FROM workspaces")
    ).fetchall()
    existing = {
        (
            row[0],
            row[1],
            row[2],
            row[3],
        )
        for row in connection.execute(
            sa.text(
                "SELECT workspace_id, entity_type, entity_id, field_name "
                "FROM data_provenance"
            )
        ).fetchall()
    }

    def add(workspace_id, entity_type, entity_id, field_name, source, detail):
        key = (workspace_id, entity_type, entity_id, field_name)
        if key in existing:
            return
        connection.execute(
            sa.text(
                "INSERT INTO data_provenance "
                "(workspace_id, entity_type, entity_id, field_name, source, source_detail, "
                " created_at, updated_at) VALUES "
                "(:workspace_id, :entity_type, :entity_id, :field_name, :source, "
                " :source_detail, :created_at, :updated_at)"
            ),
            {
                "workspace_id": workspace_id,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "field_name": field_name,
                "source": source,
                "source_detail": detail,
                "created_at": datetime.datetime.now(datetime.timezone.utc).replace(
                    tzinfo=None
                ),
                "updated_at": datetime.datetime.now(datetime.timezone.utc).replace(
                    tzinfo=None
                ),
            },
        )
        existing.add(key)

    for workspace_id, is_demo in workspaces:
        source = DEMO_SOURCE if is_demo else LEGACY_SOURCE
        base_detail = (
            "Backfilled from demonstration workspace; value was not independently verified."
            if is_demo
            else "Backfilled from legacy data; historical provenance is unknown."
        )

        for entity_type, table in ENTITY_TABLES.items():
            rows = connection.execute(
                sa.text(f'SELECT id FROM "{table}" WHERE workspace_id = :workspace_id'),
                {"workspace_id": workspace_id},
            ).fetchall()
            for (entity_id,) in rows:
                add(workspace_id, entity_type, entity_id, "", source, base_detail)

        for table, fields in (
            ("companies", COMPANY_FIELDS),
            ("opportunities", OPPORTUNITY_FIELDS),
            ("goals", GOAL_FIELDS),
            ("leads", LEAD_FIELDS),
            ("signals", SIGNAL_FIELDS),
        ):
            rows = connection.execute(
                sa.text(
                    f'SELECT id, {", ".join(fields)} FROM "{table}" '
                    "WHERE workspace_id = :workspace_id"
                ),
                {"workspace_id": workspace_id},
            ).fetchall()
            for row in rows:
                entity_id = row[0]
                entity_type = {
                    "companies": "company",
                    "opportunities": "opportunity",
                    "goals": "goal",
                    "leads": "lead",
                    "signals": "signal",
                }[table]
                for index, field in enumerate(fields, start=1):
                    value = row[index]
                    if value is None:
                        continue
                    detail = base_detail
                    if table == "companies" and COMPANY_KNOWN_DEFAULTS.get(field) == value:
                        detail = (
                            "Historical value matches a known legacy default; "
                            "the value was preserved but is unverified."
                        )
                    add(workspace_id, entity_type, entity_id, field, source, detail)


def downgrade() -> None:
    op.drop_index("ix_data_provenance_workspace_entity", table_name="data_provenance")
    op.drop_table("data_provenance")
