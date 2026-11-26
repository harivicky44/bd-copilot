# Phase 2A — CRM Product and Workflow Audit

**Date:** 2026-11-26

**Baseline commit:** `db7f3aa` (Phase 1 accepted)
**Scope:** audit and planning only. No application code, database schema, migration or original database changes were made during this audit.

## Executive summary

The accepted foundation is strong: authentication, Argon2id passwords, CSRF, session lifecycle, workspace isolation, invitations, role permissions, audit events for team actions and CSV formula protection all passed their regression checks.

The CRM is functional but not yet trustworthy as a complete business-development system. The largest problems are:

1. Several high-visibility metrics are not calculated from CRM records. Goals are mostly static, and reports/dashboard values depend on stored goal `current_value` fields rather than derived activity/opportunity data.
2. Company fit matrices and top opportunity areas are hardcoded for every company, including a hardcoded “Demo Studio” pitch, and are presented as account intelligence.
3. New companies, opportunities and leads receive fabricated-looking defaults (health 85, $10M–$50M revenue, founded 2006, fit score 85, probability 50, confidence High).
4. CRM record changes are not audited and there is no stage/change history for leads or opportunities.
5. Record assignment is not usable across the CRM. Lead assignment exists only at creation through the API; there is no UI for assignment and no assignment surface for companies, opportunities or tasks.
6. There is no duplicate detection for manually created contacts/companies and no uniqueness protection for key CRM fields.
7. CRUD coverage is uneven: backend delete/update APIs exist for several records with no UI, while activities and signals have no update/delete/management APIs.

Baseline verification:

- Backend: **70 passed**, 0 failed, 1 existing Starlette TestClient deprecation warning.
- Browser: **39 passed**, 0 failed (2.3 minutes).
- Original database hash unchanged: `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`.

The original database was not opened or migrated by this audit.

---

## 1. Existing architecture overview

### 1.1 Runtime structure

| Layer | Implementation |
|---|---|
| Frontend | Static HTML/CSS/vanilla JS served from `frontend/`; hash-based router in `frontend/js/app.js`; page modules under `frontend/js/pages/` |
| API client | `frontend/js/api.js`; same-origin `fetch`, `credentials: include`, CSRF header from `bd_csrf` |
| Backend | FastAPI under `/api`; routers in `backend/app/routes/`; services in `backend/app/services/` |
| ORM | SQLAlchemy 2.x models in `backend/app/models/models.py` |
| Validation | Pydantic v2 schemas in `backend/app/schemas/` |
| Database | SQLite locally; `DATABASE_URL` configurable; Alembic migrations in `backend/alembic/versions/` |
| Auth | HttpOnly opaque session cookie, readable CSRF cookie, Argon2id password hashes |
| Tenancy | Every CRM entity has `workspace_id`; routes use `get_current_workspace` and scoped helpers |
| Roles | Owner, Admin, Manager, Member, Viewer; server-side permission checks |
| Tests | 70 pytest tests; 39 Playwright tests in `e2e/` |

### 1.2 Request and authorization flow

1. Frontend bootstraps `GET /api/auth/me`, then `GET /api/workspaces` and `GET /api/workspaces/current`.
2. A missing session returns `401`; a multi-membership session without a selected workspace receives `409` and the workspace chooser.
3. All CRM routers receive `Depends(get_current_workspace)` or a permission-specific dependency.
4. Record IDs are never used as authorization proof: scoped helpers return `404` for missing or foreign records.
5. Unsafe requests require a matching `X-CSRF-Token`; role and record ownership rules are enforced server-side.
6. The frontend hides unsupported actions, but backend checks remain authoritative.

### 1.3 Existing data model

Core entities: `User`, `Workspace`, `WorkspaceMembership`, `WorkspaceInvitation`, `UserSession`, `AuditEvent`, `Company`, `Lead`, `Activity`, `Opportunity`, `Task`, `Goal`, `Signal`, `Setting`.

Notable existing fields:

- `Company`: owner, created by, health score, priority, relationship status, description, AI summary.
- `Lead`: company, owner, creator, stage, priority, notes, next follow-up, last activity, AI relationship summary.
- `Activity`: company, optional lead, type, channel, subject, description, date, creator.
- `Opportunity`: company, optional lead, type/subtype, value, probability, stage, status, fit score, confidence, next action, expected close date.
- `Task`: optional lead/company, type, due date, priority, status, owner/creator, completed timestamp.
- `Goal`: workspace title/key, target/current value, period, unit.
- `Signal`: company, type, title, description, source URL, role, openings, relevance, date.
- `Setting`: workspace key/value JSON.

There is no CRM stage-history table, assignment-history table, opportunity-activity/task association, goal progress history, or generic activity log for CRM record changes.

---

## 2. Module-by-module completion matrix

Status definitions:

- **Complete** — implemented end to end for the accepted scope.
- **Partially implemented** — real backend/UI behavior exists, but a material workflow or validation is missing.
- **UI-only** — display or interaction without a complete persisted workflow.
- **Backend-only** — API exists but no usable UI workflow.
- **Hardcoded/static** — presented as business data but not derived from the database or a real integration.
- **Missing** — no implementation.
- **Broken** — a visible action or link does not produce the promised result.
- **Needs improvement** — works but is incomplete, unsafe or misleading rather than absent.

