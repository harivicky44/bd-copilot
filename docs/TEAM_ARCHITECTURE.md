# BD_Copilot — Team Architecture and Phase 1 Implementation Plan

**Status:** Proposed design. No application source code, schema or migration has been changed.
**Date:** 2026-11-26
**Decisions applied:** team-based multi-user workspaces, server-enforced RBAC, strict tenant isolation, multi-provider Nova, LinkedIn official-API-only integration.

This document is the approval artifact for Phase 1 of
`OPENCODE_IMPLEMENTATION_ROADMAP.md`. It is intentionally more detailed than the
implementation plan because tenancy mistakes are expensive to correct after data exists.

---

## 1. Baseline verification

| Item | Verified state |
|---|---|
| Git | Repository initialized on `main`; baseline commit `4dcb51d`; tag `baseline-2026-11-26` |
| Working tree | Updated docs are uncommitted (`AGENTS.md`, audit, roadmap, first prompt); `LINKEDIN_CAPABILITY_GATES.md` is untracked |
| Application source | No diff against the baseline commit |
| Python | 3.12.10 in `.venv`; requirements installed; `pip check` clean |
| Backend tests | `8 passed`, 73 warnings, 1.28 s |
| Real database | `bd_copilot.db` SHA-256 `C1BE5D7…456436C`, unchanged by tests; backup preserved |
| Frontend syntax | All 14 JavaScript files pass `node --check` (portable Node 26.13.1) |
| Secrets | No local `.env`; only `.env.example` is tracked; no credential patterns found in 75 tracked files; no relevant provider/OAuth environment variables present |
| Migrations | Alembic config exists, but `backend/alembic/versions/` is missing and there is no `alembic_version` table |
| External services | No real LinkedIn, OpenAI, Anthropic, Gemini, Google Sheets, email or calendar connection is configured |

The audit's 8-test result remains true, but the application is still a single-user local
prototype: every route depends only on `get_db()`, there are no auth checks, and every CRM
query is unscoped. There are **75 `db.query` call sites** across routes, services and Nova.

---

## 2. Current-state constraints

### Data model

- Nine tables exist: `users`, `companies`, `leads`, `activities`, `opportunities`, `tasks`,
  `goals`, `signals`, `settings`.
- There is no `Workspace` or membership table.
- `User.email` is globally unique; there is no password hash, active flag or session.
- `Lead.owner_id` and `Task.owner_id` already provide a usable record-assignment concept.
- `Company` and `Opportunity` have no assignee. `Activity.created_by` is a free-text string.
- `Setting.key` and `Goal.goal_key` are globally unique; both must become workspace-scoped.
- `Company` relationships cascade to leads, activities, opportunities, signals and tasks.
  Deletion must remain inside one workspace.
- `seed_database()` returns immediately if any user exists and seeds realistic demo data on
  import. This must not become a production bootstrap path.

### Runtime and API

- `main.py` calls `Base.metadata.create_all()` and seeds on import; there is no migration step.
- All route modules use `Depends(get_db)` and no authentication/authorization dependency.
- All list/detail/search/report/intelligence/Nova/import/export queries are unscoped.
- `routes/extension.py` exposes unauthenticated capture endpoints and is now a policy problem.
  There is no approved browser-extension capture path; this router must not remain public.
- CORS is `allow_origins=["*"]` with credentials enabled.
- Frontend hard-codes the current user and has no login, workspace switcher or role-aware UI.

### Alembic readiness

`backend/alembic.ini` and `backend/alembic/env.py` exist. `env.py` imports the models and
uses `settings.DATABASE_URL`. There are no version files, so the first migration must describe
the existing schema before any tenancy changes are added.

---

## 3. Architecture decisions

### D1 — Global identity, workspace-scoped CRM data

`User` remains the global identity. A user can belong to multiple workspaces. Every tenant-owned
CRM row gets an enforceable `workspace_id`. Workspace ownership is never inferred from a request
body or query string.

### D2 — Local authentication first, opaque server-side sessions

Phase 1 will use email/password authentication with Argon2id password hashing and opaque
server-side sessions stored as hashes in the database. The browser receives an
`HttpOnly` session cookie, not a JWT or a token in `localStorage`. OIDC/LinkedIn/Google sign-in
can be added later as an additional identity method without changing the workspace model.

Why: team membership, role changes, session revocation and ownership transfer require immediate
server-side invalidation. JWTs in browser storage make those operations harder and increase the
impact of XSS.

### D3 — One active workspace per session, selected server-side

The session stores `active_workspace_id`. Existing routes keep their current paths and resolve the
active workspace from the authenticated session. A client can switch only through
`POST /api/workspaces/{id}/activate`, which verifies an active membership. A client-supplied
workspace ID is never proof of authorization.

### D4 — Workspace-shared visibility, assignment controls edits

Recommended policy:

- All active members may **read** all CRM records in their workspace.
- `Owner`, `Admin` and `Manager` may update and delete any workspace record.
- `Member` may create records and update records they created or are assigned to.
- `Viewer` is read-only.
- Only `Owner`, `Admin` and `Manager` may reassign records, import or export.
- Private notes/private records are not part of Phase 1; if needed later, add an explicit
  visibility field rather than changing authorization implicitly.

