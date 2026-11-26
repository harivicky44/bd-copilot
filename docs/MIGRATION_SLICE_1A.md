# Slice 1A — Tenancy Migration Runbook

**Scope:** database schema and Alembic revisions only. Authentication routes, workspace authorization, Nova and LinkedIn integrations are not part of this slice.

## Safety rule

The supplied `bd_copilot.db` must never be migrated in place. Work on a copy, verify it, and point `DATABASE_URL` at the verified copy only after the checks pass.

Keep the existing backup:

```text
backups/bd_copilot.baseline-2026-11-26.db
```

## Existing database upgrade

PowerShell, from the project root:

```powershell
$source = (Resolve-Path .\bd_copilot.db).Path
$copy = Join-Path $env:TEMP 'bd_copilot_team_migrated.db'
Copy-Item $source $copy
$env:DATABASE_URL = "sqlite:///$($copy.Replace('\','/'))"

.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini stamp 0001
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini current
```

Expected: `0002 (head)`.

Verify the copy before using it:

```powershell
$env:BD_VERIFY_DB = $copy
@'
import os, sqlite3
c = sqlite3.connect(os.environ["BD_VERIFY_DB"])
print("version:", c.execute("select version_num from alembic_version").fetchone())
print("foreign-key check:", c.execute("pragma foreign_key_check").fetchall())
print("counts:", {
    t: c.execute(f'select count(*) from "{t}"').fetchone()[0]
    for t in ["companies", "leads", "activities", "opportunities",
              "tasks", "goals", "signals", "settings"]
})
c.close()
'@ | .\.venv\Scripts\python.exe -
Remove-Item Env:BD_VERIFY_DB
```

Then set `DATABASE_URL` to the verified copy in your local `.env`. Do not replace the original database automatically.

## Fresh database upgrade

```powershell
$env:DATABASE_URL = "sqlite:///./bd_copilot_team.db"
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

A fresh migrated database has no workspace until the application bootstrap creates one. The current development seed creates a demo workspace and sample data on first import.

## Rollback

The tested rollback is:

```powershell
$env:DATABASE_URL = "sqlite:///$($copy.Replace('\','/'))"
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini downgrade 0001
```

This removes team/auth tables and tenancy columns while preserving legacy CRM rows in the tested fixture. It is **not** a substitute for restoring the backup: downgrade cannot restore data deleted by application activity. For a production-like failure, restore the pre-migration backup.

## What revision 0002 does

- Creates workspaces, memberships, invitations, sessions, user tokens and audit events.
- Adds Argon2-compatible password/auth fields to users (hashing is implemented in Slice 1B).
- Creates a `Default Workspace` from the earliest existing user and makes that user the Owner.
- Backfills every existing CRM row to that workspace.
- Adds workspace ownership, assignment and creator-provenance columns.
- Adds workspace-scoped indexes and composite uniqueness for goals and settings.
- Removes the legacy global goal-key and setting-key uniqueness and replaces it with workspace-scoped uniqueness.

The legacy workspace created during migration is marked `is_demo=1` because the supplied database contains sample data. For a real legacy database, review that flag before using the data in production.

## Known temporary limitation

The existing CRM write routes have not yet been changed. Until Slice 1B/1D wires authenticated workspace context into those routes, create/update operations that require `workspace_id` may return an error. Read-only API tests pass. This is intentional for a schema-only slice and must not be treated as a working team deployment.

## Verification completed for this slice

- Fresh `0001 -> 0002` migration.
- Upgrade of a copy of the supplied database with row/ID/relationship checks.
- Workspace-scoped settings and goal uniqueness.
- Foreign-key enforcement checks.
- `PRAGMA foreign_key_check` and SQLite integrity check.
- `0002 -> 0001` downgrade on a migrated copy with row-count preservation.
- Existing 8 API tests still pass against a freshly migrated temporary database.
- The original database hash remains unchanged.
