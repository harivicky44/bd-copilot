# Phase 2E — Goals, Reports, Analytics and Evidence-Based Intelligence

**Status:** implemented and verified; awaiting owner review before Phase 2F.

**Implementation commit:** `3e023f9` (`feat: complete phase 2e goals reports and analytics`).

**Follow-up UI commit:** `dd9f48b` (`fix: add custom date range to mission control`).

**Primary references:** `docs/PHASE_2_CRM_AUDIT.md`, `docs/PHASE_2E_METRIC_MATRIX.md`, `docs/PHASE_2B_IMPLEMENTATION.md`, `docs/PHASE_2C_IMPLEMENTATION.md`, `docs/PHASE_2D_IMPLEMENTATION.md`.

## 1. What changed

### 1.1 One shared analytics service

`backend/app/services/analytics_service.py` now owns the Phase 2E metric calculations. Dashboard, Reports, Goals and Intelligence all consume this service instead of maintaining separate formulas.

It provides:

- IANA-timezone period resolution into inclusive local dates and exclusive naive-UTC query bounds.
- Preset periods: Today, This Week, This Month, Last Month, This Quarter, This Year; plus validated custom ranges.
- Metric calculations defined in `docs/PHASE_2E_METRIC_MATRIX.md`, including new leads, qualified/contacted leads, outreach, replies, meetings, proposals, pilot/test entries, won/lost outcomes, first-Won new clients, follow-up completion, conversion ratios, overdue/upcoming/inactive opportunities and average time to close.
- Currency-separated `won_value`, `pipeline_value` and `weighted_pipeline`. Values are never summed across currencies. Won value is labelled as won opportunity value, not recognized revenue.
- Opportunity-history quality reporting: `history_incomplete`, legacy snapshot counts, opportunities without history, and real transition counts. No transitions are invented.
- Average time in stage from consecutive non-legacy history events; legacy snapshots are excluded.
- Goal evaluation over each goal's own period, with a cache per period/owner combination so the code does not calculate per goal row.

### 1.2 Goals

- `Goal` now supports `description`, custom `start_date`/`end_date`, optional `owner_user_id`, `archived_at` and `archived_by_user_id`.
- Workspace goals (`owner_user_id IS NULL`) and individual goals are both supported.
- Uniqueness is now enforced separately: one shared goal per workspace + metric, and one individual goal per workspace + metric + owner. The old workspace-only constraint is replaced by partial unique indexes in migration `0006`.
- `Goal.current_value` is preserved as legacy/manual context only. It is returned with `current_value_note` and `current_value_source` but is never used for `actual_value`, `progress_percentage` or completion.
- Legacy goal keys are accepted through aliases (`weekly_intro_calls`, `monthly_revenue`, `monthly_test_projects`, `monthly_new_clients`, `reply_rate`, `outreach_target`, and similar). New goals must map to a documented metric.
- Goal create/update validate metric/unit compatibility, positive targets, custom-period dates and role permissions. Duplicate shared/individual goals return `409`.
- Goal detail returns audit events; list/detail return `actual_value`, `actual_source`, `actual_available`, `actual_note`, `progress_percentage`, `calculation_period`, owner, status and legacy provenance.
- Goals can be archived (soft lifecycle) and reactivated. Archiving preserves targets and legacy values.

### 1.3 Mission Control

- Added period selection (Today through custom ranges) with the selected period shown in the header.
- Replaced stored goal progress with calculated actuals and added explicit source/period labels.
- Added a calculated KPI strip for new leads, qualified leads, intro meetings, won and lost opportunities.
- Added a currency-separated pipeline/won-value summary.
- Added an evidence-backed priorities panel using deterministic intelligence signals.
- Action items now use real counts and working routes (`#tasks?due=overdue`, `#tasks?due=due_today`, opportunity/account routes). The duplicate Prospects card was removed.
- Pipeline snapshot is labeled as a current snapshot.
- Sample/demo workspaces show a page-level banner.

### 1.4 Reports

- Reports accept `period`, `start_date` and `end_date` and show the resolved period and timezone-aware label.
- KPI cards now use shared calculated metrics. Goal targets are only shown when the goal period matches the selected report period; a weekly target is never compared with a monthly actual.
- Won value is shown by currency with explicit notes; mixed currencies are not summed.
- Revenue, intro calls, pilot projects, new clients and reply-rate cards show source text or "No matching goal"/"No data" rather than fabricated progress.
- BD health is explicitly **Not calculated**. Stored account health scores are no longer averaged into a business metric.
- Added a measurable-goals table with actual/target/progress/status/owner/source and create/edit/archive controls for `goals.manage` roles.
- Added custom range selection, archived-goal visibility, currency-separated value cards and empty states.
- Six-month trend is calculated with local month boundaries and never sums mixed currencies.
- Report analysis remains deterministic template text from CRM evidence; it is not an LLM provider.

### 1.5 Intelligence and search

`backend/app/services/intelligence_service.py` replaces the old hardcoded radar/search branches.

Signals are generated only from current workspace evidence:

- overdue/due-today tasks
- overdue lead follow-ups
- relationships without an open opportunity
- overdue/upcoming opportunity close dates
- inactive opportunities (30+ days without activity or no activity)
- missing commercial data
- recent stage/outcome transitions
- recent recorded engagement
- resolved follow-up tasks

