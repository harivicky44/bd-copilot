# Phase 2F — Scalability, Data Quality, CRM Audit and Final Hardening

**Status:** implemented and verified locally; awaiting owner review before Phase 3.

**Primary references:** `docs/PHASE_2_CRM_AUDIT.md`, `docs/PHASE_2_ACCEPTANCE_MATRIX.md`, `docs/PHASE_2B_IMPLEMENTATION.md`, `docs/PHASE_2C_IMPLEMENTATION.md`, `docs/PHASE_2D_IMPLEMENTATION.md`, `docs/PHASE_2E_IMPLEMENTATION.md`.

**Scope boundary:** this phase does not add AI provider calls, LinkedIn API/OAuth, SMTP, Google Sheets sync, calendar sync, FX conversion or automated revenue recognition.

## 1. What changed

### 1.1 Server-side pagination

A shared helper, `backend/app/services/pagination.py`, now owns page validation, envelopes and response headers.

- `page` and `page_size` are optional on the CRM collection endpoints.
- Supplying either parameter returns:

  ```json
  {
    "items": [],
    "total": 0,
    "page": 1,
    "page_size": 25,
    "total_pages": 0
  }
  ```

- Omitting both preserves the legacy list response for older clients.
- `page` must be at least 1; `page_size` must be between 1 and 100.
- Filtering, sorting and workspace scoping happen before the count and limit.
- Ordering is deterministic and workspace-scoped. The ID tiebreaker now follows the requested sort direction, so descending lists can use the `(workspace_id, deleted_at, <sort column>)` indexes instead of a temp B-tree.
- Legacy responses now expose `X-Total-Count`, `X-Page`, `X-Page-Size`, `X-Total-Pages` and `X-Legacy-Capped` rather than silently truncating at the historical cap.

Paginated collections:

- `GET /api/leads`
- `GET /api/companies`
- `GET /api/opportunities`
- `GET /api/tasks`
- `GET /api/activities`
- `GET /api/intelligence/signals`
- `GET /api/goals`
- `GET /api/workspaces/{workspace_id}/audit`

Nested detail tabs and CSV exports are not paginated in this phase; see section 5.

### 1.2 Optimistic concurrency

- `companies`, `leads`, `opportunities`, `tasks`, `activities` and `goals` now have an integer `version` column with SQLAlchemy `version_id_col`.
- Responses include `version`.
- Update and lifecycle inputs accept optional `expected_version`.
- A stale `expected_version` returns `409` with `detail.code = "version_conflict"`, `current_version` and `attempted_version`.
- A retry whose requested field values already match the stored record is treated as an idempotent retry and returns the current record rather than a false conflict.
- A global `StaleDataError` handler returns the same structured `409` when two ORM writes race.
- Omitting `expected_version` preserves legacy API compatibility. The ORM still detects a same-transaction stale write, but a client that reads the latest record and writes without a version precondition is not fully protected. First-party UI edit flows now send versions.

The browser conflict banner preserves the user's unsaved form values and offers **Reload latest** instead of silently discarding them.

### 1.3 Archived-record recovery

Soft-deleted records are excluded from normal lists. Archive-only lists require `crm.delete`.

- `GET /api/leads?archived_only=true`
- `GET /api/companies?archived_only=true`
- `GET /api/opportunities?archived_only=true`
- `GET /api/tasks?archived_only=true`
- `GET /api/activities?archived_only=true`
- `GET /api/intelligence/signals?archived_only=true`

Restore endpoints:

- `POST /api/companies/{id}/restore`
- `POST /api/leads/{id}/restore`
- `POST /api/opportunities/{id}/restore`
- `POST /api/tasks/{id}/restore`
- `POST /api/activities/{id}/restore`
- `POST /api/goals/{id}/restore`
- `POST /api/intelligence/signals/{id}/restore`

Restore behavior:

- IDs, audit history, provenance and workspace ownership are preserved.
- A missing or foreign record returns `404`.
- Parent-chain checks return `409` with a specific instruction when a required company, lead or opportunity is still archived.
- Company restore deliberately does **not** cascade linked leads. Each lead must be restored deliberately and individually.
- Restore checks for exact duplicate collisions. A collision returns `409` with the duplicate review payload; an API caller may resubmit with `allow_duplicate=true` after review.
- Signals now use the same soft-delete model as the other CRM records instead of hard deletion. Signal provenance and audit history are retained.

The Settings page has an authorized **Archived Records** drawer with entity filtering, pagination, row labels, archive timestamps and deliberate restore confirmation. Stale archive loads are ignored so switching entity quickly cannot render a previous entity's results.

### 1.4 CRM audit history

- `GET /api/audit/entity/{entity_type}/{entity_id}` returns paginated record history, actor names, metadata/changed fields and opportunity stage/outcome history.
- Supported entity types: company, lead, opportunity, task, activity, goal and signal.
- A member with `crm.read` may read history for an active record they can read.
- Archived record history is available to `crm.delete` roles; other roles receive `404`.
- `GET /api/workspaces/{workspace_id}/audit` now supports actor, entity type, action substring and local-date range filters with optional pagination.
- The Team audit view exposes the same filters, result counts and page controls.
- Record timelines use stored actor names where available.
- Company cascade deletion now writes a `lead.deleted` audit event for each affected lead, in addition to the `company.deleted` event.
- Opportunity detail includes an audit-history table with timestamp, action, actor and changed fields.