This gives the team shared pipeline visibility while keeping destructive actions and data
exfiltration restricted.

### D5 — Audit security-sensitive actions without storing secrets

Every membership, role, record, export, import, AI-config and integration action gets an audit
event with actor, workspace, action, entity and timestamp. Metadata is allow-listed and redacted.
Never log passwords, session tokens, OAuth tokens, provider keys or full AI prompts.

### D6 — Soft-delete workspaces; no hard-delete path in Phase 1

Workspace deletion is an Owner-only archival operation (`deleted_at`). It does not immediately
cascade-delete CRM records. A later, explicit retention/purge workflow can handle permanent
deletion after export and confirmation.

### D7 — Remove the public extension capture surface

The existing `/api/extension/*` endpoints are not an approved LinkedIn capability and are
unauthenticated. Phase 1 unregisters them from the app and marks the module deprecated. Manual
entry, consented CSV import and user-supplied URLs remain the supported ingestion paths until an
official LinkedIn product is approved.

### D8 — Provider-neutral Nova boundary from the start

Nova orchestration must receive an authenticated `RequestContext` containing the user, workspace,
role and permissions. Provider adapters never query the database directly and never receive an
unfiltered workspace dump. Provider credentials and integration tokens are workspace-owned,
encrypted server-side and never returned to the browser.

---

## 4. Proposed domain model

```text
User 1 ─── * WorkspaceMembership * ─── 1 Workspace
  │                                         │
  ├── 1 * UserSession                      ├── 1 * WorkspaceInvitation
  ├── 1 * UserToken                        ├── 1 * AuditEvent
  └── 1 * created/assigned records          ├── 1 * CRM records
                                            ├── 1 * Settings/Goals
                                            └── 1 * AI/Integration config (Phase 3/4)
```

### 4.1 `User` (extend existing table)

Keep the existing identity fields and add:

| Column | Type | Rules |
|---|---|---|
| `password_hash` | String(255), nullable | Argon2id hash; null until local password is set |
| `email_verified_at` | DateTime(UTC), nullable | Set after verification |
| `is_active` | Boolean, default true | Deactivated users cannot authenticate |
| `last_login_at` | DateTime(UTC), nullable | Updated on successful login |
| `failed_login_count` | Integer, default 0 | Reset on success; rate-limit support |
| `locked_until` | DateTime(UTC), nullable | Temporary lockout |
| `updated_at` | DateTime(UTC) | Existing field, converted to aware UTC in a later hardening pass |

`email` remains globally unique and is normalized to lowercase/trimmed before storage and lookup.
Do not create a separate user per workspace.

### 4.2 `Workspace`

| Column | Type | Rules |
|---|---|---|
| `id` | Integer PK | |
| `name` | String(255) | Required |
| `slug` | String(100) | Unique, URL-safe |
| `owner_user_id` | FK `users.id` | Required; active member; exactly one Owner policy |
| `is_demo` | Boolean, default false | Explicit sample-data marker |
| `is_active` | Boolean, default true | |
| `created_at`, `updated_at` | DateTime(UTC) | |
| `deleted_at` | DateTime(UTC), nullable | Soft-delete/archive |

`owner_user_id` is authoritative for ownership-transfer operations. The corresponding
`WorkspaceMembership.role` must be `Owner`; the service enforces this invariant.

### 4.3 `WorkspaceMembership`

| Column | Type | Rules |
|---|---|---|
| `id` | Integer PK | |
| `workspace_id` | FK `workspaces.id` | Required |
| `user_id` | FK `users.id` | Required |
| `role` | String(20) | `Owner`, `Admin`, `Manager`, `Member`, `Viewer` |
| `status` | String(20) | `active`, `invited`, `suspended` |
| `invited_by_user_id` | FK `users.id`, nullable | |
| `joined_at` | DateTime(UTC), nullable | |
| `created_at`, `updated_at` | DateTime(UTC) | |

Unique constraint: `(workspace_id, user_id)`. Index `user_id` for session workspace discovery.
At least one active `Owner` membership must exist for every active workspace.

### 4.4 `WorkspaceInvitation`

| Column | Type | Rules |
|---|---|---|
| `id` | Integer PK | |
| `workspace_id` | FK `workspaces.id` | Required |
| `email_normalized` | String(255) | Required; lower-case |
| `role` | String(20) | Cannot be `Owner` via invitation |
| `token_hash` | String(128), unique | SHA-256 of a random token; raw token only in link/email |
| `invited_by_user_id` | FK `users.id` | Required |
| `expires_at` | DateTime(UTC) | Default 7 days |
| `accepted_at`, `accepted_by_user_id` | nullable | Single-use enforcement |
| `revoked_at` | DateTime(UTC), nullable | |
| `created_at` | DateTime(UTC) | |

Pending duplicate invitations for the same `(workspace_id, email_normalized)` are rejected by the
service. Expired/revoked/used tokens return a generic invalid-invitation response.

### 4.5 `UserSession`