Every signal has `signal_type`, severity, entity/relations, title, reason, evidence, timestamp, suggested action, route and stable `dedupe_key`. Deduplication is applied per evaluation. Conditions resolve when the underlying record changes; no signal is persisted as a fake event.

Opportunity radar is evidence-ranked from current accounts/opportunities/activities. `score` is always `null`; no hardcoded fit score or company-name branch exists. Search is a deterministic field/filter search, scoped to the active workspace, with filters for hiring, inactive/uncontacted, overdue and closing-soon records.

The Intelligence page now shows:

- active rule signals and recently resolved signals
- rule-based market statistics
- evidence-ranked opportunity radar
- stored hiring signals with explicit "stored relevance" labels
- deterministic search results for accounts, contacts, opportunities and signals
- page-level statements that no AI provider or LinkedIn scraping is used

### 1.6 Demo/sample data and exports

- Mission Control and Reports show a page-level banner when the workspace is marked `is_demo`.
- Report CSV exports include a `Data classification` row stating `Sample/demonstration data` or `Live workspace data`.
- Report exports support the same period/custom range and use the user's timezone.
- The original development database was not migrated or modified.

### 1.7 Small regression fix

`frontend/js/pages/opportunities.js` now avoids replacing an already-open edit/outcome modal with a late duplicate detail render. This fixed a browser-suite race exposed by the full regression run; it does not change opportunity behavior.

## 2. Schema and migration

Migration: `backend/alembic/versions/0006_measurable_goals.py`.

Upgrade adds:

- `goals.description`
- `goals.start_date`, `goals.end_date`
- `goals.owner_user_id` with FK to `users` (`SET NULL`)
- `goals.archived_at`, `goals.archived_by_user_id` with FK to `users` (`SET NULL`)
- indexes `ix_goals_workspace_owner`, `ix_goals_workspace_active`
- partial unique indexes:
  - `uq_goals_workspace_goal_key_shared` on `(workspace_id, goal_key)` where `owner_user_id IS NULL`
  - `uq_goals_workspace_goal_key_owner` on `(workspace_id, goal_key, owner_user_id)` where `owner_user_id IS NOT NULL`
- drops the previous `uq_goals_workspace_goal_key` constraint

No actual progress is backfilled. Legacy targets, periods, units and `current_value` values are preserved.

Downgrade removes the new fields/indexes, restores `uq_goals_workspace_goal_key`, and fails closed with a clear error if multiple individual/shared goals share a workspace key and must be cleaned up first.

## 3. Tests and verification

Run from the project root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
$env:BD_E2E_PYTHON=(Resolve-Path .\.venv\Scripts\python.exe).Path
& $node e2e\node_modules\playwright\cli.js test --config e2e\playwright.config.js
```

Observed results:

- **Backend: 122 passed**, one known upstream Starlette/httpx `TestClient` deprecation warning.
- **Browser: 50 passed** across 11 specs, including 5 new Phase 2E workflows.
- Migration tests: **5 passed** (fresh install, upgrade from `0005`, downgrade, re-upgrade, workspace/goal constraints).
- Frontend page/API JavaScript syntax: passed with `node --check`.
- Original `bd_copilot.db` SHA-256: `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C` (unchanged).

New Phase 2E test files:

- `tests/test_phase_2e_analytics.py` — period boundaries, calculated goals, legacy value exclusion, currency separation, first-Won new clients, incomplete history, dashboard filtering, goal CRUD/permissions/archive, intelligence dedupe/resolution, deterministic search isolation and demo export labels.
- `e2e/tests/analytics-goals.spec.js` — period/custom report filters, Mission Control period switching, goal create/edit/archive, workspace goal isolation and deterministic intelligence/search.

## 4. Limitations and follow-ups

- No AI provider is connected. Report analysis and intelligence remain deterministic rule/template output, as required for this phase.
- No FX conversion or automated revenue recognition is implemented. Won value is not recognized revenue.
- Email open rate remains `N/A` because opens are not tracked.
- BD health is intentionally not calculated; a future phase needs a documented health formula if the owner wants one.
- Goal progress history/snapshots are not persisted. Progress is recalculated on request from current records.
- Per-user performance reporting is limited to individual goals and owner-filtered analytics, not a full individual scorecard.
- Incomplete legacy opportunity history is reported honestly; it is not backfilled with assumptions.
- Demo data is visibly labelled in the UI and CSV export, but the seeder remains development-only and must never run against production data.
- LinkedIn API, OAuth, AI provider adapters, SMTP, Google Sheets and calendar sync remain out of scope for Phase 2E.

## 5. Migration/environment steps

For a local/development database that should receive Phase 2E:

1. Back up the database file first.
2. Run `alembic upgrade head` from the repository root (or the project's normal migration entry point) with the intended `DATABASE_URL`.
3. Verify `alembic_version` is `0006`.
4. Do not run the development seeder against an existing user database.
5. For the untouched original `bd_copilot.db`, no migration was applied during verification; the hash above proves it is unchanged.

If downgrading from `0006` to `0005`, remove/merge duplicate individual goals that share a workspace metric first; the downgrade deliberately fails closed rather than dropping uniqueness data silently.
