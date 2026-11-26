# Phase 2C — Contact and Account Lifecycle Completion

**Status:** implemented and verified.

**Implementation commit:** `PENDING_COMMIT`

**Scope:** Phase 2C only. Opportunity lifecycle redesign, task assignment redesign, calculated reporting, external integrations, Nova providers and LinkedIn APIs were not started.

---

## 1. Pre-implementation findings

- `Company` previously cascaded hard deletes to leads, activities, opportunities, signals and tasks. `Lead` cascaded to activities and tasks; opportunities used `SET NULL`.
- Companies and leads had CRUD, but no duplicate detection, deletion impact, notes endpoint, owner-name output, owner filter, supported sort controls or soft-deletion fields.
- Relationships already supported stage updates and editing the lead summary note, but had no edit form, delete flow, assignment picker, duplicate warning or audit history.
- Accounts supported company-code editing only; there was no general profile edit, delete, owner picker or persistent note flow.
- `AuthPage.selectWorkspace` did not refresh `AppState.members`, so assignment selectors were empty after choosing a workspace from the login chooser. This was fixed.
- Backend warnings were classified as:
  - **78** Python 3.12 SQLite default-datetime-adapter deprecations caused by datetime binds in the `0003` provenance backfill. The backfill now uses SQL `CURRENT_TIMESTAMP`, removing these warnings.
  - **1** Starlette/httpx `TestClient` deprecation from the installed dependency stack. It is upstream and remains documented below.

---

## 2. Changed files

### Database and backend

- `backend/alembic/versions/0004_contact_account_lifecycle.py` (new)
- `backend/app/models/models.py`
- `backend/app/models/__init__.py` (unchanged in this phase except existing exports)
- `backend/app/schemas/schemas.py`
- `backend/app/services/workspace_scope.py`
- `backend/app/services/duplicate_service.py` (new)
- `backend/app/services/lifecycle_service.py` (new)
- `backend/app/services/audit_service.py`
- `backend/app/services/import_service.py`
- `backend/app/services/report_calculator.py`
- `backend/app/services/intelligence_engine.py`
- `backend/app/services/company_assessment.py`
- `backend/app/ai/nova_service.py`
- `backend/app/routes/companies.py`
- `backend/app/routes/leads.py`
- `backend/app/routes/activities.py`
- `backend/app/routes/tasks.py`
- `backend/app/routes/opportunities.py`
- `backend/app/routes/intelligence.py`
- `backend/app/routes/search.py`
- `backend/app/routes/dashboard.py`
- `backend/app/routes/import_export.py`
- `backend/alembic/versions/0003_crm_provenance_foundation.py` (warning-only timestamp change)

### Frontend

- `frontend/js/pages/relationships.js`
- `frontend/js/pages/accounts.js`
- `frontend/js/pages/auth.js`
- `frontend/js/pages/settings.js`
- `frontend/js/state.js`
- `frontend/js/api.js`

### Tests

- `tests/test_phase_2c_lifecycle.py` (new)
- `tests/test_migrations.py`
- `e2e/tests/lifecycle.spec.js` (new)
- `e2e/tests/api-contract.spec.js` (updated delete-confirmation contract)

---

## 3. Lead lifecycle

Implemented:

- create, read, update and soft-delete
- owner assignment and reassignment with active-workspace-member validation
- stage and priority validation using the shared CRM vocabulary
- company association validation against the active workspace
- backend search by name, title, department, email and company
- filters for stage, owner, company, country and priority
- allowed sort fields: `updated_at`, `created_at`, `full_name`, `next_follow_up_at`, `relationship_stage`, `priority`
- next follow-up timestamp storage in UTC
- persistent notes with author and timestamp
- activity, task and opportunity counts
- complete audit history in the detail response
- frontend edit form, quick owner reassignment, notes, history tab and delete-impact dialog

Invalid sort fields, stages and assignment targets return `422` or `403` as appropriate.

---

## 4. Company lifecycle

Implemented:

- create, read, update and soft-delete
- owner assignment and reassignment
- backend search by name, code, city, country and industry
- filters for owner, priority, relationship status and country
- allowed sort fields: `updated_at`, `created_at`, `company_name`, `priority`, `relationship_status`, `account_health_score`
- persistent account notes
- description and stored-research summary editing
- associated leads/decision makers with owner names
- associated opportunities and activities
- provenance source labels for recorded attributes
- frontend edit form, owner picker, notes, history tab and delete-impact dialog