| Module | Overall status | Backend | Frontend | Main gaps |
|---|---|---|---|---|
| Mission Control | **Needs improvement** | Real workspace queries, task completion/create, dashboard metrics | Real dashboard, task creation and completion, empty states | KPI semantics, period filter, action links, hardcoded focus time, duplicate pipeline card |
| Relationships / Leads | **Partially implemented** | List/detail/create/update/delete, filters, owner at create, activity/task/opportunity children | List, client filters, create, stage update, notes, activity/task/opportunity creation | Assignment UI/reassignment, duplicate detection, delete UI, stage history, pagination, contact method validation |
| Accounts | **Partially implemented** | List/detail/create/update/delete, company activity/decision makers/opportunities | List/search, create, code edit, tabs, opportunity creation | Owner/assignment, edit/delete UI, real health, hardcoded fit matrix, notes model, account activity creation |
| Activities | **Partially implemented** | List and create; validates company/lead relationship | Embedded timeline and log-activity form | No update/delete, no standalone page, no opportunity link, fixed 50-row cap |
| Tasks | **Partially implemented** | List/create/update/delete, optional relations, completion timestamp | Mission Control create/complete; lead task create | No due-date UI, assignee, reminder, filter/sort, delete UI, opportunity link |
| Opportunities | **Partially implemented** | List/create/update/delete, filters | Embedded lists and create | No edit/progression UI, no stage history, no won/lost reason, no currency, no close-date UI, no owner assignment |
| Goals | **Needs improvement** | List/update | Settings target editing, dashboard/report display | Current progress is not derived, no individual goals, no history, no date ranges, no create/delete |
| Signals | **Backend-only / read-only** | List and intelligence aggregation; no create/update/delete route | Intelligence display only | No ingestion, review/dismiss, source validation, duplicate prevention, filters/pagination |
| Intelligence | **Partially implemented / hardcoded logic** | Aggregation over companies/signals/opportunities; rule-based search | Radar, signals, recommendations, search, empty states | Ranking formula, hardcoded search branches/brand names, “AI” labels over rule-based logic |
| Reports | **Partially implemented / hardcoded KPI logic** | Overview, funnel, engagement, regions, services, trend, recommendations | Real report page and drilldown | Period ignored, goal current values static, health average, inconsistent revenue/status semantics |
| Settings | **Partially implemented** | Profile/settings/goals APIs; role checks | Profile, goals, markets, import/export; read-only services/stages/Nova/integrations | Service/pipeline/Nova backend edits not exposed; integration status static; email change lacks verification |
| Nova | **Hardcoded/static (accepted for now)** | Deterministic template service, workspace-scoped context | Honest “draft only” panel, Viewer gating, HTML escaping | No provider; hardcoded sender/studio identity and external-action wording |
| Auth / Team / Workspaces | **Complete for accepted foundation** | Sessions, CSRF, roles, membership, invitations, audit | Login, chooser, switcher, team, invitations, audit, archive | Keep unchanged; no Phase 2 CRM regressions |

### 2.1 Function-level classification

| Module | Function | Classification |
|---|---|---|
| Mission Control | Workspace counts, goals, tasks, action-item data | Partially implemented; several KPI meanings and period behavior need correction |
| Mission Control | Pipeline cards / action-item links | Broken for `total_leads`, `prospects_pool` and Accounts filters |
| Mission Control | Focus-time estimate and duplicate Prospects card | Hardcoded/static |
| Relationships | Lead list, detail, create, update, stage change | Complete for the current basic schema |
| Relationships | Lead assignment/reassignment UI | Backend-only at creation; missing reassignment/UI |
| Relationships | Lead delete UI | Missing (delete API exists) |
| Relationships | Duplicate contact detection | Missing |
| Relationships | Activity/task/opportunity child creation | Complete for basic create/list |
| Relationships | Files tab | UI-only unavailable placeholder |
| Accounts | Company list/detail/create/edit code/opportunity create | Complete for the current basic schema |
| Accounts | Company edit/delete UI | Missing (backend APIs exist) |
| Accounts | Fit matrix/top opportunity areas | Hardcoded/static for every company |
| Accounts | Account health | Hardcoded/defaulted; not calculated |
| Accounts | Account ownership/assignment | Missing |
| Activities | Create/list, lead last-activity update | Complete for basic workflow |
| Activities | Update/delete, opportunity association | Missing |
| Tasks | Backend CRUD and completion timestamp | Complete |
| Tasks | Assignment, due-date UI, reminders, overflow paging | Missing/partial |
| Opportunities | Backend CRUD and relation validation | Complete |
| Opportunities | Stage progression/edit UI, history, forecast and won/lost outcomes | Missing/partial |
| Goals | List, target update, role enforcement | Complete for target editing |
| Goals | Current progress, individual goals, history, date ranges | Hardcoded/static or missing |
| Signals | Read/aggregate/display | Backend-only reads; no management workflow |
| Intelligence | Workspace signal/company/opportunity overview | Partially implemented |
| Intelligence | Ranking and natural-language search | Hardcoded/static rule logic |
| Reports | Overview/funnel/engagement/regions/services/trend | Partially implemented |
| Reports | Period filtering, revenue/KPI reconciliation, forecast | Broken/partial/static |
| Settings | Profile, target markets, goal targets, import/export | Complete for current UI |
| Settings | Service portfolio, pipeline stages, Nova preferences | Backend storage exists; UI read-only |
| Settings | Integration status | UI static; no live connection test |
| Nova | Workspace-scoped draft templates | Complete for deterministic-template scope |
| Nova | Real provider/fallback | Missing; explicitly Phase 3 |
| Auth / team / workspaces | Login, sessions, CSRF, roles, invitations, audit, switching | Complete for accepted foundation |

---

## 3. Hardcoded data inventory

Recommendation categories:

1. Database-derived
2. Configurable business rule
3. User-defined value
4. Genuine integration result
5. Clearly identified demonstration data

