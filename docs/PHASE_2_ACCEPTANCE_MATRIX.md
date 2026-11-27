# Phase 2 — Final Acceptance Matrix

**Date:** 2026-11-27

**Status:** Phase 2B–2F implemented and verified locally. Phase 3 has not started.

**Verification:** 131 backend tests passed, 53 Playwright tests passed, all frontend JavaScript syntax checks passed, migration head is `0007`, and the original `bd_copilot.db` hash is unchanged.

**Scope reminder:** this matrix does not consider AI providers, LinkedIn API/OAuth, SMTP, Google Sheets, calendar sync, FX conversion or automated revenue recognition accepted. Those remain future work.

## 1. Phase 2 exit criteria

| Exit criterion | Status | Evidence / remaining limit |
|---|---|---|
| CRM lifecycle is reliable across leads, companies, opportunities, tasks, activities and goals | **Met** | Create/read/update/archive/restore, parent-chain checks, assignment, stage/outcome transitions, notes and activity logging are covered by backend and browser tests. |
| Visible business metrics reconcile with workspace records | **Met** | Phase 2E analytics service calculates from records and periods; Phase 2F tests assert filtered counts and pagination totals. Demo data remains visibly labelled. |
| Date filters and user timezones work | **Met** | Phase 2E period utilities and timezone-aware local-date boundaries; Phase 2F audit date filters use the same helpers. Stored values remain naive UTC by existing convention. |
| Role permissions are enforced server-side | **Met** | Existing role tests plus Phase 2F archive/audit permission checks. Viewer/Member cannot archive or read archive-only lists; workspace audit remains Owner/Admin. |
| No fabricated production metrics remain | **Met for Phase 2 scope** | Deterministic/template output and unavailable integration states are labelled honestly. No AI or LinkedIn data is presented as live. |
| Workspace isolation covers lists, details, nested routes, search, CSV, AI context and callbacks | **Met for implemented surfaces** | Existing isolation suite plus Phase 2F pagination/audit/restore isolation tests. Future integrations must add their own callback isolation tests. |
| Team model, authentication and invitations remain intact | **Met** | Phase 1 suites still pass; no auth architecture was replaced. |

## 2. Phase 2F acceptance criteria

| Criterion | Status | Evidence / remaining limit |
|---|---|---|
| Consistent server-side pagination envelope and validation | **Met** | `items`, `total`, `page`, `page_size`, `total_pages`; page ≥ 1 and page size 1–100; filter/sort before pagination; deterministic order; workspace scoping; active records only. Legacy clients keep list responses when no page parameters are sent. |
| Frontend pagination controls and result counts | **Met** | Shared component; Relationships, Accounts, Pipeline and Tasks use it. Filters persist across pages, page size can change, out-of-range pages clamp, and workspace switches reset state. |
| No stale results across workspace switches | **Met** | Existing workspace-switch test passes; page modules reset workspace-scoped state; archive loads use a load token. |
| Query performance reviewed with SQLite query plans | **Met** | Generated 2,000-lead/5,000-audit dataset measured 38–170 ms per list request on local SQLite. Lead and task count queries use the intended indexes; no temp B-tree remains for the measured descending lead page. Search remains non-indexed; documented as a limit. |
| Indexes added only when justified | **Met** | Migration `0007` adds version, archive, list/sort, lead-count, signal and audit-filter indexes. Each measured list path uses a relevant index. |
| Optimistic concurrency for six CRM entities | **Met with API compatibility caveat** | `version` and optional `expected_version` on companies, leads, opportunities, tasks, activities and goals; stale writes return structured `409`; frontend preserves input and offers reload. API clients that omit `expected_version` remain legacy-compatible but not fully pre-checked. |
| Duplicate detection is normalized and explainable | **Met** | Case/punctuation/URL/email/legal-suffix normalization, exact/possible match reasons, restore collision checks. No database unique constraint; concurrent creates remain a documented race. |
| CSV preview, limits and row-level failures | **Met** | `preview=true`, 2 MB upload, 2,000 rows, strict UTF-8, row errors/warnings, savepoints, intra-preview duplicates, sanitized DB errors and explicit `allow_duplicates`. |
| CSV export is safe and auditable | **Met with scale caveat** | Formula prefixes including leading whitespace are neutralized; exports remain workspace-scoped and audited. Exports are not streamed or paginated. |
| CRM audit history UI with filters and pagination | **Met** | Team audit filters by actor, entity, action and date; record history endpoint supports pagination and opportunity stage/outcome history. Owner/Admin keep workspace audit; record history follows `crm.read`. |
| Archived-record recovery is deliberate and authorized | **Met** | Archive-only lists and restore endpoints for all six entities plus signals; IDs/history/provenance preserved; parent-chain `409`; company leads restored individually. |
| Archive and reporting consistency | **Met** | Archived leads no longer leave active opportunities in pipeline/report queries; archived signals are excluded; signal deletion is now soft. |
| Backend tests for concurrency, pagination, isolation, archives, CSV and audit | **Met** | `tests/test_phase_2f_hardening.py` has 9 regression tests; full backend suite 131 passed. |
| Browser tests for pagination, conflicts, archives and audit | **Met** | `e2e/tests/hardening.spec.js` has 3 workflows; full browser suite 53 passed. |
| CI automation | **Met, not yet run on GitHub** | `.github/workflows/ci.yml` runs backend compile/pytest, JavaScript syntax and Playwright. Local equivalents passed. |
| No migration or modification of the original database | **Met** | Original `bd_copilot.db` SHA-256 remains `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`. |
| No user-authored planning documents modified by this phase | **Met** | Phase 2F code and docs are separate. Pre-existing workspace changes to planning files were not edited or staged by this work. |