No revenue, employee count, founded year, health, fit score, industry or opportunity is fabricated. Missing values remain null and render as “Not recorded”, “Not assessed” or an explicit empty state.

---

## 5. Assignment and reassignment

- Existing `owner_id`, `created_by_user_id`, `WorkspaceMembership` and `validate_assignee` were reused.
- Assignees must be active members of the active workspace.
- Owner/Admin/Manager can assign or reassign any workspace record.
- Members can update records they created or are assigned to.
- Members cannot reassign records to another user; the API returns `403`.
- Viewers are read-only.
- `owner_name` and `created_by_name` are returned by list/detail APIs and displayed in the UI.
- Reassignment writes `lead.reassigned` / `company.reassigned` audit events.
- Previous owners are visible in the History tab, resolved from audit metadata.

---

## 6. Duplicate detection strategy

Normalization is shared by API checks, create/update validation and CSV imports in `duplicate_service.py`.

Lead identifiers:

- normalized email: trim, lowercase
- normalized LinkedIn profile URL: host/path normalized, `www` removed, query/fragment removed, trailing slash removed
- possible match: same normalized full name at the same company when no exact identifier exists

Company identifiers:

- normalized company name: case, whitespace, punctuation and `&` normalization
- website domain: scheme/path/`www` removed
- company code: trimmed, case-insensitive
- LinkedIn company URL: same URL normalization as leads
- possible match: same company name after removing a legal suffix (`Ltd`, `Limited`, `Inc`, `LLC`, `GmbH`, etc.) but not an exact normalized-name match

Behavior:

- Exact matches are blocked on create/update with `409` unless the caller explicitly resubmits `allow_duplicate=true` after review.
- Possible matches are returned as warnings and do not block creation.
- Duplicate checks are active-workspace-only and exclude soft-deleted records.
- Matches include the reason, confidence (`exact`/`possible`) and matching field names/values.
- CSV imports skip exact duplicates, import possible duplicates with row warnings, and use the same normalization for company references.
- No normalized unique database constraints were added. Existing workspaces may contain legitimate duplicates, so enforcement remains application-level. No migration can fail on existing duplicate data.

### Merge behavior

No automatic merge and no merge UI were added in Phase 2C. Duplicate warnings are a review/confirmation flow; users resolve records by editing or creating with explicit confirmation. A future merge workflow must be role-restricted, preview relationships, preserve activities/notes and be transactional.

---

## 7. Relationship history and notes

- Persistent notes are stored as `Activity` records with type `Note`; no duplicate notes table was introduced.
- Note endpoints:
  - `POST /api/leads/{id}/notes`
  - `POST /api/companies/{id}/notes`
- Notes record author, timestamp, workspace and provenance.
- Note text is not copied into audit metadata; the activity ID is referenced.
- `LeadDetailOut` and `CompanyDetailOut` now include safe `audit_events`.
- History shows creator, current owner, previous assignments, stage/status changes, notes, activities and audit actor.
- Audit events remain the source for assignment and stage history; activities remain the source for interactions and notes.

---

## 8. Deletion policy

- Companies and leads use **soft deletion** (`deleted_at`, `deleted_by_user_id`).
- Delete APIs require an impact review; if related records exist, `confirm=true` is required or the API returns `409` with impact counts.
- Company archival also soft-deletes its active leads.
- Activities, tasks, opportunities, signals, notes and audit events are retained.
- List/search/export/report/intelligence queries exclude archived companies and leads; child lists exclude records whose parent account is archived.
- Cross-workspace child references are still refused before deletion.
- No hard delete route is exposed. No restore UI was added; rows remain recoverable at the database level.
- Deletion writes `company.deleted` / `lead.deleted` audit events with soft-delete status, impact counts and affected lead IDs for companies.

---

## 9. Schema changes and migration

Revision `0004` adds:

- `companies.deleted_at`
- `companies.deleted_by_user_id` (FK to `users`, `SET NULL`)
- `companies` workspace/deleted index
- `leads.deleted_at`
- `leads.deleted_by_user_id` (FK to `users`, `SET NULL`)
- `leads` workspace/deleted index