| ID | Item and current source | Current behavior | Recommendation | Severity |
|---|---|---|---|---|
| H-01 | Company fit matrix and top opportunity areas — `backend/app/routes/companies.py:158-170` | Every company receives the same five services, scores, reasons, ranks and “Position Demo Studio…” approach | 1/2; if not yet derived, remove or mark as demo. Never present as company-specific intelligence | **Critical** |
| H-02 | New-company defaults — `backend/app/schemas/schemas.py:184-204`; `frontend/js/pages/accounts.js:650-670` | A new company gets health 85, founded 2006, 51–200 size, $10M–$50M revenue, Tier 1, Active, preferred regions and the UI explicitly sends health 85 | 3 plus explicit unknown; derive health only when a defined formula exists | **Critical** |
| H-03 | Opportunity defaults — `backend/app/schemas/schemas.py:47-61` | Missing values become probability 50, fit score 85, confidence “High”, stage Qualification, status Active | 3/1; make unverified values null/unknown; do not assign confidence automatically | **High** |
| H-04 | Lead defaults — `backend/app/schemas/schemas.py:123-139` | Missing location becomes “London, UK”, priority High, stage In Conversation | 3/1; require or mark unknown; use configurable defaults | **High** |
| H-05 | Goal progress — `backend/app/services/report_calculator.py:66-74`; `backend/app/routes/goals.py:17-44`; `frontend/js/pages/settings.js:211-265` | Dashboard/reports read `Goal.current_value`; no CRM event updates it; UI edits target only | 1: derive from activities, opportunities, tasks and dates; keep manual goal only as an explicit fallback | **Critical** |
| H-06 | Revenue/current KPI values — `backend/app/services/report_calculator.py:60-74, 298-317` | Revenue, intro calls, test projects and new clients come from goal current values | 1/2; define source records and calculate within the selected period | **Critical** |
| H-07 | BD health score — `backend/app/services/report_calculator.py:260-269` | Average of stored `account_health_score` values, which are mostly user-entered/defaulted | 2/1; define and implement a documented health rule, or display “Not calculated” | **High** |
| H-08 | Reply-rate comparison — `backend/app/services/report_calculator.py:314` | Always returns `"No comparison available"` while the UI presents a comparison-style KPI | 1/2; calculate prior-period change or label unavailable | **Medium** |
| H-09 | Dashboard focus time — `backend/app/routes/dashboard.py:81-84` | Fixed 25 minutes per follow-up/meeting/proposal task | 2: configurable default; document rule | **Medium** |
| H-10 | Dashboard action semantics/duplicate pipeline card — `backend/app/routes/dashboard.py:89-101, 127-134` | Duplicate “Prospects” cards; “Intro Call Scheduled” counts meeting-preparation tasks; “Replies Awaiting Response” counts In Conversation leads; action routes ignore account filters | 1/2; remove duplicate card; define metric source; fix links | **High** |
| H-11 | Dashboard period — `backend/app/routes/dashboard.py:34-42, 192` | `period` is accepted and echoed, but all calculations use a fixed trailing 7-day window | 1/2; implement date range or remove the parameter | **High** |
| H-12 | Report period/UI — `backend/app/services/report_calculator.py:44-49`; `frontend/js/pages/reports.js:3-18,48` | `period` is ignored; UI says “Current month” with no date control | 1/2; implement date range and timezone-aware boundaries | **High** |
| H-13 | Intelligence radar score/fit fallback — `backend/app/services/intelligence_engine.py:44-65` | Score is `max(company.account_health_score, latest signal relevance)`; no opportunity/activity fit calculation; fallback service “General VFX” | 2/1; define configurable ranking and explicit “insufficient data” state | **High** |
| H-14 | Intelligence search rule branches — `backend/app/services/intelligence_engine.py:142-182` | Keyword branches include hardcoded company names “Electric” and “Demo Studio Charlie”; presented as natural-language/AI search | 1/2; structured filters over records, not company-name special cases; label rule-based behavior honestly | **High** |
| H-15 | Nova sender/studio identity — `backend/app/ai/nova_service.py:31-131, 147-241` | Drafts use “Demo Owner”, `demo.owner@example.test`, “Demo Studio” and fixed participant names regardless of current user/workspace | 3/4; use workspace identity/user profile; provider integration remains Phase 3 | **High** |
| H-16 | Nova suggested external actions — `backend/app/ai/nova_service.py:40-131` | Suggests “Send via LinkedIn”, “Open in Mail Client”, “Add to Calendar”, etc.; UI disables them, but API text can imply available automation | 3/2; keep drafts review-only and remove unavailable action claims from output or map them to actual supported UI | **High** |
| H-17 | Development seed records — `backend/app/services/seed_data.py:14-45, 730-777` | Sample companies, contacts, goals, activities and invented opportunity/signal values appear in the demo workspace and feed reports | 5; keep explicitly marked demo data and exclude/protect from real reporting where possible | **High** |
| H-18 | Settings default stages/markets/integrations — `backend/app/routes/settings.py:67-78`; `frontend/js/pages/settings.js:310-435` | Default stage list and market defaults are static; integration statuses are static UI declarations | 2/3 for defaults; 4 for integration statuses; show unavailable until configured | **Medium** |

### 3.1 Demo records versus live records

The development seeder is correctly gated by environment and the workspace has `is_demo=True`, but the “Sample data” marker is primarily visible in the workspace switcher/team screen. Sample goals and records can still appear in reports and Mission Control without a page-level persistent demo watermark. The audit recommends either:

- exclude demo workspaces from real reporting/export defaults, or
- display a persistent, page-level “Demo data” banner and provenance marker.

---

## 4. CRM workflow gaps

### 4.1 Relationships / Leads

**Working today**

- List, detail, create, update and delete APIs.
- Server-side stage/country/company/priority/search filters.
- Lead detail includes company, recent activities, tasks and opportunities.
- Activity creation updates `last_activity_at`.
- Lead-level owner can be supplied during creation; assignee validation rejects non-members.
- Roles enforce Viewer read-only and Member own/assigned update rules.
- Frontend supports client-side filter/search, lead creation, stage changes, notes, activity logging and child task/opportunity creation.

**Gaps**

- **High:** Lead ownership cannot be changed after creation; `LeadUpdate` has no `owner_id` and there is no assignment UI. The create API accepts owner assignment only for callers with `crm.assign`.
- **Critical/High:** No duplicate detection on manual create or edit. There are no workspace-scoped unique constraints for normalized email/LinkedIn URL.
- **High:** No stage transition validation or stage history. Any string can be written by the API; the UI changes stage in place with no audit.
- **High:** No delete UI despite backend delete. Deleting a lead cascades activities and tasks and nulls opportunity lead references without an audit trail.
- **Medium:** The client search filters only rendered row text; backend search also covers email/company and is not used.
- **Medium:** No pagination/sorting; the full lead list is loaded into the page.
- **Medium:** Contact channels are free text; no email/URL validation or consent/do-not-contact workflow beyond the DND stage.
- **Medium:** “Files” tab is an explicit empty-state placeholder; no file/attachment model.
- **Low:** `ai_relationship_summary` is displayed as a stored AI draft but there is no endpoint that generates or refreshes it.

Source: `backend/app/routes/leads.py`, `backend/app/schemas/schemas.py:123-181`, `frontend/js/pages/relationships.js`.

### 4.2 Accounts

**Working today**

- Company list/detail/create/update/delete APIs.
- Company detail aggregates decision makers, opportunities, activities and signals.
- Company code edit, account creation, opportunity creation and tabs in the UI.
- Workspace isolation and cross-workspace delete protection.
- Account deletion refuses cross-workspace children.

**Gaps**