### 1.5 Duplicate detection and CSV hardening

Duplicate matching is normalized (case, punctuation, `www`, URL scheme/trailing slash, email case, legal suffixes). `LeadDuplicateIndex` and `CompanyDuplicateIndex` preload active workspace records once per import, avoiding a full workspace scan per row.

CSV import:

- 2,000,000-byte upload limit and 2,000 data-row limit.
- `.csv` filename requirement and strict `utf-8-sig` decoding; invalid UTF-8 returns `422`.
- Malformed CSV and parser errors return structured failures instead of an unhandled `500`.
- `preview=true` performs a dry run, including detection of duplicates within the preview file.
- Exact duplicates are skipped by default; `allow_duplicates=true` is an explicit reviewed override.
- Row-level `row_errors` and `row_warnings` are returned alongside flat compatibility messages and accurate processed/imported/would-import/skipped/failed counts.
- Preview warnings say "would be imported" rather than claiming a write occurred.
- Row savepoints isolate database failures; a rejected row does not roll back earlier rows.
- Database error text is not returned to the client.
- Imported values retain `imported` provenance; per-row audit records the override flag.

CSV export:

- Formula-injection neutralization now also covers values whose first non-whitespace character is `=`, `+`, `-`, `@`, tab or newline.
- Report exports use the same protection for user-controlled labels.
- Export audit events include the result status/counts.

### 1.6 Archive and analytics consistency

- Opportunities whose lead is archived are now hidden from active opportunity lists, analytics and report opportunity-history calculations, matching task/activity behavior.
- Opportunity detail lookup returns `404` when its company or lead is archived.
- Archived task/activity search uses explicit joins instead of relying on joinedload aliases.
- Signal list and intelligence calculations exclude soft-deleted signals.
- Archived list schemas expose `deleted_at`/`deleted_by_user_id` for leads, companies, opportunities, tasks and activities.

### 1.7 Frontend changes

- Shared `frontend/js/components/pagination.js` with result count, Previous/Next, page indicator and 10/25/50/100 row sizes.
- Relationships, Accounts, Pipeline and Tasks use server pagination, keep filters while changing pages and clamp an out-of-range page after deletions.
- Workspace switching resets page/filter state, preventing stale results from another workspace.
- Version payloads are sent by edit, stage/status and outcome flows where the version is available.
- `showVersionConflict` preserves form input and offers a reload path.
- Settings gained archived-record recovery and CSV preview/result detail.
- Team gained audit filters and pagination.

## 2. Schema and migration

Migration: `backend/alembic/versions/0007_scalability_concurrency.py`.

Upgrade adds:

- `version` on `companies`, `leads`, `activities`, `opportunities`, `tasks` and `goals` (non-null default 1).
- `signals.deleted_at` and `signals.deleted_by_user_id` with an FK to `users` (`SET NULL`).
- List/pagination indexes:
  - `ix_companies_workspace_deleted_updated`
  - `ix_leads_workspace_deleted_updated`
  - `ix_opportunities_workspace_deleted_updated`
  - `ix_tasks_workspace_deleted_due`
  - `ix_tasks_workspace_lead_deleted`
  - `ix_activities_workspace_deleted_date`
  - `ix_opportunities_workspace_lead`
  - `ix_signals_workspace_deleted`
- Audit filters:
  - `ix_audit_events_workspace_entity_created`
  - `ix_audit_events_workspace_action_created`
- Signal company lookup: `ix_signals_workspace_company`.

No CRM rows are rewritten beyond the non-null version default. Downgrade removes the new columns and indexes. The original development database was not migrated or modified during verification.

## 3. Tests and verification

Run from the project root:

```powershell
.\.venv\Scripts\python.exe -m compileall -q backend
.\.venv\Scripts\python.exe -m pytest -q
$env:BD_E2E_PYTHON=(Resolve-Path .\.venv\Scripts\python.exe).Path
& $node e2e\node_modules\playwright\cli.js test --config e2e\playwright.config.js
```

Observed results:

- **Backend: 131 passed**, one known upstream Starlette/httpx `TestClient` deprecation warning.
- **Browser: 53 passed** across 12 specs, including 3 new Phase 2F workflows.
- **Migration tests: 5 passed** (fresh install, legacy upgrade preservation, owner refusal, scoped uniqueness/FKs, downgrade shape).
- **Phase 2F regression file: 9 passed**.
- Frontend page/component/API JavaScript syntax: passed with `node --check`.
- Original `bd_copilot.db` SHA-256: `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C` (unchanged).

New Phase 2F test files:

