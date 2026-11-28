"""team tenancy and workspace ownership

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-26 13:43:44.686644

This migration intentionally preserves all legacy CRM IDs and relationships. It:
  * adds team/auth/audit tables;
  * creates a default workspace from the earliest existing user;
  * backfills every tenant-owned row into that workspace;
  * adds workspace, assignment and creator columns;
  * adds composite indexes and workspace-scoped uniqueness.

The original ``bd_copilot.db`` must never be migrated in place. Apply this to a
verified copy after ``alembic stamp 0001``.
"""
from typing import Sequence, Union
import datetime

from alembic import op
import sqlalchemy as sa


revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_WORKSPACE_SLUG = "default"
TENANT_TABLES = (
    "companies",
    "leads",
    "activities",
    "opportunities",
    "tasks",
    "goals",
    "signals",
    "settings",
)

NEW_INDEXES = {
    "activities": (
        ("ix_activities_workspace_company", ("workspace_id", "company_id")),
        ("ix_activities_workspace_lead", ("workspace_id", "lead_id")),
        ("ix_activities_workspace_date", ("workspace_id", "activity_date")),
    ),
    "companies": (
        ("ix_companies_workspace_name", ("workspace_id", "company_name")),
        ("ix_companies_workspace_code", ("workspace_id", "company_code")),
    ),
    "leads": (
        ("ix_leads_workspace_company", ("workspace_id", "company_id")),
        ("ix_leads_workspace_stage", ("workspace_id", "relationship_stage")),
        ("ix_leads_workspace_owner", ("workspace_id", "owner_id")),
        ("ix_leads_workspace_email", ("workspace_id", "email")),
        ("ix_leads_workspace_linkedin", ("workspace_id", "linkedin_url")),
    ),
    "opportunities": (
        ("ix_opportunities_workspace_company", ("workspace_id", "company_id")),
        ("ix_opportunities_workspace_stage", ("workspace_id", "stage")),
        ("ix_opportunities_workspace_status", ("workspace_id", "status")),
    ),
    "signals": (
        ("ix_signals_workspace_date", ("workspace_id", "signal_date")),
    ),
    "tasks": (
        ("ix_tasks_workspace_status", ("workspace_id", "status")),
        ("ix_tasks_workspace_due", ("workspace_id", "due_date")),
        ("ix_tasks_workspace_owner", ("workspace_id", "owner_id")),
    ),
}

OLD_INDEXES = {
    "activities": (("ix_activities_id", ("id",)),),
    "companies": (
        ("ix_companies_id", ("id",)),
        ("ix_companies_company_code", ("company_code",)),
        ("ix_companies_company_name", ("company_name",)),
    ),
    "goals": (("ix_goals_id", ("id",)),),
    "leads": (
        ("ix_leads_id", ("id",)),
        ("ix_leads_full_name", ("full_name",)),
    ),
    "opportunities": (("ix_opportunities_id", ("id",)),),
    "settings": (("ix_settings_id", ("id",)),),
    "signals": (("ix_signals_id", ("id",)),),
    "tasks": (("ix_tasks_id", ("id",)),),
}


def _inspector():
    return sa.inspect(op.get_bind())


def _table_exists(table_name: str) -> bool:
    return table_name in _inspector().get_table_names()


def _count(table_name: str) -> int:
    return op.get_bind().execute(
        sa.text(f'SELECT COUNT(*) FROM "{table_name}"')
    ).scalar_one()


def _index_names(table_name: str) -> set:
    return {index["name"] for index in _inspector().get_indexes(table_name)}


def _ensure_index(name: str, table_name: str, columns: tuple, unique: bool = False) -> None:
    if name not in _index_names(table_name):
        op.create_index(name, table_name, list(columns), unique=unique)


def _drop_index_if_exists(name: str, table_name: str) -> None:
    if name in _index_names(table_name):
        op.drop_index(name, table_name=table_name)