- **Critical:** Fit matrix and top opportunity areas are hardcoded (`companies.py:158-170`) and are not company-specific.
- **Critical:** New accounts are populated with invented defaults: health 85, revenue range, founded year, size, preferred regions, etc. The UI sends health 85 explicitly.
- **High:** Company owner cannot be assigned/changed; no assignment UI.
- **High:** There is no account edit or delete UI despite backend support.
- **High:** Account health is a stored number with no formula; reports average it as if calculated.
- **High:** No duplicate company detection or normalized unique keys.
- **Medium:** Account notes are just `company_description`/`ai_summary`; no separate notes history.
- **Medium:** Company activity creation is not exposed in the account view; activities are created through a lead.
- **Medium:** Decision makers table has no edit/remove/reassign actions.
- **Medium:** Company “AI summary” is a stored free-text field; no provenance, update source or refresh action.
- **Low:** Account search is client-side; backend filters are unused.

Source: `backend/app/routes/companies.py`, `backend/app/schemas/schemas.py:184-247`, `frontend/js/pages/accounts.js`.

### 4.3 Activities

**Working today**

- `GET /api/activities` with company/lead/channel filters and limit.
- `POST /api/activities` with workspace relationship validation; updates lead last activity.
- UI logs activities from a lead and displays company/lead timelines.
- Workspace and role validation on create.

**Gaps**

- **High:** No update or delete endpoint; activities are immutable once created.
- **High:** No activity–opportunity association; activity is only company/lead-scoped.
- **Medium:** Fixed 50-row default limit with no offset/cursor; no date filter.
- **Medium:** No standalone activity page, no search, no channel/type management.
- **Medium:** No attachments, external message IDs, direction, outcome or next-step fields.
- **Low:** Activity type/channel are unvalidated free strings.

Source: `backend/app/routes/activities.py`, `frontend/js/pages/relationships.js` and `accounts.js`.

### 4.4 Tasks

**Working today**

- List/create/update/delete APIs.
- Optional lead/company associations with relation validation.
- Completion timestamp set on status change.
- Mission Control task creation/completion and lead task creation.
- Workspace and role enforcement.

**Gaps**

- **High:** No task assignee/reassign capability; owner is always the creator in `create_task`; `TaskCreate` has no owner/assignee.
- **High:** No due-date input in either task UI, despite backend support. Mission Control tasks and lead tasks are created with no due date.
- **High:** No reminder/notification/overdue workflow beyond dashboard counting.
- **Medium:** No task opportunity link, no task edit UI, no delete UI, no filter/sort UI.
- **Medium:** Task type/priority/status free strings, no transition rules.
- **Low:** Dashboard “Done” completes from a modal only; there is no task list page.

Source: `backend/app/routes/tasks.py`, `frontend/js/pages/mission-control.js` and `relationships.js`.

### 4.5 Opportunities

**Working today**

- List/create/update/delete APIs.
- Filters by company, stage and status.
- Company/lead relation validation.
- Account and lead opportunity creation.
- Values, probability, stage, status, fit score and expected close date exist in the model/schema.

**Gaps**

- **High:** No UI to edit an opportunity or progress its stage/status; only creation is exposed.
- **High:** No stage-transition history and no won/lost reason; stage changes overwrite prior state.
- **High:** No currency or exchange-rate field; `estimated_value` is a bare float.
- **High:** No UI for expected close date, probability, next action or forecast weighting.
- **High:** No opportunity owner assignment; creation always assigns the current user.
- **Medium:** Stage/status are unvalidated strings; possible contradictory states (e.g. stage Qualification with status Won).
- **Medium:** No opportunity–activity/task associations.
- **Medium:** No delete UI; delete API exists.
- **Medium:** No pipeline board or aggregate forecast view.

Source: `backend/app/routes/opportunities.py`, `backend/app/schemas/schemas.py:47-88`, `frontend/js/pages/accounts.js` and `relationships.js`.

### 4.6 Goals and reports

**Working today**

- Goal list/update APIs with role checks.
- Settings target editing, dashboard goal display, report goal display.
- Reports calculate funnel, engagement, regions, services, six-month trend, outreach summary and recommendations from records.
- Reports use `N/A` where email opens and some comparisons are unavailable.

**Gaps**

- **Critical:** Goals’ current values are not updated by CRM events. Reports/dashboard therefore present seeded or manually stored progress as if it were live.
- **High:** Report/dashboard period parameters are ignored; there is no real date-range filtering.
- **High:** Revenue/current KPIs depend on goal fields, while regional/trend revenue comes from won opportunities; the two can disagree.
- **High:** BD health is an average of stored account scores rather than a calculated health rule.
- **High:** No per-user or per-team goals; goals are workspace-wide and have no owner.
- **Medium:** No goal progress history/snapshots or goal create/delete UI.
- **Medium:** Reply-rate comparison is fixed to “No comparison available.”
- **Medium:** Pipeline funnel counts opportunities by stage but won revenue by status; status/stage inconsistency is possible.
- **Medium:** No forecasting, weighted pipeline, conversion-rate history or individual performance reporting.

Source: `backend/app/services/report_calculator.py`, `backend/app/routes/dashboard.py`, `frontend/js/pages/reports.js`, `frontend/js/pages/settings.js`.

### 4.7 Signals and intelligence

**Working today**

- Signal records exist and are workspace-scoped.
- Intelligence aggregates companies, signals and opportunities into radar, hiring feed, recommendations and market stats.
- Rule-based natural-language search returns matched companies/leads/signals.
- UI has stored-signal status, empty states, search and refresh.

**Gaps**

- **High:** No signal create/update/delete or ingestion route; `SignalCreate` exists but is unused.
- **High:** No signal review/dismiss/convert-to-task workflow or source/provenance approval.
- **High:** Radar score is a simple max of health and signal relevance, not a defined fit ranking.
- **High:** Search is keyword/branch logic with hardcoded company names, not an LLM or structured query engine.
- **Medium:** `fit_service` fallback “General VFX” is not tied to the workspace service portfolio.
- **Medium:** No pagination/filtering for signals; UI only shows hiring signals in the main feed and does not expose all types.
- **Low:** Signal relevance/score and source URL are unvalidated.

Source: `backend/app/services/intelligence_engine.py`, `backend/app/routes/intelligence.py`, `frontend/js/pages/intelligence.js`.

### 4.8 Data quality, CSV and import/export

**Working today**

- CSV imports are workspace-bound and file-size/type limited.
- Company/lead imports detect exact duplicate company code, website, LinkedIn URL or email/linkedin.
- CSV exports are workspace-scoped and formula-injection protected.
- Import returns imported/skipped/error counts.

**Gaps**