| Column | Type | Rules |
|---|---|---|
| `id` | Integer PK | |
| `user_id` | FK `users.id` | Required |
| `token_hash` | String(128), unique | SHA-256 of the opaque cookie token |
| `csrf_token_hash` | String(128) | Double-submit CSRF token hash |
| `active_workspace_id` | FK `workspaces.id`, nullable | Must be an active membership |
| `created_at`, `last_seen_at`, `expires_at` | DateTime(UTC) | Idle + absolute expiry |
| `revoked_at` | DateTime(UTC), nullable | Logout, password change, role removal |
| `ip_address`, `user_agent` | String | Diagnostics only; avoid over-collection |

Index `user_id` and `expires_at`. A password reset or membership removal revokes affected sessions.

### 4.6 `UserToken`

For email verification and password reset:

`id`, `user_id`, `purpose` (`email_verification`, `password_reset`), `token_hash` unique,
`expires_at`, `used_at`, `created_at`. Only hashed tokens are stored; raw tokens are sent to the
user's email or shown in a clearly labeled development outbox.

### 4.7 `AuditEvent`

| Column | Type | Notes |
|---|---|---|
| `id` | Integer PK | |
| `workspace_id` | FK `workspaces.id`, nullable | Null for global auth events |
| `actor_user_id` | FK `users.id`, nullable | Null for system actions |
| `action` | String(100) | e.g. `membership.role_changed` |
| `entity_type`, `entity_id` | String/Integer, nullable | |
| `metadata_json` | Text | Redacted/allow-listed metadata |
| `ip_address`, `user_agent` | String, nullable | |
| `created_at` | DateTime(UTC) | |

Indexes: `(workspace_id, created_at)`, `(workspace_id, actor_user_id)`, `(action, created_at)`.

### 4.8 Changes to existing CRM tables

Every table below gains `workspace_id` (FK `workspaces.id`, non-null after backfill) and
`created_by_user_id` (FK `users.id`, nullable for legacy rows). Assignment columns are separate
from workspace ownership.

| Table | Additional changes / indexes |
|---|---|
| `companies` | Add `owner_id` nullable assignment; index `(workspace_id, company_name)`, `(workspace_id, company_code)`; unique `(workspace_id, company_code)` only after legacy duplicate check |
| `leads` | Keep existing `owner_id` assignment; index `(workspace_id, company_id)`, `(workspace_id, relationship_stage)`, `(workspace_id, owner_id)`, `(workspace_id, email)`, `(workspace_id, linkedin_url)` |
| `activities` | Keep legacy `created_by` text for display; add `created_by_user_id`; index `(workspace_id, company_id)`, `(workspace_id, lead_id)`, `(workspace_id, activity_date)` |
| `opportunities` | Add `owner_id` nullable assignment; index `(workspace_id, company_id)`, `(workspace_id, stage)`, `(workspace_id, status)` |
| `tasks` | Keep existing `owner_id` assignment; index `(workspace_id, status)`, `(workspace_id, due_date)`, `(workspace_id, owner_id)` |
| `goals` | Unique `(workspace_id, goal_key)` instead of global `goal_key` uniqueness |
| `signals` | Index `(workspace_id, signal_date)`; keep source URL/provenance |
| `settings` | Unique `(workspace_id, key)` instead of global `key` uniqueness; add `updated_by_user_id` |

Foreign-key behavior:

- `workspace_id`: `RESTRICT` (no accidental hard delete); workspace archival is explicit.
- Assignment/creator references: `SET NULL` on user deletion/deactivation.
- Existing company → child cascades remain, but every child is validated to belong to the same
  workspace before creation/update/deletion.

### 4.9 Reserved Phase 3/4 tables

These are not part of the Phase 1 migration unless the implementation slice includes them. They
are named now so team scoping is designed once:

- `ai_provider_settings`: `workspace_id`, provider, enabled, default model, allowed models,
  encrypted credential reference, last successful test, status. Unique `(workspace_id, provider)`.
- `ai_usage_events`: workspace, user, provider, model, action, token counts and cost estimate;
  no prompt text.
- `integration_connections`: workspace, provider, category, encrypted credential reference,
  scopes, status, connected-by, connected-at, last-checked-at, revoked-at. Unique
  `(workspace_id, provider)` or `(workspace_id, provider, user_id)` for personal connections.

---

## 5. Permission matrix

`✔` = allowed; `own` = only records created by or assigned to the user; `—` = denied.