def _preflight() -> None:
    """Fail before DDL if legacy data cannot be assigned an owner/workspace."""
    tables = set(_inspector().get_table_names())
    tenant_tables = [table for table in TENANT_TABLES if table in tables]
    if not tenant_tables:
        return

    user_count = _count("users") if "users" in tables else 0
    crm_row_count = sum(_count(table) for table in tenant_tables)
    if crm_row_count and not user_count:
        raise RuntimeError(
            "Cannot backfill CRM records: no user exists to own the default workspace. "
            "Create an owner or restore a database that contains the legacy user first."
        )

    # The legacy schema has a global settings-key uniqueness constraint/index.
    # The new schema scopes settings by workspace, so duplicate keys within the
    # single legacy workspace would make the migration invalid.
    if "settings" in tables:
        duplicate = op.get_bind().execute(
            sa.text(
                'SELECT "key" FROM settings GROUP BY "key" HAVING COUNT(*) > 1 LIMIT 1'
            )
        ).first()
        if duplicate:
            raise RuntimeError(
                f"Cannot scope settings: duplicate legacy setting key {duplicate[0]!r}."
            )

    # Existing supplied data has unique goal keys. Fail closed if a legacy
    # database already contains duplicates.
    if "goals" in tables:
        duplicate = op.get_bind().execute(
            sa.text(
                "SELECT goal_key FROM goals GROUP BY goal_key HAVING COUNT(*) > 1 LIMIT 1"
            )
        ).first()
        if duplicate:
            raise RuntimeError(
                f"Cannot scope goals: duplicate legacy goal_key {duplicate[0]!r}."
            )