- **High:** Manual creates have no duplicate check, and imported duplicate matching is exact-case/raw-string rather than normalized. Email addresses are not lowercased for lead matching; URLs are not canonicalized.
- **High:** Imported companies/leads accept arbitrary relationship stages, priorities, URLs, emails and account health scores; only `account_health_score` is parsed as an integer.
- **High:** Import commits the whole batch at the end with no per-row transaction isolation or explicit rollback; a database failure can produce an opaque 500.
- **Medium:** There is no preview, merge/update policy, owner assignment, or import for opportunities/tasks/signals.
- **Medium:** Export columns omit owner, assigned user, opportunity stage history/close information and audit/provenance fields.
- **Medium:** Report export uses the same static goal-based KPI calculation as the report page.
- **Low:** Imported records have no source/provenance column beyond `created_by_user_id`.

Source: `backend/app/services/import_service.py`, `backend/app/routes/import_export.py`, `frontend/js/pages/settings.js`.

### 4.10 UI state coverage

- Primary pages open with explicit loading text and replace it with content or an error card.
- Empty-state coverage is good for empty workspaces on Mission Control, Relationships, Accounts, Reports, Intelligence, Settings, team and Nova.
- Child-tab empty states exist for activity timelines, tasks and opportunities.
- Report tables can render an empty table body without an explanatory empty row when there are no regions/services.
- Forms generally surface API errors through toasts or error cards; no form currently preserves an inline field-level validation message from a `422` response.
- Error retry is present on the main page modules, but not on every modal/child tab.
- There is no optimistic concurrency UI or conflict-resolution message because the backend has no version field.

### 4.11 Settings

**Working today**

- Profile update for authenticated user.
- Workspace target markets, service portfolio, pipeline stages and Nova preferences storage.
- Goals target updates, CSV import/export, role-gated settings.
- Truthful integration statuses in the current UI.

**Gaps**

- **High:** Service portfolio and pipeline stages are read-only in the UI even though the settings API allows them.
- **High:** Nova preferences are stored but not configurable beyond a status drawer; no provider/model selection (Phase 3).
- **Medium:** Integration cards are static UI, not driven by the stored `integrations` setting or actual connection tests.
- **Medium:** Profile email changes are accepted without email verification or re-authentication.
- **Medium:** Settings values are arbitrary JSON; no typed validation for markets, portfolio or stages.
- **Low:** Default market/stage lists are hardcoded fallbacks.

Source: `backend/app/routes/settings.py`, `frontend/js/pages/settings.js`.

### 4.12 Remaining frontend placeholder or static logic

- Reports renders a static “Current month” label and has no date-range control (`reports.js:3-18,48`).
- Header date selector is informational only; it does not drive dashboard or report queries (`header.js:327-341`).
- Settings renders service portfolio, pipeline stages, Nova preferences and integrations as read-only/status views even where parts of the backend can store them (`settings.js:310-442`).
- Relationships “Files” is an explicit unavailable placeholder (`relationships.js:319-329`).
- Nova action buttons call real template endpoints, but suggested external actions are intentionally disabled; no send, calendar, LinkedIn or email action exists (`nova-copilot.js:235-267`).
- New-account UI sends `account_health_score: 85` as if it were a calculated value (`accounts.js:650-670`).
- Dashboard action links assume route parameters that Accounts/Relationships do not fully honor (`mission-control.js:114,165`; `accounts.js:6-8`).
- Notification bell is explicitly unavailable rather than a fake inbox (`header.js:343-359`).
- Integration status indicators are currently static truthful declarations, not API-backed status records (`settings.js:401-442`).

---

## 5. Data-model limitations and consistency risks

| ID | Limitation | Effect | Severity |
|---|---|---|---|
| D-01 | No stage-history or CRM audit table; `AuditEvent` is only used by team/workspace/invitation flows | Cannot answer who changed stage/value/owner, or reconstruct lost/won history | **Critical** |
| D-02 | No unique/normalized keys for company name/code, lead email/LinkedIn URL | Duplicate contacts/companies are easy to create | **Critical** |
| D-03 | Firmographic fields are free-text/defaulted (`estimated_revenue` string, default size/revenue/founded) | Reports and profiles show unverified “facts” | **High** |
| D-04 | Opportunity has no `currency`, `closed_at`, `lost_reason`, `won_reason`, or stage-history relation | Cannot forecast accurately or explain outcomes | **High** |
| D-05 | No assignment fields on Activity/Goal/Signal; company/opportunity/task owner fields exist but are not editable through supported APIs/UI | Team workload and ownership are incomplete | **High** |
| D-06 | Activities and tasks have no `opportunity_id` | Cannot trace deal work to activities/tasks | **High** |
| D-07 | Goals have no `user_id`, date range, progress history or computed source | No individual performance or truthful progress | **High** |
| D-08 | Naive UTC datetimes (`utcnow()` strips tzinfo); `User.timezone` is unused by calculations; frontend formats in browser local time | Date boundaries and reports can shift across timezones | **High** |
| D-09 | CRM deletes are hard deletes with cascades; no soft-delete/restore policy | Accidental data loss and broken historical reporting | **High** |
| D-10 | Stage/status/priority/type/score fields have no enum/check constraints or range validation | Invalid/contradictory states are persisted | **High** |
| D-11 | Signals have no source-record ID, ingestion status, review state or duplicate constraint | Repeated/untraceable signals | **Medium** |
| D-12 | Settings are arbitrary JSON key/value rows | Cannot validate configuration or migrate it safely | **Medium** |
| D-13 | No attachment/notes entity; lead notes and company description are single text fields | No notes history or file provenance | **Medium** |
| D-14 | No optimistic version/lock field on CRM records | Concurrent edits silently last-write-wins | **High** |

---

## 6. API and frontend gaps

### 6.1 Contract integrity

The frontend API client paths and HTTP methods match the current backend contracts and the Phase 1F contract test passed. There are no broken endpoint paths found in the audited frontend calls.

Frontend API methods that currently have no product UI are not contract failures: e.g. `getMember`, `getActivities`, `getOpportunities`, `getGoals`, `deleteLead`, `deleteCompany`, `deleteOpportunity`, `deleteTask`, `novaOutreach`, `novaCompany`. They represent backend-only or currently unused surface.

### 6.2 Broken or misleading UI links