| Capability | Owner | Admin | Manager | Member | Viewer |
|---|---|---|---|---|---|
| View workspace CRM, dashboard, reports, intelligence | ✔ | ✔ | ✔ | ✔ | ✔ |
| Create companies/leads/activities/opportunities/tasks | ✔ | ✔ | ✔ | ✔ | — |
| Update any CRM record | ✔ | ✔ | ✔ | — | — |
| Update own/assigned CRM record | ✔ | ✔ | ✔ | own | — |
| Delete CRM records | ✔ | ✔ | ✔ | — | — |
| Assign/reassign records | ✔ | ✔ | ✔ | — | — |
| Complete own/assigned tasks | ✔ | ✔ | ✔ | own | — |
| Import CSV | ✔ | ✔ | ✔ | — | — |
| Export CSV/report data | ✔ | ✔ | ✔ | — | — |
| Manage workspace goals/pipeline settings | ✔ | ✔ | ✔ | — | — |
| Invite/remove members | ✔ | ✔ | — | — | — |
| Change roles below Owner | ✔ | ✔ | — | — | — |
| Transfer workspace ownership | ✔ | — | — | — | — |
| Configure AI providers/models/credentials | ✔ | ✔ | — | — | — |
| Manage workspace integrations | ✔ | ✔ | — | — | — |
| View audit log | ✔ | ✔ | — | — | — |
| Archive/delete workspace | ✔ | — | — | — | — |
| Use Nova on permitted records | ✔ | ✔ | ✔ | ✔ | — |

Rules that are not visible in the matrix:

- `Admin` can change roles up to `Admin`; only `Owner` can grant/remove `Owner`.
- `Admin` cannot remove, demote or transfer the last `Owner`.
- `Manager` cannot invite users or change roles.
- `Member` cannot change `owner_id`; new records default to the creator as assignee.
- `Viewer` receives read-only responses; write endpoints return `403`.
- A user with no active workspace receives `409 workspace_required` (not a data response).
- Cross-workspace record access returns `404` for direct IDs, not `403`, to avoid revealing
  whether another workspace's record exists.

### 5.1 Settings scope

| Setting | Scope | Editor |
|---|---|---|
| Name, email, designation, timezone, avatar | User | Self (profile route); Admin cannot impersonate |
| Target markets, service portfolio, pipeline stages | Workspace | Admin/Owner |
| Goals and targets | Workspace | Manager+ |
| Nova provider allowlist, defaults, credentials | Workspace | Admin/Owner |
| Integration connections and tokens | Workspace (or user for personal OAuth) | Admin/Owner; personal owner for own connection |
| Session and audit diagnostics | User/workspace | Self; audit Admin+ |

The existing `Setting.key` and `Goal.goal_key` global uniqueness must be replaced by composite
workspace uniqueness. Existing `settings.profile` writes must become authenticated self-profile
writes, not a lookup of the first user.

---

## 6. Authentication, sessions and invitations

### 6.1 Password and session handling

- Hash passwords with Argon2id via a maintained library (proposed `pwdlib[argon2]` or
  `argon2-cffi`; add the dependency only in the implementation slice).
- Minimum password policy: length and common-password checks; no password ever logged.
- Session token: `secrets.token_urlsafe(32)`; store only SHA-256 hash.
- Cookie: `bd_session`, `HttpOnly`, `Secure` in non-development environments, `SameSite=Lax`,
  `Path=/`, no token in URL or browser storage.
- CSRF: double-submit token (`bd_csrf` cookie readable by same-origin JS plus
  `X-CSRF-Token` header); validate on all state-changing authenticated routes.
- Idle timeout and absolute expiry; rotate session on login and privilege changes; revoke all
  sessions on password reset or membership removal.
- Login responses are generic (`invalid credentials`), with rate limiting and lockout.

### 6.2 Registration and first owner

- Local development: allow workspace self-registration behind
  `ALLOW_SELF_SERVICE_WORKSPACE_CREATION=true`. The first user becomes Owner of the new workspace.
- Hosted/production default: self-service workspace creation is disabled; use a one-time
  bootstrap CLI to create the first Owner, then invitations.
- Existing sample user has no password. Do not invent a default password. Provide a CLI command
  such as `python -m backend.app.cli set-password --email ...` or a one-time reset token.
- Email verification is required before invitations/recovery are considered fully functional.
  If no email provider is configured, display an explicit "email delivery not configured" state
  and provide a local development outbox; never claim the email was sent.

### 6.3 Invitation acceptance

1. Admin creates an invitation for a normalized email and role below Owner.
2. Raw token is sent by email (or shown in the development outbox); only its hash is stored.
3. New user: accept page creates the account with the invited email, sets a password, verifies
   the email via the invitation, and creates the membership.
4. Existing user: must be logged in with the same email; acceptance creates the membership.
5. Token is single-use, expires (default 7 days), and is revoked on acceptance, removal or
   explicit revocation.
6. Acceptance cannot grant Owner; ownership transfer is a separate Owner-only operation.

### 6.4 Ownership transfer

Only the current Owner can initiate. Target must be an active member. In one transaction:
target becomes `Owner`, previous Owner becomes `Admin`, `Workspace.owner_user_id` updates, and an
`workspace.owner_transferred` audit event is written. Removing/demoting the last Owner is blocked.

---

## 7. Workspace authorization and query enforcement

### 7.1 Dependency chain

Proposed backend dependencies:

```python
get_current_user()      # validates session cookie, returns active User
get_active_workspace()  # validates session.active_workspace_id against active membership
require_permission(...)  # role/permission check; returns RequestContext
get_db()                 # unchanged session lifecycle, with rollback on failure
```

`RequestContext` should contain at least:

```text
user, workspace, membership, role, permissions, session
```