## 3. Cross-cutting gates preserved

| Gate | Status | Notes |
|---|---|---|
| Workspace isolation | **Met** | Every new query filters by the authenticated workspace; foreign IDs return 404. |
| Server-side authorization | **Met** | Archive lists/restores require `crm.delete`; workspace audit requires `audit.read`; record history requires `crm.read` plus record visibility. UI hiding is not the enforcement point. |
| CSRF and session security | **Met** | Existing double-submit CSRF and HttpOnly session behavior unchanged; Phase 2F mutations use the existing client. |
| No secrets or provider keys | **Met** | No new integration credentials were introduced. |
| Untrusted text is escaped in the UI | **Met** | New archive/audit/CSV UI uses `escapeHtml`/text nodes; existing XSS browser tests still pass. |
| Truthful empty/error/loading states | **Met** | Pagination, archive, audit and import flows have explicit loading, empty, error and success states. |
| No fake success for stubbed actions | **Met** | LinkedIn, Nova provider, Google Sheets and calendar remain labelled unavailable/stubbed. |
| UTC storage and timezone display | **Met for existing convention** | New audit date filters convert through the shared timezone helper. Naive-UTC storage is retained for compatibility. |

## 4. Known partials and deferred work

These are not accepted as complete and should be scheduled deliberately.

| Item | Status | Why / next step |
|---|---|---|
| Database-enforced normalized uniqueness | **Deferred** | Legacy duplicates and explicit overrides prevent a safe immediate unique index. Requires data cleanup, a normalized-key column/table, a reviewed migration and a restore/import race test. |
| Streaming or background CSV export | **Deferred** | Current exports are workspace-wide and bounded only by memory. Add filters, streaming/background jobs and checksums for large workspaces. |
| Full-text/trigram search | **Deferred** | `%term%` search cannot use B-tree indexes. Evaluate SQLite FTS5 or trigram indexing with workspace scoping. |
| Pagination for nested detail tabs | **Deferred** | Lead/company/opportunity detail child lists remain unbounded. Add capped/paginated child endpoints. |
| Signal optimistic concurrency | **Deferred** | Signals are soft-deletable and audited but have no `version` column. |
| UI restore duplicate override | **Deferred** | The API accepts `allow_duplicate=true`; the UI currently asks the user to review/rename instead of exposing an override button. |
| Archived-record full detail page | **Deferred** | Archived records are restorable and their audit history is readable by `crm.delete`; the archive drawer does not open a full detail view. |
| AI provider integration | **Out of scope** | Phase 3. No provider is connected; Nova remains deterministic template output. |
| LinkedIn OAuth/API capabilities | **Out of scope** | Requires approved developer access and scopes. No scraping, extension extraction or unauthorized automation exists. |
| SMTP, Google Sheets, calendar, FX, automated revenue recognition | **Out of scope** | Explicitly excluded from Phase 2F. |

## 5. Verification record

| Check | Result |
|---|---|
| Backend pytest | **131 passed**, 1 known Starlette/httpx `TestClient` deprecation warning |
| Phase 2F backend regressions | **9 passed** |
| Migration tests | **5 passed**; head `0007` |
| Playwright browser regression | **53 passed** across 12 specs |
| Phase 2F browser regressions | **3 passed** |
| Frontend `node --check` | Passed for all page/component/API/state files |
| Python `compileall` | Passed |
| Generated-scale measurement | 300 companies, 2,000 leads, 1,000 tasks, 1,000 activities, 300 opportunities, 300 signals, 5,000 audit events; measured requests 38–170 ms locally |
| Original database hash | `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C` (unchanged) |

## 6. Approval gate

Phase 2 is complete for the accepted scope with the partials listed above. Phase 3 must not begin until the owner explicitly approves it and confirms the provider/LinkedIn credential strategy.