| ID | Issue | Source | Severity |
|---|---|---|---|
| A-01 | Opportunity search results use `#accounts?id=X&tab=opportunities`, but `AccountsPage.render` ignores `tab` | `backend/app/routes/search.py:106`; `frontend/js/pages/accounts.js:6-8` | **Medium** |
| A-02 | Dashboard “Total Leads” uses `stage_key=total_leads`, which is not a valid relationship stage | `backend/app/routes/dashboard.py:90`; `frontend/js/pages/mission-control.js:114` | **Medium** |
| A-03 | Duplicate “Prospects” dashboard cards use `prospects` and `prospects_pool`; the latter is not a valid stage | `backend/app/routes/dashboard.py:94-97` | **Medium** |
| A-04 | “Proposals Due” and “Accounts Needing Research” link to `#accounts?stage=...`, but Accounts ignores all query params except `id` | `backend/app/routes/dashboard.py:132-133`; `accounts.js:6-8` | **Medium** |
| A-05 | Header date selector opens an informational modal only; no date filter is dispatched or sent to dashboard/reports | `frontend/js/components/header.js:327-341` | **Medium** |
| A-06 | Reports displays “Current month” with no selectable period; API accepts a `period` parameter that is ignored | `frontend/js/pages/reports.js:3-18,48`; `report_calculator.py:44-49` | **High** |

### 6.3 Missing or incomplete API capabilities

| Capability | Status | Evidence |
|---|---|---|
| Activity update/delete | Missing | `backend/app/routes/activities.py` only GET/POST |
| Signal create/update/delete | Missing | `SignalCreate` in schemas but no mutation route; only GET |
| Goal create/delete | Missing | `goals.py` only GET/PUT |
| Company/opportunity/task owner assignment/reassignment | Missing or create-only | `CompanyCreate`, `OpportunityCreate`, `TaskCreate` do not accept owner/assignee; `LeadUpdate` lacks `owner_id` |
| CRM audit/history | Missing | `record_audit_event` used only by workspaces/invitations |
| Stage history | Missing | Opportunity/Lead updates overwrite fields |
| Duplicate-check API | Missing | No endpoint/constraint; import has local exact checks |
| Pagination/sorting | Missing | `.all()`/no offset for leads, companies, opportunities, tasks; activities fixed limit |
| Report date range | Missing | `period` ignored |
| Goal progress derivation | Missing | No code updates `Goal.current_value` |
| Opportunity currency/forecast/lost reason | Missing | Model/schema absent |
| Activity/task opportunity association | Missing | Models have only lead/company |
| CRM audit export events | Missing | Export routes do not call `record_audit_event` |

### 6.4 UI-only or partially exposed features

- Relationships “Files” tab is an explicit unavailable empty state; no file storage.
- Settings service portfolio, pipeline stage editor, Nova preferences and integration details are status/read-only surfaces.
- Nova suggested actions are intentionally disabled; the backend still emits external-action labels.
- Company “AI summary” and lead “AI relationship summary” are stored fields with no generation/refresh workflow in this phase.
- Notifications are explicitly unavailable; no notification service.
- Reports has no period control; the visible date badge is informational.

---

## 7. Test coverage matrix

### 7.1 Current baseline

| Suite | Count | Result |
|---|---:|---|
| `tests/test_api.py` | 10 | Passed |
| `tests/test_auth.py` | 14 | Passed |
| `tests/test_cli.py` | 1 | Passed |
| `tests/test_csv_security.py` | 2 | Passed |
| `tests/test_migrations.py` | 5 | Passed |
| `tests/test_team_lifecycle.py` | 22 | Passed |
| `tests/test_workspace_isolation.py` | 16 | Passed |
| **Backend total** | **70** | **Passed** |
| `e2e/tests/api-contract.spec.js` | 1 | Passed |
| `e2e/tests/auth.spec.js` | 7 | Passed |
| `e2e/tests/crm.spec.js` | 5 | Passed |
| `e2e/tests/invitations.spec.js` | 5 | Passed |
| `e2e/tests/nova.spec.js` | 3 | Passed |
| `e2e/tests/roles.spec.js` | 6 | Passed |
| `e2e/tests/security-errors.spec.js` | 6 | Passed |
| `e2e/tests/workspace-team.spec.js` | 6 | Passed |
| **Browser total** | **39** | **Passed** |

### 7.2 Module coverage matrix

| Module | Backend coverage | Browser coverage | Important untested/missing scenarios |
|---|---|---|---|
| Mission Control | Field smoke + workspace-specific dashboard test | Load, task create/complete, empty state | Exact metric definitions, period filtering, action-link destinations, duplicate pipeline cards, due-date semantics |
| Relationships | List/detail, cross-workspace isolation, role updates, assignment at create | List/filter/search, create, stage, notes, activity, task, opportunity, header search | Duplicate detection, reassignment, delete/cascade, stage history, pagination, invalid stage/URL/email |
| Accounts | List/detail, cross-workspace delete protection | Create, code edit, company tabs, opportunity create | Account edit/delete, owner assignment, health calculation, hardcoded fit matrix, duplicate company, account activity creation |
| Activities | Create/list and relation validation | Log/read activity | Update/delete, opportunity association, date/channel validation, pagination |
| Tasks | CRUD and cross-workspace scoping | Create/complete task | Assignment, due date/overdue UI, reminders, filters, delete UI, opportunity association |
| Opportunities | CRUD and relation validation | Create/list | Stage transition, forecast/probability, owner assignment, currency, close date, won/lost reasons, delete UI |
| Goals | GET/PUT and role checks | Target edit, dashboard display | Current-value derivation, goal history, create/delete, per-user goals, date ranges |
| Signals | GET/intelligence aggregation | Display/search/refresh | Signal CRUD/ingestion/review, duplicate handling, all signal types, pagination |
| Intelligence | Overview/search fields | Load/search/refresh/empty | Ranking formula, hardcoded keyword branches, service fit semantics, signal filters |
| Reports | Response fields and workspace isolation | Load, drilldown, empty workspace | Exact report math, date ranges, goal-derived KPIs, health calculation, period equality |
| Settings | GET/update/profile/role checks | Profile, goals, markets, import/export, role states | Service portfolio/pipeline/Nova edit, integration state source, email verification |
| Nova | Template response and no-provider behavior | Draft, HTML escaping, Viewer gating, honesty | Hardcoded identity, provider/fallback (Phase 3), conversation persistence/cost |
| Team/workspaces | 22 lifecycle tests | 6 browser tests including destructive actions | Concurrent workspace/record operations, CRM audit, assignment concurrency |