Routes should never accept `workspace_id` as an authorization input. If a workspace ID appears in
a request, it is only a selector that must match an active membership.

### 7.2 Query helper pattern

Introduce a central helper for every tenant-owned model:

```python
def workspace_query(db, model, workspace_id):
    return db.query(model).filter(model.workspace_id == workspace_id)
```

Then every list/detail/mutation uses the helper or an equivalent explicit filter. Nested queries
must include `workspace_id` even when they also filter by `company_id`/`lead_id`. This is required
because a forged foreign key could otherwise expose another workspace's nested records.

### 7.3 Service signatures

Services that currently query globally must receive a context and scope explicitly:

- `calculate_monthly_report(db, workspace_id, ...)`
- `get_intelligence_overview(db, workspace_id)`
- `process_natural_language_search(query, db, workspace_id)`
- `import_companies_csv(..., db, workspace_id, actor_user_id, permissions)`
- `import_leads_csv(..., db, workspace_id, actor_user_id, permissions)`
- `NovaService`/orchestrator receives `RequestContext` and calls a scoped context assembler.

### 7.4 Foreign-key validation on writes

For every create/update:

- Verify the target company, lead, opportunity, task and activity belong to the active workspace.
- Verify a lead's `company_id` belongs to the same workspace.
- Verify an opportunity's company and optional lead belong to the same workspace.
- Verify an activity's lead (if supplied) belongs to the same workspace and company.
- Reject cross-workspace IDs with `404`/`422`; never silently attach to a first record.

### 7.5 Error contract

| Situation | Status |
|---|---|
| Missing/invalid/expired session | `401` |
| Authenticated but no active workspace | `409 workspace_required` |
| Role/permission denial | `403` |
| Record not in active workspace / not found | `404` |
| Validation failure | `422` |
| Duplicate/invitation conflict | `409` |
| Expired/used/revoked invitation | `410` or generic `400` |
| Rate limited | `429` |

---

## 8. Tenant-owned surface inventory

All of the following must be workspace-scoped and covered by isolation tests.

### 8.1 Route groups

| Route group | Operations to scope | Minimum permission |
|---|---|---|
| `/api/dashboard` | metrics, pipeline, goals, actions, brief | `crm.read` |
| `/api/leads` | list/detail/create/update/delete; nested activities/tasks/opportunities | read/create/update/delete as matrix |
| `/api/companies` | list/detail/create/update/delete; nested decision makers/opportunities/signals/activities/fit data | read/create/update/delete as matrix |
| `/api/activities` | list/create | read/create; append-only |
| `/api/opportunities` | list/create/update/delete | read/create/update/delete as matrix |
| `/api/tasks` | list/create/update/delete | read/create/update/delete as matrix |
| `/api/goals` | list/update | read; update Manager+ |
| `/api/intelligence` | overview/signals/search | `crm.read` |
| `/api/reports` + subroutes | overview/engagement/pipeline/services/regions | `crm.read`; export separately |
| `/api/settings` | workspace settings/profile | read; workspace edit Admin/Owner; profile self |
| `/api/ai/*` | chat/outreach/company/report analysis | `crm.read` + Member+; provider config Admin/Owner |
| `/api/search` | companies/leads/opportunities | `crm.read` |
| `/api/import-export/import/*` | CSV import | Manager+; audit |
| `/api/import-export/export/*` | CSV/report export | Manager+; audit |
| `/api/import-export/google-sheets/sync` | stub | Disable or label unavailable until real OAuth |
| `/api/extension/*` | capture endpoints | **Unregister in Phase 1**; no approved extension path |
| `/health`, `/`, `/docs` | non-tenant | Public health; docs restricted in production if needed |
| New `/api/auth/*` | login/logout/me/password/verify | Public/auth-specific |
| New `/api/workspaces/*` | list/create/activate/members/invitations/roles/transfer | membership/role checks |

There are 50 existing API operations in the baseline contract. Every tenant-owned operation must
gain an authorization dependency; new auth/workspace routes add operations.

### 8.2 Service/data-access paths

| Path | Required change |
|---|---|
| `routes/dashboard.py` | replace hardcoded values with workspace-scoped queries (Phase 2) |
| `services/report_calculator.py` | add workspace filter to every goal/CRM query |
| `services/intelligence_engine.py` | scope companies/signals/leads/opportunities; remove fixed IDs |
| `services/import_service.py` | scope duplicate checks/company matching/exports; remove first-company fallback |
| `ai/nova_service.py` | scope every entity context lookup; enforce `RequestContext`; no cross-tenant context |
| `services/seed_data.py` | seed only explicit demo workspace in development; never production |
| `routes/settings.py` | split user profile from workspace settings; no `User.first()` |
| `routes/search.py` | add workspace filter to every model |
| `routes/extension.py` | unregister/deprecate; no public unauthenticated capture |
| CSV exports | workspace filter + `crm.export` + audit event |
| AI context assembly | workspace + role + private-field filtering before provider call |

---

## 9. Migration strategy

### 9.1 Migration sequence