- `tests/test_phase_2f_hardening.py` — envelope contract/validation, deterministic pagination and workspace isolation, archive exclusion and restore authorization, archived audit access, restore duplicate collisions, stale-version `409` and retry/recovery, concurrent duplicate creation, CSV preview/partial failure/duplicate override/UTF-8/row limit, audit filters, parent-chain restore failures, goal recovery, query-count and generated-scale checks.
- `e2e/tests/hardening.spec.js` — page-size/next-page navigation, stale edit preservation and reload, audit filtering, archived restore and record history.

### 3.1 Generated-scale query measurements

A throwaway, fully migrated SQLite database was seeded with 300 companies, 2,000 leads, 1,000 tasks, 1,000 activities, 300 opportunities, 300 signals and 5,000 audit events. Each request used a logged-in workspace owner.

| Request | Time | SQL SELECTs | Rows |
|---|---:|---:|---:|
| Leads, page 1 (includes session warm-up) | 170 ms | 11 | 2,000 |
| Leads, page 80 | 46 ms | 10 | 2,000 |
| Leads, filter + page | 82 ms | 10 | 1 |
| Leads, legacy response | 130 ms | 10 | 500 returned |
| Companies, page 1 | 80 ms | 10 | 300 |
| Opportunities, page 1 | 79 ms | 7 | 300 |
| Tasks, page 1 | 129 ms | 7 | 1,000 |
| Activities, page 1 | 70 ms | 7 | 1,000 |
| Signals, page 1 | 84 ms | 7 | 300 |
| Workspace audit, page 1 | 41 ms | 6 | 5,000 |
| Workspace audit, action filter | 38 ms | 6 | 5,000 |

`EXPLAIN QUERY PLAN` evidence:

- Lead count and page queries use `ix_leads_workspace_deleted_updated`; the descending page query no longer needs a temp B-tree after the ID tiebreaker was aligned with sort direction.
- Lead-list activity counts use `ix_activities_workspace_lead`.
- Lead-list task counts use the new covering index `ix_tasks_workspace_lead_deleted` instead of a temp B-tree.
- Lead-list opportunity counts use `ix_opportunities_workspace_lead`.
- Provenance batch lookup uses `ix_data_provenance_workspace_entity`.
- Audit pages use the workspace/action indexes and stay flat at 5,000 events.

These are local SQLite measurements, not production capacity guarantees. The generated dataset was disposable and is not part of the repository.

## 4. CI

`.github/workflows/ci.yml` adds three jobs:

1. Backend compile and pytest on Python 3.12.
2. `node --check` for every frontend JavaScript file.
3. Playwright Chromium regression with report and failure artifacts.

The workflow uses the existing `requirements.txt` and `e2e/package-lock.json`. It has been validated by running the same commands locally; it has not yet executed on GitHub Actions.

## 5. Limitations and follow-ups

- **No database-level normalized uniqueness.** Duplicate detection remains application-level. Concurrent creates can still both pass the pre-check, and legacy duplicates must remain valid. A normalized-key + partial-unique-index migration requires a reviewed data cleanup and an explicit `allow_duplicate` escape path.
- **Manual duplicate checks remain workspace-wide reads.** The import path uses precomputed indexes, but manual create/update and `/duplicates` still load active candidates per request. A normalized lookup table is the next step.
- **Nested detail collections are not paginated.** Lead detail activities/tasks/opportunities, company detail tabs and opportunity detail activities/tasks still return their full related sets. Main collection endpoints are bounded.
- **CSV exports are not streamed or paginated.** They remain workspace-wide exports with formula protection and audit events; very large workspaces need streaming or a background export job.
- **Search is not full-text indexed.** `%term%` filters cannot use ordinary B-tree indexes. SQLite FTS/trigram indexing is a follow-up if search volume grows.
- **Optimistic concurrency is opt-in for API clients.** Omitting `expected_version` remains compatible with older clients, but those clients do not get pre-write conflict detection.
- **Signals have no version column.** Their archive/restore actions are permission-checked and audited but do not use `expected_version`.
- **Restore duplicate override is API-only.** The UI shows the conflict and asks the user to review/rename; it does not expose an `allow_duplicate` button.
- **Company restore does not cascade leads.** This is a deliberate safety decision, not a missing cascade.
- **Archived-list detail from audit.** Archived records can be inspected in audit history by `crm.delete` roles, but the archive drawer does not link directly into a full archived-record detail page.
- **CI has not run on GitHub yet.** Local equivalents passed.
- **No AI, LinkedIn, email, calendar, Google Sheets, FX or automated revenue recognition.** These remain Phase 3+ work requiring separate approval and credentials.

## 6. Migration/environment steps

For a local/development database that should receive Phase 2F:

1. Back up the database file first.
2. Run `alembic upgrade head` with the intended `DATABASE_URL`.
3. Verify `alembic_version` is `0007`.
4. Do not run the development seeder against an existing user database.
5. Restart the API process so the new routes and exception handler are loaded.
6. For the untouched original `bd_copilot.db`, no migration was applied during verification; the hash above proves it is unchanged.

If downgrading from `0007` to `0006`, the migration removes the version columns and Phase 2F indexes. Back up first; archived signal records would lose their soft-delete marker on downgrade because `signals` reverts to its prior shape.