Existing rows receive `NULL` soft-delete markers. No values are cleared. The migration uses Alembic batch operations for SQLite.

Verified:

- fresh database install reaches `0004`
- legacy database upgrade preserves IDs, relationships, values and provenance
- workspace-scoped uniqueness and foreign keys remain valid
- downgrade to `0001` removes the new lifecycle columns/indexes and preserves CRM rows
- original `bd_copilot.db` was not migrated or modified
- original SHA-256: `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`

---

## 10. Permissions and workspace isolation

- Owner/Admin/Manager retain CRM create/update/delete/assign/export permissions.
- Members can create records and update records they created or are assigned to.
- Members cannot delete records or reassign to other users.
- Viewers remain read-only.
- Duplicate checks and every list/detail/update/delete/notes/history route use the server-side active workspace.
- Browser-supplied workspace IDs remain untrusted.
- Cross-workspace company/lead IDs return `404`; duplicate checks never inspect another workspace.
- Archived records are excluded from active-workspace queries and exports.

---

## 11. Testing

### Backend

```text
pytest -q
99 passed, 1 warning
```

The warning is the upstream Starlette/httpx `TestClient` deprecation. The former 78 SQLite adapter warnings were removed.

Phase 2C coverage includes:

- lead CRUD, assignment, reassignment, stage changes, notes, history and archive
- company CRUD, owner assignment, notes, history and archive
- exact and possible lead duplicate matches
- normalized email and LinkedIn URLs
- exact normalized company name, website domain and company code duplicates
- legal-suffix possible duplicates
- associated leads and owner filters
- CSV duplicate detection, warning output and normalized company reference resolution
- deletion impact and soft-delete preservation
- provenance preservation after assignment and archive
- cross-workspace access rejection and duplicate scope
- viewer/member role behavior
- last-write-wins updates with both audit events
- migration fresh/upgrade/downgrade

### Browser

```text
npm test (e2e)
42 passed
```

New Playwright coverage:

- lead edit, quick owner reassignment, persistent note, history, duplicate warning and archive
- company edit, owner reassignment, persistent note, history, duplicate warning and archive
- viewer read-only lifecycle controls

The complete existing auth, invitation, tenancy, CRM, Nova, role, security and API-contract suites remain green.

### Other checks

- Python `compileall`: passed.
- Frontend JavaScript syntax: passed for all `frontend/js/**/*.js` and the new Playwright spec.
- `git diff --check`: no whitespace errors.
- Original database hash unchanged.

---

## 12. Outstanding warnings

- `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.`
  - Origin: installed FastAPI/Starlette test client dependency.
  - Not introduced by Phase 2C; no application behavior depends on it.
  - Resolution belongs to a dependency upgrade, outside this phase.
- The former SQLite datetime-adapter warnings were eliminated by replacing datetime binds in the `0003` backfill with `CURRENT_TIMESTAMP`.

---

## 13. Remaining limitations

- No merge workflow or merge preview; duplicate handling is warning/confirmation only.
- No restore UI for soft-deleted records; database-level recovery is possible.
- Duplicate matching loads active records and compares in Python. This is acceptable for the current workspace size but should be indexed/precomputed in Phase 2F if data grows.
- No optimistic locking or conflict version field. Concurrent edits are last-write-wins; both audit events are retained.
- Activity/task editing and full opportunity lifecycle remain Phase 2D.
- The audit history is embedded in lead/company detail responses and shown in the profile; a dedicated cross-record CRM audit UI remains Phase 2F.
- Saved filter preferences and pagination remain future scale work.
- Signal records are preserved when a company is archived but are hidden from active signal lists; no signal archive/restore UI exists.
- The CSV importer reports possible duplicates as warnings but does not block them.

---

## 14. Environment steps

1. Back up the real database before upgrading.
2. Apply the migration to a verified copy first:
   ```bash
   alembic -c backend/alembic.ini upgrade head
   ```
3. Start the application against the migrated copy:
   ```bash
   .\.venv\Scripts\python.exe run.py
   ```
4. No new packages or environment variables are required for Phase 2C.
5. Do not run the development seed against production data.
6. The original `bd_copilot.db` was not migrated or modified.