1. **Back up** `bd_copilot.db`; never migrate the only copy. Use the existing
   `backups/bd_copilot.baseline-2026-11-26.db` and create a pre-migration copy.
2. Add an **initial baseline revision** (`0001_initial_schema`) describing the current nine
   tables. For the existing database, verify the schema then `alembic stamp 0001`; for a fresh
   database, run `alembic upgrade head`.
3. Add **`0002_team_tenancy`**:
   - create workspaces, memberships, invitations, sessions, tokens, audit tables;
   - add auth columns to `users`;
   - add nullable workspace/creator/owner columns to existing tables;
   - create the default workspace and Owner membership from the first existing user;
   - backfill every tenant row to that workspace;
   - set creator/assignee values where the legacy data makes the mapping unambiguous;
   - make `workspace_id` non-null;
   - add foreign keys, indexes and composite uniqueness using Alembic batch operations for
     SQLite.
4. Verify row counts and IDs before/after. A migration must fail closed if records exist but no
   user/owner can be determined; do not invent an owner silently.
5. Install the auth bootstrap (CLI or one-time setup token), then update the application to use
   migrations instead of `create_all()`/startup seeding.
6. Add an explicit development-only demo seed command. Production startup must not seed data.

### 9.2 Existing data mapping

- Default workspace name: `Default Workspace`; slug `default`; `is_demo=true` when migrating the
  known sample database. Confirm this label with the user/CLI rather than guessing in production.
- First existing `User` becomes Owner/member of the default workspace. Additional users would
  become Members only after an explicit assignment; Phase 1 has no reliable role history.
- All existing companies/leads/activities/opportunities/tasks/goals/signals/settings map to the
  default workspace.
- Existing `Lead.owner_id` and `Task.owner_id` remain assignment values. Existing
  `Activity.created_by` text is retained for display; new activities get a real
  `created_by_user_id`.
- Existing `Goal.goal_key`/`Setting.key` values stay unchanged; composite uniqueness is added
  after checking for duplicates.
- Existing sample emails/contacts remain demo data; do not send invitations or emails to them.

### 9.3 Rollback

The schema downgrade can drop new tables/columns, but it cannot restore deleted data. The safe
rollback is restore-from-backup plus `alembic stamp` to the prior revision. Document and test this
path; do not promise a reversible data downgrade for auth/audit records.

### 9.4 Test and fresh-install paths

- Tests: create a temporary SQLite DB, run `alembic upgrade head`, then seed minimal fixtures.
  Keep `tests/conftest.py` isolation.
- Fresh install: `alembic upgrade head`; create first Owner via CLI/registration; optionally seed
  demo data into a workspace explicitly marked `is_demo=true`.
- Add a migration test that copies a fixture of the legacy schema, upgrades it, and asserts IDs,
  relationships, counts and default workspace membership.

---

## 10. API and frontend changes

### 10.1 New API surface

Proposed (exact paths can be adjusted before implementation):

```text
POST   /api/auth/register                 # dev/local self-service or bootstrap
POST   /api/auth/login
POST   /api/auth/logout
GET    /api/auth/me                       # user, memberships, active workspace, permissions
POST   /api/auth/password/forgot
POST   /api/auth/password/reset
POST   /api/auth/email/verify

GET    /api/workspaces
POST   /api/workspaces
POST   /api/workspaces/{id}/activate
GET    /api/workspaces/{id}/members
POST   /api/workspaces/{id}/invitations
POST   /api/invitations/{token}/accept
PATCH  /api/workspaces/{id}/members/{user_id}   # role/status
DELETE /api/workspaces/{id}/members/{user_id}
POST   /api/workspaces/{id}/transfer-ownership
GET    /api/workspaces/{id}/audit
```

Existing CRM paths remain unchanged and become workspace-scoped through the session context.
Response schemas gain `owner_id`, `created_by_user_id`, `workspace_id` where appropriate; do not
remove existing fields without a versioned/documented decision.

### 10.2 Frontend

- Add login, invitation-acceptance and password-reset screens. Keep the existing visual identity.
- `ApiService.request` must use `credentials: 'include'`, send the CSRF header, and handle
  `401`/`403`/`409 workspace_required` centrally.
- Add a workspace switcher to the header or sidebar; switching calls the activate endpoint and
  refreshes the current page.
- Replace hard-coded “Demo Owner”/avatar text with `/api/auth/me`.
- Add Team/Workspace settings cards for members, invitations, roles, audit and workspace details.
- Hide or disable actions the current role cannot perform; the server remains authoritative.
- Never store session/provider/integration tokens in `localStorage`.
- Remove/disable the current extension-related status copy; show honest “not configured” states.

---

## 11. Audit events and security controls

Minimum audit actions:

- `auth.login`, `auth.logout`, `auth.login_failed`, `auth.password_reset`
- `workspace.created`, `workspace.updated`, `workspace.archived`
- `membership.invited`, `membership.accepted`, `membership.role_changed`,
  `membership.suspended`, `membership.removed`