def _create_team_tables() -> None:
    op.create_table(
        "workspaces",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("owner_user_id", sa.Integer(), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["owner_user_id"], ["users.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_workspaces_id", "workspaces", ["id"], unique=False)
    op.create_index("ix_workspaces_slug", "workspaces", ["slug"], unique=True)
    op.create_index(
        "ix_workspaces_owner_user_id", "workspaces", ["owner_user_id"], unique=False
    )

    op.create_table(
        "workspace_memberships",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("invited_by_user_id", sa.Integer(), nullable=True),
        sa.Column("joined_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "role IN ('Owner', 'Admin', 'Manager', 'Member', 'Viewer')",
            name="ck_workspace_memberships_role",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'invited', 'suspended')",
            name="ck_workspace_memberships_status",
        ),
        sa.ForeignKeyConstraint(
            ["invited_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id",
            "user_id",
            name="uq_workspace_memberships_workspace_user",
        ),
    )
    op.create_index(
        "ix_workspace_memberships_id", "workspace_memberships", ["id"], unique=False
    )
    op.create_index(
        "ix_workspace_memberships_user_id",
        "workspace_memberships",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "workspace_invitations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("email_normalized", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("token_hash", sa.String(length=128), nullable=False),
        sa.Column("invited_by_user_id", sa.Integer(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(), nullable=True),
        sa.Column("accepted_by_user_id", sa.Integer(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "role IN ('Admin', 'Manager', 'Member', 'Viewer')",
            name="ck_workspace_invitations_role",
        ),
        sa.ForeignKeyConstraint(
            ["accepted_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["invited_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_workspace_invitations_id", "workspace_invitations", ["id"], unique=False
    )
    op.create_index(
        "ix_workspace_invitations_token_hash",
        "workspace_invitations",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_workspace_invitations_workspace_email",
        "workspace_invitations",
        ["workspace_id", "email_normalized"],
        unique=False,
    )
    op.create_index(
        "ix_workspace_invitations_expires_at",
        "workspace_invitations",
        ["expires_at"],
        unique=False,
    )

    op.create_table(
        "user_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=128), nullable=False),
        sa.Column("csrf_token_hash", sa.String(length=128), nullable=False),
        sa.Column("active_workspace_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.ForeignKeyConstraint(
            ["active_workspace_id"], ["workspaces.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_user_sessions_id", "user_sessions", ["id"], unique=False)
    op.create_index(
        "ix_user_sessions_token_hash", "user_sessions", ["token_hash"], unique=True
    )
    op.create_index(
        "ix_user_sessions_user_id", "user_sessions", ["user_id"], unique=False
    )
    op.create_index(
        "ix_user_sessions_expires_at", "user_sessions", ["expires_at"], unique=False
    )

    op.create_table(
        "user_tokens",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.String(length=50), nullable=False),
        sa.Column("token_hash", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "purpose IN ('email_verification', 'password_reset')",
            name="ck_user_tokens_purpose",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_user_tokens_id", "user_tokens", ["id"], unique=False)
    op.create_index(
        "ix_user_tokens_token_hash", "user_tokens", ["token_hash"], unique=True
    )
    op.create_index("ix_user_tokens_user_id", "user_tokens", ["user_id"], unique=False)

    op.create_table(
        "audit_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=True),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("entity_type", sa.String(length=100), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["actor_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_events_id", "audit_events", ["id"], unique=False)
    op.create_index(
        "ix_audit_events_workspace_created",
        "audit_events",
        ["workspace_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_audit_events_workspace_actor",
        "audit_events",
        ["workspace_id", "actor_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_audit_events_action_created",
        "audit_events",
        ["action", "created_at"],
        unique=False,
    )


def _add_user_auth_columns() -> None:
    op.add_column("users", sa.Column("password_hash", sa.String(length=255), nullable=True))
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(), nullable=True))
    op.add_column(
        "users",
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(), nullable=True))
    op.add_column(
        "users",
        sa.Column(
            "failed_login_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column("users", sa.Column("locked_until", sa.DateTime(), nullable=True))


def _create_default_workspace() -> Union[int, None]:
    """Create the default workspace and memberships, returning its ID."""
    bind = op.get_bind()
    user_rows = bind.execute(sa.text("SELECT id FROM users ORDER BY id")).all()
    if not user_rows:
        return None

    existing = bind.execute(
        sa.text("SELECT id FROM workspaces WHERE slug = :slug"),
        {"slug": DEFAULT_WORKSPACE_SLUG},
    ).first()
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

    if existing:
        workspace_id = existing[0]
    else:
        workspaces = sa.table(
            "workspaces",
            sa.column("id", sa.Integer),
            sa.column("name", sa.String),
            sa.column("slug", sa.String),
            sa.column("owner_user_id", sa.Integer),
            sa.column("is_demo", sa.Boolean),
            sa.column("is_active", sa.Boolean),
            sa.column("created_at", sa.DateTime),
            sa.column("updated_at", sa.DateTime),
        )
        bind.execute(
            workspaces.insert().values(
                name="Default Workspace",
                slug=DEFAULT_WORKSPACE_SLUG,
                owner_user_id=user_rows[0][0],
                is_demo=True,
                is_active=True,
                created_at=now,
                updated_at=now,
            )
        )
        # ``sa.table`` is a lightweight construct without primary-key metadata,
        # so retrieve the generated ID by its unique slug rather than relying on
        # ``inserted_primary_key`` (which is empty on SQLite).
        workspace_id = bind.execute(
            sa.text("SELECT id FROM workspaces WHERE slug = :slug"),
            {"slug": DEFAULT_WORKSPACE_SLUG},
        ).scalar_one()

    memberships = sa.table(
        "workspace_memberships",
        sa.column("workspace_id", sa.Integer),
        sa.column("user_id", sa.Integer),
        sa.column("role", sa.String),
        sa.column("status", sa.String),
        sa.column("joined_at", sa.DateTime),
        sa.column("created_at", sa.DateTime),
        sa.column("updated_at", sa.DateTime),
    )

    existing_members = {
        row[0]
        for row in bind.execute(
            sa.text(
                "SELECT user_id FROM workspace_memberships WHERE workspace_id = :workspace_id"
            ),
            {"workspace_id": workspace_id},
        ).all()
    }

    owner_id = bind.execute(
        sa.text("SELECT owner_user_id FROM workspaces WHERE id = :workspace_id"),
        {"workspace_id": workspace_id},
    ).scalar_one()

    for index, user_row in enumerate(user_rows):
        user_id = user_row[0]
        if user_id in existing_members:
            continue
        bind.execute(
            memberships.insert().values(
                workspace_id=workspace_id,
                user_id=user_id,
                role="Owner" if user_id == owner_id else "Member",
                status="active",
                joined_at=now,
                created_at=now,
                updated_at=now,
            )
        )

    return workspace_id


def _add_tenant_columns() -> None:
    columns = {
        "companies": (
            sa.Column("workspace_id", sa.Integer(), nullable=True),
            sa.Column("owner_id", sa.Integer(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        ),
        "leads": (
            sa.Column("workspace_id", sa.Integer(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        ),
        "activities": (
            sa.Column("workspace_id", sa.Integer(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        ),
        "opportunities": (
            sa.Column("workspace_id", sa.Integer(), nullable=True),
            sa.Column("owner_id", sa.Integer(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        ),
        "tasks": (
            sa.Column("workspace_id", sa.Integer(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        ),
        "goals": (
            sa.Column("workspace_id", sa.Integer(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        ),
        "signals": (
            sa.Column("workspace_id", sa.Integer(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        ),
        "settings": (
            sa.Column("workspace_id", sa.Integer(), nullable=True),
            sa.Column("updated_by_user_id", sa.Integer(), nullable=True),
        ),
    }
    for table_name, table_columns in columns.items():
        for column in table_columns:
            op.add_column(table_name, column)


def _backfill_workspace(workspace_id: Union[int, None]) -> None:
    if workspace_id is None:
        return
    for table_name in TENANT_TABLES:
        op.get_bind().execute(
            sa.text(
                f'UPDATE "{table_name}" SET workspace_id = :workspace_id '
                "WHERE workspace_id IS NULL"
            ),
            {"workspace_id": workspace_id},
        )


def _assert_workspace_backfill() -> None:
    for table_name in TENANT_TABLES:
        missing = op.get_bind().execute(
            sa.text(
                f'SELECT COUNT(*) FROM "{table_name}" WHERE workspace_id IS NULL'
            )
        ).scalar_one()
        if missing:
            raise RuntimeError(
                f"Backfill failed for {table_name}: {missing} row(s) have no workspace_id."
            )


def _rebuild_goals_table() -> None:
    """Rebuild goals without the legacy global goal_key uniqueness.

    SQLite cannot drop the legacy unnamed table-level UNIQUE(goal_key)
    constraint in place. Rebuilding preserves all IDs/values while replacing it
    with workspace-scoped uniqueness.
    """
    op.create_table(
        "goals_new",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("goal_key", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("target_value", sa.Float(), nullable=True),
        sa.Column("current_value", sa.Float(), nullable=True),
        sa.Column("period", sa.String(length=50), nullable=True),
        sa.Column("unit", sa.String(length=50), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            ondelete="RESTRICT",
            name="fk_goals_workspace_id_workspaces",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            ondelete="SET NULL",
            name="fk_goals_created_by_user_id_users",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id", "goal_key", name="uq_goals_workspace_goal_key"
        ),
    )
    op.execute(
        """
        INSERT INTO goals_new (
            id, goal_key, title, target_value, current_value, period, unit,
            is_active, updated_at, workspace_id, created_by_user_id
        )
        SELECT
            id, goal_key, title, target_value, current_value, period, unit,
            is_active, updated_at, workspace_id, created_by_user_id
        FROM goals
        """
    )
    op.drop_table("goals")
    op.rename_table("goals_new", "goals")
    op.create_index("ix_goals_id", "goals", ["id"], unique=False)


def _rebuild_goals_legacy() -> None:
    """Restore the baseline goals table shape during downgrade."""
    op.create_table(
        "goals_legacy",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("goal_key", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("target_value", sa.Float(), nullable=True),
        sa.Column("current_value", sa.Float(), nullable=True),
        sa.Column("period", sa.String(length=50), nullable=True),
        sa.Column("unit", sa.String(length=50), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("goal_key"),
    )
    op.execute(
        """
        INSERT INTO goals_legacy (
            id, goal_key, title, target_value, current_value, period, unit,
            is_active, updated_at
        )
        SELECT
            id, goal_key, title, target_value, current_value, period, unit,
            is_active, updated_at
        FROM goals
        """
    )
    op.drop_table("goals")
    op.rename_table("goals_legacy", "goals")
    op.create_index("ix_goals_id", "goals", ["id"], unique=False)


def _batch_recreate_mode() -> str:
    """Recreate tables only where SQLite requires it.

    PostgreSQL can alter columns and add/drop constraints directly. Forcing
    ``recreate="always"`` there can drop tables behind existing foreign keys
    and is not a supported migration strategy.
    """
    return "always" if op.get_bind().dialect.name == "sqlite" else "auto"


def _finalize_tenant_tables() -> None:
    # The old settings key index is global; remove it before adding the
    # workspace-scoped unique constraint.
    _drop_index_if_exists("ix_settings_key", "settings")

    recreate = _batch_recreate_mode()
    for table_name in TENANT_TABLES:
        if table_name == "goals":
            # Handled by _rebuild_goals_table because SQLite cannot drop the
            # legacy unnamed UNIQUE(goal_key) constraint in place.
            continue
        with op.batch_alter_table(table_name, recreate=recreate) as batch:
            batch.alter_column("workspace_id", existing_type=sa.Integer(), nullable=False)
            batch.create_foreign_key(
                f"fk_{table_name}_workspace_id_workspaces",
                "workspaces",
                ["workspace_id"],
                ["id"],
                ondelete="RESTRICT",
            )

            if table_name in {"companies", "leads", "activities", "opportunities", "tasks", "signals"}:
                batch.create_foreign_key(
                    f"fk_{table_name}_created_by_user_id_users",
                    "users",
                    ["created_by_user_id"],
                    ["id"],
                    ondelete="SET NULL",
                )

            if table_name in {"companies", "opportunities"}:
                batch.create_foreign_key(
                    f"fk_{table_name}_owner_id_users",
                    "users",
                    ["owner_id"],
                    ["id"],
                    ondelete="SET NULL",
                )

            if table_name == "settings":
                batch.create_foreign_key(
                    "fk_settings_updated_by_user_id_users",
                    "users",
                    ["updated_by_user_id"],
                    ["id"],
                    ondelete="SET NULL",
                )
                batch.create_unique_constraint(
                    "uq_settings_workspace_key", ["workspace_id", "key"]
                )

    _rebuild_goals_table()

    # Batch table recreation can preserve or drop reflected indexes depending
    # on the SQLite version. Ensure both legacy and new indexes exist.
    for table_name, indexes in OLD_INDEXES.items():
        for name, columns in indexes:
            _ensure_index(name, table_name, columns)
    for table_name, indexes in NEW_INDEXES.items():
        for name, columns in indexes:
            _ensure_index(name, table_name, columns)


def _sync_postgres_sequences() -> None:
    """Advance PostgreSQL sequences past preserved legacy IDs.

    SQLite assigns a new INTEGER PRIMARY KEY as max(id) + 1, but a PostgreSQL
    SERIAL sequence does not learn about explicit IDs copied from the legacy
    schema. Without this, the next application insert would reuse an ID. This
    is a no-op on SQLite.
    """
    if op.get_bind().dialect.name != "postgresql":
        return
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table_name in inspector.get_table_names():
        if table_name == "alembic_version":
            continue
        primary_key = (
            inspector.get_pk_constraint(table_name).get("constrained_columns") or []
        )
        if len(primary_key) != 1:
            continue
        column_name = primary_key[0]
        sequence = bind.execute(
            sa.text("SELECT pg_get_serial_sequence(:table_name, :column_name)"),
            {"table_name": table_name, "column_name": column_name},
        ).scalar_one_or_none()
        if not sequence:
            continue
        bind.execute(
            sa.text(
                "SELECT setval(CAST(:sequence AS regclass), "
                f'COALESCE((SELECT MAX("{column_name}") FROM "{table_name}"), 0) + 1, '
                "false)"
            ),
            {"sequence": sequence},
        )


def upgrade() -> None:
    _preflight()
    _create_team_tables()
    _add_user_auth_columns()
    _add_tenant_columns()
    workspace_id = _create_default_workspace()
    _backfill_workspace(workspace_id)
    _assert_workspace_backfill()
    _finalize_tenant_tables()
    _sync_postgres_sequences()


def downgrade() -> None:
    # Remove new indexes before column/table reconstruction.
    for indexes in NEW_INDEXES.values():
        for name, _ in indexes:
            table_name = next(
                table for table, table_indexes in NEW_INDEXES.items()
                if any(index_name == name for index_name, _ in table_indexes)
            )
            _drop_index_if_exists(name, table_name)

    recreate = _batch_recreate_mode()
    for table_name in TENANT_TABLES:
        if table_name == "goals":
            # Restored by _rebuild_goals_legacy after the other tables are
            # downgraded.
            continue
        with op.batch_alter_table(table_name, recreate=recreate) as batch:
            if table_name == "settings":
                batch.drop_constraint("uq_settings_workspace_key", type_="unique")
                batch.drop_constraint(
                    "fk_settings_updated_by_user_id_users", type_="foreignkey"
                )
                batch.drop_column("updated_by_user_id")
            if table_name in {"companies", "leads", "activities", "opportunities", "tasks", "signals"}:
                batch.drop_constraint(
                    f"fk_{table_name}_created_by_user_id_users", type_="foreignkey"
                )
                batch.drop_column("created_by_user_id")
            if table_name in {"companies", "opportunities"}:
                batch.drop_constraint(
                    f"fk_{table_name}_owner_id_users", type_="foreignkey"
                )
                batch.drop_column("owner_id")
            batch.drop_constraint(
                f"fk_{table_name}_workspace_id_workspaces", type_="foreignkey"
            )
            batch.drop_column("workspace_id")

    _rebuild_goals_legacy()

    # Restore the legacy settings key uniqueness and legacy indexes.
    _ensure_index("ix_settings_key", "settings", ("key",), unique=True)
    for table_name, indexes in OLD_INDEXES.items():
        for name, columns in indexes:
            _ensure_index(name, table_name, columns)

    with op.batch_alter_table("users", recreate=_batch_recreate_mode()) as batch:
        batch.drop_column("locked_until")
        batch.drop_column("failed_login_count")
        batch.drop_column("last_login_at")
        batch.drop_column("is_active")
        batch.drop_column("email_verified_at")
        batch.drop_column("password_hash")

    op.drop_table("audit_events")
    op.drop_table("user_sessions")
    op.drop_table("user_tokens")
    op.drop_table("workspace_invitations")
    op.drop_table("workspace_memberships")
    op.drop_table("workspaces")