### 7.3 Critical missing test scenarios requested for Phase 2

- **Concurrent workspace operations:** no concurrent session selection/archive/role update test.
- **Concurrent record updates:** no test for two users updating the same lead/opportunity/task; last-write-wins is not guarded.
- **Data consistency:** no reconciliation test that report KPI values equal underlying records after create/update/delete.
- **Relationship deletion:** backend cross-workspace delete protection is tested; normal lead/company deletion cascade/orphan semantics and audit are not.
- **Report accuracy:** report tests check field presence, not calculated values against known fixtures.
- **Multi-user assignments:** lead creation assignment is tested; company/opportunity/task assignment and reassignment are not.
- **CRM audit history:** no test because no CRM audit events exist.
- **Duplicate detection:** no tests for duplicate manual records or normalized import duplicates.
- **500 vs. simulated failures:** the browser 500 test intentionally intercepts `/api/dashboard` and is a UI failure-handling test, not evidence of an application defect. The earlier real intelligence-search 500 was a `NameError` and is fixed. No current unexplained real 500 was observed in the baseline.

---

## 8. Security and reliability concerns

### 8.1 Preserved strengths

- Argon2id password hashing and generic login failures.
- HttpOnly session cookie, readable CSRF cookie, double-submit validation.
- Session rotation, revocation, idle/absolute expiry.
- Workspace-scoped queries and `404` behavior for foreign records.
- Server-side role enforcement independent of hidden UI.
- Invitation token hashing, expiry, single-use redemption and concurrency handling.
- CSV formula-injection neutralization for exported text cells.
- Upload size/type limits and CSRF-protected mutations.
- Browser XSS/escaping tests and no uncaught page errors.

**These must remain unchanged in Phase 2.**

### 8.2 Concerns and rankings

| ID | Concern | Impact | Severity |
|---|---|---|---|
| S-01 | No CRM audit events or stage/value history | No accountability for shared data changes, exports or deletes | **Critical** |
| S-02 | Hardcoded/derived-looking values are shown as business facts | Users may make decisions on fabricated health, fit and progress data | **Critical** |
| S-03 | CRM deletes cascade without soft delete/audit | Irreversible loss of history | **High** |
| S-04 | No optimistic locking; concurrent edits last-write-wins | Silent loss of another user’s changes | **High** |
| S-05 | Naive timestamps vs. user timezone | Date-scoped metrics/reports are wrong near midnight and across regions | **High** |
| S-06 | Profile email can be changed without verification/re-authentication | Account identity/session integrity risk | **Medium** |
| S-07 | No normalized duplicate constraints | Duplicate contacts/accounts and split histories | **High** |
| S-08 | Settings JSON and CRM strings have little validation | Invalid configuration/data can be persisted; downstream errors | **High** |
| S-09 | No general request rate limiting beyond login | AI/CRM endpoints can be abused by an authenticated account | **Medium** |
| S-10 | No retention/deletion/export policy for CRM personal data | Privacy/offboarding gap | **Medium** |
| S-11 | Demo records are not persistently labeled in every reporting surface | Demo values can be mistaken for live performance | **High** |
| S-12 | Search and report query strings have no maximum length/pagination | Minor denial/performance risk on large datasets | **Low** |

### 8.3 Top ten CRM improvements

| Rank | Improvement | Why it matters | Severity |
|---:|---|---|---|
| 1 | Remove/replace fabricated company health, fit, firmographic and opportunity defaults | Users currently see invented values as if they were verified | **Critical** |
| 2 | Derive goal and report KPIs from CRM records and define every metric | Executive progress currently relies on stored static values | **Critical** |
| 3 | Add CRM audit events and lifecycle history | Team changes, stage changes, deletes and exports are not attributable | **Critical** |
| 4 | Complete owner/assignee workflows for companies, leads, opportunities and tasks | Team CRM cannot distribute or hand over work | **High** |
| 5 | Add duplicate detection/normalized uniqueness | Contact and account histories can split across duplicates | **High** |
| 6 | Implement opportunity stage/status transitions, history, currency and won/lost outcomes | Pipeline and forecast numbers are currently unreliable | **High** |
| 7 | Complete task due-date, assignment, reminder and completion workflows | Follow-ups cannot be managed as a real task queue | **High** |
| 8 | Implement real date-range/timezone semantics for dashboards and reports | Period labels currently do not change the underlying calculation | **High** |
| 9 | Add pagination, server filters and sorting | Current pages load and filter complete datasets in the browser | **High** |
| 10 | Make signals and intelligence derived from defined sources rather than hardcoded branches | “AI” rankings and searches currently rely on static rules | **High** |

### 8.4 Security and reliability evidence

The security concerns above map to these implementation areas:

- S-01: `backend/app/services/audit_service.py`; callers are limited to `routes/workspaces.py` and `services/invitation_service.py`.
- S-03: hard-delete routes in `routes/companies.py:221-232` and `routes/leads.py:266-277`.
- S-04: read-modify-write update routes in `routes/leads.py:225-263`, `routes/opportunities.py:94-123` and `routes/tasks.py:93-124`.
- S-05: naive `utcnow()` in `models/models.py:19-26`; user timezone stored but not used by reports.
- S-06: `routes/settings.py:81-117`.
- S-07: non-unique CRM indexes in `models/models.py:301-400`; exact-match duplicate checks in `services/import_service.py:39-51, 118-134`.
- S-08: permissive CRM defaults in `schemas/schemas.py`; arbitrary setting values in `routes/settings.py:120-156`.
- S-09: login-only throttle in `backend/app/auth/throttle.py`; CRM and AI routers have no general request limit.
- S-10: no retention/deletion workflow endpoints in `routes/import_export.py` or workspace routes.
- S-11: seeded demo records in `services/seed_data.py:14-45, 730-777`.
- S-12: unbounded search/report query text in `routes/search.py` and `routes/reports.py`.

---

## 9. Recommended implementation priorities


### Priority 0 — Truthfulness and integrity gates

1. Define the source of truth for every visible KPI: follow-up, reply, intro call, proposal, active opportunity, revenue, health, fit, forecast.
2. Remove or derive hardcoded company fit matrices/top opportunity areas; never display a company-specific score without a defined source.
3. Remove fabricated defaults from CRM create paths; use null/unknown or explicit user input.
4. Derive goal current values from activities/opportunities/tasks/leads within defined periods.
5. Add CRM audit/history for create/update/delete, owner changes, stage/value changes and exports.
6. Implement timezone-aware UTC storage and user-timezone display/reporting.