- `workspace.owner_transferred`
- `record.created`, `record.updated`, `record.deleted`, `record.assigned`
- `import.completed`, `export.created`
- `ai.settings_updated`, `ai.provider_tested`, `ai.generation_requested`
- `integration.connected`, `integration.disconnected`, `integration.sync_failed`

Audit metadata allow-list examples: record type/ID, changed field names (not values for sensitive
fields), provider/model, token counts, export row count, invitation role. Exclude passwords,
tokens, OAuth codes, provider keys and prompt/response bodies.

Additional Phase 1/6 controls:

- Replace wildcard CORS with `CORS_ORIGINS` allowlist.
- Rate-limit login, invitation acceptance, password reset, AI and export endpoints.
- Validate upload size/type and CSV rows; no first-company fallback.
- Escape all dynamic strings rendered via `innerHTML`; treat LLM output as text.
- Keep the server bound to localhost until auth, tenancy and HTTPS are verified.

---

## 12. Test plan

### Fixtures

- Two workspaces (A and B) and users: Owner, Admin, Manager, Member, Viewer.
- Memberships with valid/invalid/expired invitations.
- CRM records in both workspaces, including nested company→lead→activity/task/opportunity chains.
- Legacy-schema fixture for migration tests.
- Auth client fixture that logs in and selects a workspace.

### Required tests

1. **Auth lifecycle:** register/login/logout, invalid credentials, expired/revoked session,
   CSRF rejection, password reset single-use, email verification, session revocation on password
   change/membership removal.
2. **Workspace lifecycle:** create, switch, invite, accept (new/existing user), expiry, reuse,
   revoke, role change, removal, last-owner protection, ownership transfer.
3. **Permission matrix:** parametrized route tests for each role; assert `403` vs `404` semantics.
4. **Cross-workspace isolation:** for every list/detail/create/update/delete route, IDOR attempts,
   nested resources, search, dashboard/reports/intelligence, exports, CSV import, AI context,
   settings and future integration callbacks. Workspace A must never see B counts/records.
5. **Foreign-key isolation:** cannot attach a lead to another workspace's company; cannot create
   an opportunity with a cross-workspace lead/company; cannot move records across workspaces.
6. **Migration:** fresh upgrade; legacy copy upgrade; row/ID/relationship preservation; default
   workspace membership; fail-closed behavior.
7. **Frontend:** JS syntax; auth/workspace state transition tests where feasible; no secret/token
   in browser storage.
8. **Existing baseline:** keep/adapt the 8 API tests so they remain green with an authenticated
   fixture; add `401` tests for every tenant route.

---

## 13. Implementation slices and exact file plan

No application files should be edited until this design is approved.

### Slice 1A — Schema and migrations only

New:
- `backend/alembic/versions/0001_initial_schema.py`
- `backend/alembic/versions/0002_team_tenancy.py`
- `backend/app/models/team.py` (or add team models to `models/models.py`; choose one and update
  imports consistently)
- `backend/app/auth/permissions.py`
- `tests/test_migrations.py`

Modified:
- `backend/app/models/models.py` (tenant columns/relationships)
- `backend/app/models/__init__.py`
- `backend/alembic/env.py` if import/comparison settings need adjustment
- `tests/conftest.py` (run migrations instead of `create_all`)

### Slice 1B — Authentication core

New:
- `backend/app/auth/passwords.py`
- `backend/app/auth/sessions.py`
- `backend/app/auth/dependencies.py`
- `backend/app/routes/auth.py`
- `backend/app/schemas/team.py`
- `backend/app/cli.py`
- `tests/test_auth.py`

Modified:
- `backend/app/config.py`
- `.env.example`
- `requirements.txt` (auth hashing dependency)
- `backend/app/main.py` (router registration; no startup seed)

### Slice 1C — Workspaces, memberships, invitations

New:
- `backend/app/routes/workspaces.py`
- `backend/app/services/workspace_service.py`
- `backend/app/services/audit_service.py`
- `tests/test_workspaces.py`
- `tests/test_permissions.py`

### Slice 1D — Tenant enforcement across existing routes/services

Modified (all require `RequestContext`/workspace filters):
- `backend/app/routes/dashboard.py`
- `backend/app/routes/leads.py`
- `backend/app/routes/companies.py`
- `backend/app/routes/activities.py`
- `backend/app/routes/opportunities.py`
- `backend/app/routes/tasks.py`
- `backend/app/routes/goals.py`
- `backend/app/routes/intelligence.py`
- `backend/app/routes/reports.py`
- `backend/app/routes/settings.py`
- `backend/app/routes/ai.py`
- `backend/app/routes/search.py`
- `backend/app/routes/import_export.py`
- `backend/app/services/report_calculator.py`
- `backend/app/services/intelligence_engine.py`
- `backend/app/services/import_service.py`
- `backend/app/ai/nova_service.py`
- `backend/app/services/seed_data.py`
- `backend/app/main.py` (unregister extension router; CORS allowlist)
- `tests/test_api.py` (authenticated workspace context)
- `tests/test_tenant_isolation.py` (new)

### Slice 1E — Frontend team UI

New:
- `frontend/js/pages/auth.js`
- `frontend/js/components/workspace-switcher.js`
- `frontend/css/pages/auth.css`

