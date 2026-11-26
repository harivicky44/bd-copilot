# Slice 1C — Workspace Authorization and Scoped CRM APIs

**Status:** implemented and tested for the CRM API surface. Workspace switching UI/API, invitations, Nova AI and external integrations remain out of scope.

> **Update:** Slice 1D now adds server-side workspace selection, membership management, invitations and audit APIs. See `docs/SLICE_1D_TEAM.md`. The isolation invariants in this document remain in force.

## Authorization design

Every CRM request now passes through:

1. `get_current_session` — validates the opaque session cookie, expiry/idle timeout, CSRF for unsafe methods, and active user status.
2. `get_current_workspace` — resolves the active workspace only from the server-side session plus an active `WorkspaceMembership` and active `Workspace`.
3. `require_permission` or record-level checks — enforces the approved role matrix.

A browser-supplied `workspace_id` in a header, query string or request body is never consulted for authorization. It is ignored by Pydantic or treated as ordinary data, and the server always writes the authenticated context's workspace ID.

If a user has no active membership, CRM access returns `403`. If a user has multiple active memberships and no server-side active workspace, access returns `409` and fails closed. A single active membership is selected server-side automatically.

## Role enforcement

| Capability | Owner | Admin | Manager | Member | Viewer |
|---|---|---|---|---|---|
| Read CRM / dashboard / reports / intelligence / search | ✔ | ✔ | ✔ | ✔ | ✔ |
| Create CRM records | ✔ | ✔ | ✔ | ✔ | — |
| Update any record | ✔ | ✔ | ✔ | — | — |
| Update created/assigned record | ✔ | ✔ | ✔ | own | — |
| Delete records | ✔ | ✔ | ✔ | — | — |
| Assign records | ✔ | ✔ | ✔ | — | — |
| Import/export CSV | ✔ | ✔ | ✔ | — | — |
| Goals | ✔ | ✔ | ✔ | — | — |
| General workspace settings | ✔ | ✔ | — | — | — |
| Pipeline-stage settings | ✔ | ✔ | ✔ | — | — |
| Profile (self) | ✔ | ✔ | ✔ | ✔ | ✔ |
| Use existing Nova draft endpoints | ✔ | ✔ | ✔ | ✔ | — |

Record-level updates for Members use `created_by_user_id` or `owner_id`. There is no private-record visibility; all active workspace members can read shared CRM records.

## Query audit

Current inventory: **47 `db.query` call sites** across 12 files. The old 78-site inventory included the now-removed unregistered extension router and earlier global query patterns.

| File | Call sites | Scope treatment |
|---|---:|---|
| `backend/app/ai/nova_service.py` | 11 | Workspace-filtered lead/company/activity/signal/task/opportunity context |
| `backend/app/auth/dependencies.py` | 2 | Session and workspace-membership identity checks |
| `backend/app/cli.py` | 1 | User identity by email |
| `backend/app/routes/auth.py` | 1 | Login user identity by email |
| `backend/app/routes/companies.py` | 3 | Workspace-scoped company child counts |
| `backend/app/routes/leads.py` | 3 | Workspace-scoped lead child counts |
| `backend/app/routes/settings.py` | 2 | Current-user profile and email uniqueness |
| `backend/app/services/import_service.py` | 6 | Workspace-scoped duplicate/company/lead/export queries |
| `backend/app/services/intelligence_engine.py` | 6 | Workspace-filtered companies/signals/opportunities |
| `backend/app/services/report_calculator.py` | 6 | Workspace-filtered goals, companies, leads, activities, opportunities, tasks |
| `backend/app/services/seed_data.py` | 1 | Development/test seed guard only |
| `backend/app/services/workspace_scope.py` | 5 | Shared workspace query helper, membership/assignee validation and delete guards |

A heuristic source audit found **0 tenant-model query blocks without a `workspace_id` filter**. Identity queries (`User`, `UserSession`, `WorkspaceMembership`) and the development-only seed guard are intentionally not tenant-scoped.

`backend/app/routes/extension.py` was deleted because it was unregistered and contained legacy unscoped capture queries.

## Scoped operations

The following are workspace-scoped and tested:

- Companies, leads, activities, opportunities, tasks, goals, signals and settings.
- List, detail, create, update and delete endpoints (where exposed).
- Dashboard counts, goals, action items and morning brief.
- Reports: goals, funnel, engagement, regions, services, monthly trend, outreach, analysis and recommendations.
- Intelligence: radar, hiring/LinkedIn signals, recommendations, market statistics and natural-language search.
- Global search.
- CSV company/lead import, export and report export.
- Nova template context lookups.
- Settings/profile current-user reads and writes.

