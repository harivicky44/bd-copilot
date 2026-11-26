# Phase 2D — Opportunity, Task and Activity Workflow Completion

**Status:** implemented and verified.

**Implementation commit:** `PENDING_COMMIT`

**Scope:** Phase 2D only. Full report calculation replacement, forecasting analytics, goal automation, external intelligence, Nova providers, LinkedIn APIs, SMTP, Google Sheets and calendar sync were not implemented.

---

## 1. Changed files

### Backend and database

- `backend/alembic/versions/0005_workflow_completion.py` (new)
- `backend/app/models/models.py`
- `backend/app/models/__init__.py`
- `backend/app/crm_constants.py`
- `backend/app/schemas/schemas.py`
- `backend/app/time_utils.py`
- `backend/app/services/opportunity_workflow.py` (new)
- `backend/app/services/workspace_scope.py`
- `backend/app/services/lifecycle_service.py`
- `backend/app/services/company_assessment.py`
- `backend/app/services/report_calculator.py`
- `backend/app/routes/opportunities.py`
- `backend/app/routes/tasks.py`
- `backend/app/routes/activities.py`
- `backend/app/routes/dashboard.py`
- `backend/app/routes/search.py`

### Frontend

- `frontend/js/pages/opportunities.js` (new Pipeline page)
- `frontend/js/pages/tasks.js` (new Tasks page)
- `frontend/js/pages/relationships.js`
- `frontend/js/pages/accounts.js`
- `frontend/js/pages/reports.js`
- `frontend/js/api.js`
- `frontend/js/state.js`
- `frontend/js/app.js`
- `frontend/index.html`

### Tests

- `tests/test_phase_2d_workflow.py` (new)
- `tests/test_migrations.py`
- `tests/test_phase_2b_truthful_data.py`
- `e2e/tests/pipeline-tasks.spec.js` (new)
- `e2e/tests/api-contract.spec.js`

---

## 2. Opportunity lifecycle

Implemented:

- create, read, update and soft-archive
- detail endpoint with stage/outcome history, activities, linked tasks and audit events
- owner assignment/reassignment
- company and lead associations with active-workspace validation
- search by title, type, subtype, company and contact
- filters for company, lead, owner, stage, status and currency
- sorting by `updated_at`, `created_at`, `title`, `estimated_value`, `expected_close_date`, `probability`, `stage`, `status` and `owner_id`
- expected close date input with UTC storage and explicit serialization
- optional probability with 0–100 validation
- explicit provenance for commercial amounts/currency
- soft archive with audit and retained history

### Stage transition model

The existing product vocabulary is preserved:

`Qualification → Discovery → In Discussion → Proposal Sent → Pilot/Test → Won/Lost`

`In Discussion` represents the negotiation stage and `Proposal Sent` represents the proposal stage. No duplicate `Negotiation`/`Proposal` values were introduced.

Rules:

- Forward moves are allowed, including skipping intermediate stages.
- A one-stage backward correction is allowed for data correction.
- Won/Lost are terminal and are only produced by the outcome endpoint (the compatibility `PUT` path also requires a reason).
- Stage changes from a closed opportunity are rejected.
- Same-stage resubmission is idempotent and does not create duplicate history.
- Every non-idempotent transition writes immutable `opportunity_history` with previous/new stage, previous/new status, actor and timestamp.

### Outcome tracking

`POST /opportunities/{id}/outcome` requires:

- `status`: `Won` or `Lost`
- `outcome_reason`
- `outcome_at` (not in the future)

It records:

- final stage/status
- outcome date and reason
- responsible user
- immutable outcome history
- audit action `opportunity.won` or `opportunity.lost`
- preserved recorded value/currency unless an explicit final pair is supplied

A won opportunity is not treated as recognized revenue. The API and UI label the value as an opportunity value, and mixed currencies are never combined into one monetary total.

### Deal value and currency

Supported codes: `USD`, `GBP`, `EUR`, `CAD`, `AUD`, `AED`, `INR`, `JPY`, `NZD`, `SGD`.

- Value is optional.
- Zero is preserved as zero and is distinct from missing.
- Value without currency returns `422`.
- Currency without value returns `422`.
- Negative value and unsupported currency return `422`.
- Legacy values without currency are preserved exactly and displayed as “currency not recorded”.
- Final value/currency cannot be changed after a Won/Lost outcome.
- No default currency or amount is fabricated.

---

## 3. Task lifecycle

Implemented:

- create/read/update and soft-delete
- detail endpoint with audit history
- owner assignment/reassignment
- due date/time with timezone-aware input and UTC storage
- priority, type and status validation
- status transitions:
  - Pending → In Progress, Completed, Cancelled
  - In Progress → Pending, Completed, Cancelled
  - Completed → Pending, In Progress
  - Cancelled → Pending, In Progress
- completion timestamp set on completion and cleared on reopen
- company, lead and opportunity associations validated against the active workspace
- search across task title, notes, type, company, contact and opportunity
- filters for status, priority, owner, company, lead, opportunity and due state
- sort fields `due_date`, `created_at`, `title`, `priority`, `status`, `completed_at`
- computed `due_state` and `is_overdue` using the authenticated user’s IANA timezone
- due-today and overdue filters using local-day UTC boundaries
- frontend Tasks page with create/edit, completion, reopen, cancel, owner selector, filters, details and audit history

### Reminder honesty

There is no SMTP, calendar or background notification service. The app provides honest in-app due states:

- `overdue`
- `due_today`
- `upcoming`
- `no_due_date`
- `completed`
- `cancelled`

No email or calendar reminder is claimed to have been sent. Actual scheduled delivery remains dependent on a future notification service.

### Timezone behavior

- Incoming aware datetimes are normalized to naive UTC for SQLite storage.
- API responses use UTC `Z` serialization.
- User-facing date/time formatting and input conversion use the profile IANA timezone.
- Local-day ranges are inclusive at the local date and exclusive at the next local day.
- DST transitions are handled by `zoneinfo`; a 23-hour local day is tested.

---

## 4. Activity lifecycle

Implemented:

- create/read/update/soft-delete
- detail endpoint with audit history
- associations with company, lead and opportunity, all workspace-validated
- parent/child checks against archived companies, leads and opportunities
- search by subject, description, type or lead name
- filters for company, lead, opportunity, type and channel with supported sorting
- author and timestamp display
- activity-type support including Call, Meeting, Email, Note, Follow-up, Proposal, Other
- persistent note compatibility via existing `Activity` records
- edit/delete controls in Relationships and Accounts timelines
- add-activity controls in opportunity detail

New activities cannot be created against archived parents. Historical rows are retained; soft-deleted activities are excluded from active timelines while audit records remain.

---

## 5. Cross-module workflow

The UI and API support the sequence:

`Lead → Company → Opportunity → Proposal Activity → Follow-up Task → Stage transition → Won/Lost outcome`

- Opportunity detail links to company, contact, activities and tasks.
- Task detail links to company, contact and opportunity.
- Account/relationship opportunity lists navigate to the Pipeline page.
- A Pipeline detail exposes linked tasks through `#tasks?opportunity_id=...`.
- Stage and outcome changes are persisted before success toasts are shown.

---

## 6. Audit and history

New audit actions include:

- `opportunity.created`, `opportunity.updated`, `opportunity.reassigned`
- `opportunity.stage_changed`, `opportunity.status_changed`
- `opportunity.won`, `opportunity.lost`, `opportunity.deleted`
- `task.created`, `task.updated`, `task.status_changed`, `task.reassigned`, `task.deleted`
- `activity.created`, `activity.updated`, `activity.deleted`

`opportunity_history` is the dedicated immutable stage/outcome ledger. Audit metadata contains stage/status/date transitions and assignment references, not full records, credentials, tokens or unnecessary personal information.

Notes and activity descriptions are not copied into audit metadata or stage history. Provenance remains field-level through `DataProvenance`.

---

## 7. Schema and migration

Revision `0005` (“opportunity, task and activity workflow completion”) adds:

### Opportunities

- `currency`
- `outcome_at`
- `outcome_reason`
- `outcome_by_user_id`
- `deleted_at`
- `deleted_by_user_id`
- owner/currency/deleted indexes

### Opportunity history

- `opportunity_history` table with workspace, opportunity, event type, from/to stage, from/to status, outcome reason, note, occurrence date, actor and created date
- indexes for workspace/opportunity/occurred date and workspace/event type

### Tasks and activities

- `opportunity_id` FK on tasks and activities
- `deleted_at` and `deleted_by_user_id` on tasks and activities
- relevant workspace/relationship/deletion indexes

Backfill:

- Existing opportunities receive an honest `legacy_snapshot` history row containing only the observed current stage/status with note: “State observed at Phase 2D migration; prior transitions are unknown.”
- No previous stage, currency or outcome is fabricated.
- Existing rows are preserved.