### Priority 1 — Complete core lifecycle

7. Company/lead edit/delete with explicit cascade/retention rules.
8. Owner/assignee selection and reassignment for companies, leads, opportunities and tasks.
9. Duplicate detection for manual entry and import, with normalized workspace-scoped keys.
10. Opportunity stage/status rules, history, currency, expected close and won/lost outcomes.
11. Task due dates, overdue handling, assignment, reminders and opportunity linkage.
12. Activity update/delete, opportunity association and provenance.

### Priority 2 — Reporting and scale

13. Report/dashboard date ranges and exact reconciliation tests.
14. Per-user/team goals, forecasting and conversion metrics.
15. Server-side filters, sorting and pagination; client should not load all records.
16. Enhanced CSV parsing, normalized matching, row-level validation and audit.
17. Signal ingestion/review workflow and defined ranking; remove hardcoded search brand names.

### Priority 3 — UX and hardening

18. Complete settings editors for service portfolio, pipeline stages and integration status.
19. Remove Nova template identity hardcoding; defer real provider work to Phase 3.
20. Add concurrent update/delete/audit tests, accessibility/responsive checks and production error monitoring.

---

## 10. Proposed Phase 2 slices (2B–2F)

### Phase 2B — Truthful CRM data foundation

**Goal:** make visible CRM values either real, user-defined or explicitly unknown; add the validation/audit foundation needed by later slices.

**Scope**

- Define KPI and stage/status/type/priority/score vocabularies in one shared backend module and enforce them.
- Replace fabricated CRM defaults with null/unknown or explicit user-supplied values.
- Remove the hardcoded company fit matrix/top opportunity areas from default API responses (replace with empty/config-driven data or a clearly labeled demo mode).
- Add CRM audit events for create/update/delete/export and owner/stage/value changes.
- Add timezone-aware storage/display plan and date-boundary utilities.
- Add database migrations only where justified (validation/history/audit fields).

**Acceptance criteria**

- New company/opportunity/lead responses contain no invented revenue, founded year, health, fit score, probability or confidence unless supplied/configured.
- Every visible company screen either has data-derived intelligence or an explicit “not enough data” state; no Demo Studio/hardcoded fit matrix.
- CRM create/update/delete writes an audit event with actor, workspace, entity and safe metadata.
- Invalid stage/status/priority/score/URL/date payloads return `422`.
- Existing auth, tenancy, invitation and CSV protections remain green.

### Phase 2C — Contact and account lifecycle

**Goal:** complete the target-account and decision-maker workflow.

**Scope**

- Company/lead edit/delete UI and documented cascade/retention rules.
- Owner/assignee selection and reassignment for companies and leads.
- Duplicate detection and merge/resolve workflow for contacts/companies.
- Contact fields validation, notes/history and activity creation from company and lead.
- Contact/account deletion audit and soft-delete/restore policy where feasible.

**Acceptance criteria**

- Manager/Owner can assign/reassign records; Member behaves per matrix.
- Duplicate company/lead creation returns a clear conflict or review result.
- Deleting records shows impact and is audited; no silent orphaned records.
- Account notes/activity history is persisted and visible after reload.

### Phase 2D — Opportunity, task and activity workflow

**Goal:** make the deal and follow-up workflow operationally complete.

**Scope**

- Opportunity stage transitions, stage history, probability/forecast, currency, expected close, won/lost reasons and owner assignment.
- Task assignee, due date, overdue/reminder behavior and opportunity association.
- Activity update/delete and opportunity association; activity/outcome history.
- Consistent delete/cascade rules and audit events for all three entities.

**Acceptance criteria**

- An opportunity can move through defined stages with a visible history; won/lost requires a reason and timestamp.
- Task due dates, assignment and completion are visible and reportable.
- Activities can be updated/deleted by authorized roles and linked to an opportunity.
- No stage/status contradiction is accepted by validation.

### Phase 2E — Trustworthy goals, reports and intelligence

**Goal:** make all executive metrics reconcile with underlying CRM records.

**Scope**

- Derive goal progress from defined sources; support per-user/team goals and date ranges.
- Implement dashboard/report period and timezone filtering; test exact math.
- Replace account-health averaging with a documented formula or explicit non-calculated state.
- Replace opportunity radar scoring and rule-based search special cases with defined, workspace-derived ranking/filter logic.
- Add persistent demo-data labeling/export exclusion.

**Acceptance criteria**

- For fixture data, dashboard and report totals equal direct DB/API calculations.
- Changing a period changes the visible metrics correctly; UTC/timezone boundary tests pass.
- No hardcoded company names, fit scores, health values or recommendations remain in live output.
- Demo workspace values are visibly marked or excluded from live exports.

### Phase 2F — Scale, data quality, audit and final hardening

**Goal:** make the completed CRM reliable under multi-user operation and ready for Phase 2 acceptance.

**Scope**

- Server-side search/filter/sort/pagination across CRM lists.
- Import normalization, row-level errors, duplicate policy, owner assignment and audit.
- CRM audit/history UI access for Owner/Admin.
- Concurrent update/delete tests, multi-user assignment tests and relationship-deletion tests.
- Nova template identity cleanup (no hardcoded sender/studio; real provider remains Phase 3).
- Complete browser regression and documentation.

**Acceptance criteria**

- No unbounded full-list loads for leads, companies, opportunities or tasks.
- Import produces row-level results, never silent defaults, and cannot cross workspaces.
- CRM audit history is visible to authorized roles and covers sensitive actions.
- Concurrent update tests behave deterministically with a documented conflict policy.
- Full backend/browser suites pass with no uncaught page errors or unexplained API failures.

---

## 11. Final audit conclusion and approval gate

The CRM should not move directly into broad feature work before Phase 2B–2E truthfulness and lifecycle work. The highest-risk issue is not missing buttons; it is that several polished screens currently communicate hardcoded or manually stored values as if they were calculated business intelligence.

The accepted foundation is stable and should be preserved. Phase 2 implementation should begin with KPI semantics, hardcoded-data removal, validation, audit and assignment, then complete the lead/account/opportunity/task lifecycle, then make reporting and intelligence derived from records.

**Audit status:** complete; baseline green; no application or database changes made. Awaiting approval before Phase 2B.