## Write behavior

- `workspace_id` is populated from `RequestContext`.
- `created_by_user_id` is populated from the authenticated user.
- `settings.updated_by_user_id` is populated on writes.
- Company/opportunity owners default to the authenticated user.
- New leads/tasks default to the authenticated user.
- Lead assignment validates that the assignee is an active member of the same workspace; Members may assign only to themselves, while Manager+ may assign to active members.
- Existing lead/task assignments are preserved on updates; no assignment fields are accepted through update schemas.
- Lead company changes, activities, opportunities and tasks validate both related records against the active workspace; cross-workspace IDs return `404`, and same-workspace mismatches return `422`.
- Deleting a company or lead first checks for child records owned by another workspace and returns `409` rather than cascading cross-tenant data.
- CSV imports cannot choose a workspace and cannot attach a lead to a company outside the active workspace. There is no first-company fallback.
- CSV exports and report exports are workspace-filtered.
- The temporary global CRM write `409` guard was removed because the corresponding writes now have real workspace handling.

## Special fixes

- `GET /api/settings` returns the authenticated user's profile, not the first user.
- `PUT /api/settings/profile` updates only the authenticated user and accepts a whitelist of profile fields.
- Workspace setting updates are scoped and permissioned by key; unknown keys are rejected.
- Dashboard/report/intelligence metrics no longer use the old fixed sample values in production paths.
- Activity relation validation checks company/lead workspace and company ownership.
- Opportunity and task relation validation checks company/lead workspace and consistency.
- Cross-workspace delete cascades are guarded.

## Tests

Final suite: **45 passed**, one pre-existing FastAPI/httpx TestClient deprecation warning.

`tests/test_workspace_isolation.py` creates two independent workspaces with independent users, records, roles and settings. It covers:

1. Workspace-local reads.
2. Foreign ID detail access → `404`.
3. Foreign updates/deletes → `404`.
4. Foreign relationship references → `404`/`422`.
5. Cross-workspace assignment rejection and same-workspace role-aware assignment.
6. Browser-supplied workspace IDs/headers ignored.
7. Dashboard totals and goals differ by workspace.
8. CSV company/lead exports are isolated.
9. CSV imports cannot attach to foreign companies and cannot inject ownership.
10. Search/relationship history/reports are isolated.
11. Profile reads/writes use the authenticated user.
12. Owner/Admin/Manager/Member/Viewer enforcement.
13. Unauthenticated requests → `401`.
14. No-membership users → `403`.
15. Multiple memberships without server-side selection → `409`.
16. Server-side selected workspace resolves correctly for multi-membership users.
17. Cross-workspace child deletes are guarded.

The existing 29 prefixed tests were adapted to the authenticated workspace context and continue to pass.

## Database migration

No new migration was required. Slice 1C uses the accepted `0001`/`0002` schema:
workspace ownership, membership, creator/owner columns, indexes and composite constraints already exist.

## Manual steps

Use the verified migrated copy, never the original `bd_copilot.db`:

```powershell
$env:DATABASE_URL = "sqlite:///C:/path/to/verified/migrated-copy.db"
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

The sample user still needs the Slice 1B CLI password bootstrap:

```powershell
.\.venv\Scripts\python.exe -m backend.app.cli set-password --email demo.owner@example.test
```

Then use `POST /api/auth/login`, keep the `bd_session` cookie, and send `X-CSRF-Token` on unsafe requests.

## Remaining limitations

- No workspace-switching UI or API is included. Multi-membership users fail closed until a future slice establishes server-side selection.
- No invitations or membership-management endpoints.
- No frontend login/workspace UI; the existing UI does not send cookies/CSRF yet.
- Report period labels are accepted but date filtering is not yet applied to the report calculations.
- Company fit matrix/top-opportunity scorecards remain hardcoded product scorecards, not record-derived values.
- Nova remains deterministic template generation, now workspace-scoped; no provider integration.
- Settings still returns legacy seeded integration metadata; no Google Sheets/email/calendar integration is implemented, and the Sheets sync endpoint returns `501`.
- No audit events were added in this slice.
- No production deployment should use real CRM data until the frontend/auth integration, workspace selection, migrations and deployment hardening are complete.