Modified:
- `frontend/index.html`
- `frontend/js/api.js`
- `frontend/js/app.js`
- `frontend/js/components/header.js`
- `frontend/js/components/sidebar.js`
- `frontend/js/pages/settings.js`
- `frontend/js/pages/mission-control.js`
- `frontend/js/components/nova-copilot.js`
- `frontend/js/pages/relationships.js`
- `frontend/js/pages/accounts.js`
- `frontend/js/pages/reports.js`
- `frontend/js/pages/intelligence.js`

### Slice 1F — Hardening and documentation

- Audit event coverage for auth/membership/record/export/import actions.
- Production CORS allowlist, secure-cookie config, session/CSRF tests.
- Update `README.md`, `.env.example`, `docs/BASELINE.md` and API contract snapshot.
- Add migration/backup/restore runbook.

---

## 14. Environment variables and dependencies

Proposed additions to `.env.example` (placeholders only):

```dotenv
# Auth/session
ALLOW_SELF_SERVICE_WORKSPACE_CREATION=false
SESSION_COOKIE_NAME=bd_session
SESSION_COOKIE_SECURE=true
SESSION_IDLE_MINUTES=60
SESSION_ABSOLUTE_HOURS=12
CSRF_COOKIE_NAME=bd_csrf

# Public URL used in invitation/reset links
APP_BASE_URL=http://localhost:8000

# Space-separated or comma-separated allowlist
CORS_ORIGINS=http://localhost:8000

# Credential encryption for Phase 3/4; generate separately from SECRET_KEY
CREDENTIALS_ENCRYPTION_KEY=

# Email delivery (Phase 1 invitation/reset delivery; may be blank in local dev)
SMTP_HOST=
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_FROM=
```

Dependencies to add only when the relevant slice is implemented:

- `pwdlib[argon2]` or `argon2-cffi` for password hashing.
- `cryptography` for encrypted provider/integration credentials (Phase 3/4).
- Provider SDKs (`openai`, `anthropic`, Google Gemini SDK) only inside Phase 3 adapters.
- Email client/SMTP library only when real invitation/reset delivery is implemented.

No dependency is needed for opaque sessions, SHA-256 token hashes or CSRF tokens; use Python's
standard library.

---

## 15. Multi-provider Nova and LinkedIn implications for the team model

### Nova

- Provider registry and adapters are workspace-scoped. A user may select only a provider/model
  allowed by the workspace admin.
- `RequestContext` is built after workspace/role authorization; the context assembler references
  only records in the active workspace and only fields the role may read.
- Provider credentials are encrypted server-side, never returned, never logged and never placed
  in frontend/extension code.
- No silent fallback. A provider error returns a typed failure; switching providers requires an
  explicit workspace policy and is shown in audit metadata.
- `GEMINI_API_KEY` in current configuration is not a live integration and must not become the
  production credential path.

### LinkedIn

- `LINKEDIN_CAPABILITY_GATES.md` governs scope. No browser extension, DOM reading, inbox scraping,
  automated connections/messages or engagement automation.
- A LinkedIn connection is workspace-level for approved page/lead-sync products and user-level for
  authenticated-member identity/sharing where applicable. Tokens remain server-side and encrypted.
- Capability status must reflect actual developer-app approval, granted scopes and a successful
  API check: `not_configured`, `approval_required`, `approval_pending`, `connected`,
  `token_expired`, `permission_missing`, `disconnected`, `error`.
- Manual entry, user-supplied URLs, consented CSV and other approved sources remain available
  while LinkedIn access is limited.

---

## 16. Decisions requiring owner confirmation

These are the only decisions that materially block implementation:

1. **Login method for Phase 1:** local email/password (recommended, self-contained) vs OIDC-only
   or an external identity provider.
2. **Record visibility:** all active members can read all workspace CRM (recommended) vs
   assigned-only records or private notes in Phase 1.
3. **Member edit rule:** Members may update own/assigned records (recommended) vs all records.
4. **Invitation delivery:** configure SMTP/email now for real invites, or use a development-only
   outbox and explicitly label email as not sent until a provider is configured.
5. **Existing sample user bootstrap:** CLI password setup (recommended) vs one-time reset token.
6. **Workspace deletion:** archive-only in Phase 1 (recommended) vs hard delete with export and
   confirmation.
7. **External approvals (later phases):** LinkedIn developer-app owner/approval status and AI
   provider accounts/keys. These do not block the team schema, but they block live integrations.

The recommended defaults are the ones described in sections 3–6. If these are approved, Phase 1
can begin with Slice 1A without changing the current UI or CRM behavior in the same commit.

---

## 17. Non-goals for Phase 1

- No LinkedIn browser extension, DOM scraper, inbox scraping or automated messaging/connections.
- No live AI provider calls, provider keys or model selection UI.
- No Google Sheets/email/calendar integration implementation.
- No redesign of the existing visual workspace.
- No migration of the stack away from FastAPI/SQLAlchemy/vanilla JavaScript.
- No production deployment with real CRM data until auth, tenancy, migration and isolation tests
  are complete.