Verified:

- fresh install reaches `0005`
- upgrade from accepted `0004` preserves IDs, values, relationships and provenance
- legacy snapshot is created correctly
- downgrade removes Phase 2D fields/table while preserving CRM rows
- foreign-key checks pass
- original `bd_copilot.db` was not migrated or modified
- original SHA-256 remains `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`

---

## 8. Permissions and workspace isolation

- Every opportunity/task/activity list, detail, update, delete and transition is workspace-scoped.
- Company/lead/opportunity associations are validated independently against the active workspace.
- Assignees must be active workspace members.
- Owner/Admin/Manager retain full CRM management permissions.
- Members can update records they created or are assigned to; they cannot reassign work to other users.
- Viewers remain read-only and cannot create, edit, transition or archive.
- Cross-workspace relationship IDs return `404` or `422` as appropriate.
- Stage/outcome history is workspace-scoped.
- Browser-supplied workspace IDs are never used as authorization proof.

---

## 9. Mixed-currency reporting behavior

Opportunity values are never aggregated across currencies.

- Monthly trend and regional won-value totals are returned only when all included values share one known currency.
- Mixed or unrecorded currencies produce `mixed_currency: true` and no single monetary total.
- Company assessment returns `pipeline_by_currency` and a single `pipeline_value` only when safe.
- Individual opportunity cards always show their own currency or “currency not recorded”.
- Full report replacement remains Phase 2E.

---

## 10. Tests

### Backend

```text
pytest -q
113 passed, 1 warning
```

Phase 2D test coverage includes:

- opportunity CRUD, filters, search, sorting, assignment and soft archive
- currency/value validation including zero and missing values
- stage transitions, invalid transitions and idempotent duplicate submissions
- stage history actor/from/to data
- Won/Lost outcome reasons, dates, actors, preserved value/currency and closed-stage rules
- task CRUD, completion/reopen/cancel, assignment, due states, overdue and due-today logic
- timezone/DST helper behavior
- task/opportunity association validation and cross-workspace rejection
- viewer/member/manager role restrictions
- activity CRUD, multiple parent relationships, valid types, archive behavior and note compatibility
- complete lead-to-opportunity-activity-task-stage-outcome workflow
- mixed-currency report/assessment behavior
- migration fresh install, legacy snapshot backfill, upgrade, downgrade and foreign keys

### Browser

```text
npm test (e2e)
45 passed
```

New Playwright coverage:

- pipeline opportunity creation, stage transition, Won outcome and archive
- task creation with company/contact/opportunity links, completion, due filter and detail
- activity edit and archive from a relationship timeline

The prior auth, invitation, tenancy, CRM, Nova, roles, security and API-contract suites remain green.

### Other checks

- Python `compileall`: passed.
- Frontend JavaScript syntax checks: passed for all `frontend/js/**/*.js` and new specs.
- `git diff --check`: passed.
- Original database hash unchanged.

---

## 11. Outstanding warnings

Only the upstream dependency warning remains:

`StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.`

It originates in the installed FastAPI/Starlette test client stack and is not introduced by Phase 2D. The Phase 2B SQLite datetime-adapter warnings remain eliminated.

---

## 12. Remaining limitations

- No drag-and-drop pipeline interaction was added. Stage controls call the validated API and refresh from backend state.
- No email, calendar or background reminder delivery exists. Due states are honest in-app indicators only.
- No standalone activity page; activity history is shown on relationship, account and opportunity detail views with edit/archive controls.
- Archived-record restore/history UI is still absent; data and audit history are retained server-side.
- Opportunity stage history is immutable, but there is no merge/reopen workflow for closed outcomes.
- Mixed-currency reporting is intentionally conservative; full per-currency reporting and FX methodology remain Phase 2E.
- No optimistic concurrency/version field. Concurrent edits are last-write-wins; stage resubmission is idempotent.
- Full report/forecast replacement, goal automation, external integrations and Nova providers remain later phases.

---

## 13. Environment steps

1. Back up the real database before upgrading.
2. Apply the migration to a verified copy first:
   ```bash
   alembic -c backend/alembic.ini upgrade head
   ```
3. Start the application against the migrated copy:
   ```bash
   .\.venv\Scripts\python.exe run.py
   ```
4. No new packages or environment variables are required for Phase 2D.
5. Do not run the development seed against production data.
6. The original `bd_copilot.db` was not migrated or modified.
