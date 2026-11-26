# BD_Copilot — OpenCode Implementation Roadmap

Use this as the project execution order. Complete one phase at a time and keep the application runnable after each phase.

## Phase 0 — Baseline protection and developer setup

**Goal:** make the existing code safe to iterate on.

- Initialize Git if the project is not already under version control; commit the unchanged baseline before implementation.
- Add `.gitignore` for `.env`, virtual environments, `__pycache__`, `.pyc`, `.pytest_cache`, generated exports, local logs and local database files.
- Keep a backup of the included `bd_copilot.db`; do not edit or overwrite the only copy.
- Add `.env.example` with placeholders only and generate secrets locally.
- Ensure tests use isolated temporary SQLite databases and never mutate the developer's real database.
- Document exact Windows and cross-platform setup/run/test commands.
- Record the existing API contract before modifying routes.

**Exit criteria:** clean setup instructions; repeatable test run; no source-controlled secrets/cache/database artifacts; clean baseline tests.

## Phase 1 — Data correctness and trustworthy KPIs

**Goal:** every visible business metric is traceable to CRM records.

- Define exact meanings for “follow-up due”, “overdue”, “new reply”, “intro call”, “proposal due”, “active opportunity”, “revenue”, “reply rate” and each pipeline stage.
- Define date filter behavior and the timezone source. Store timestamps in aware UTC and convert for the active user's timezone.
- Replace fixed values in `routes/dashboard.py` with queries over Tasks, Activities, Leads, Opportunities and Goals.
- Remove the `max(actual, reference)` display logic. A count must reflect the database, not the visual reference screenshot.
- Replace fixed arrays in `services/report_calculator.py` with calculations over actual records. If there is insufficient data for email opens or LinkedIn acceptance rate, return null/unavailable instead of invented numbers.
- Replace fixed Opportunity Radar IDs/names in `services/intelligence_engine.py` with ranking derived from existing Company, Signal, Lead, Activity and Opportunity records.
- Make natural-language search return structured matches; do not pretend simple keyword matching is LLM reasoning.
- Add test fixtures with known records and assert expected calculations for date boundaries, empty data, stage changes and completed tasks.

**Exit criteria:** dashboard, reports and intelligence totals reconcile with database queries on seeded and empty databases; date filters change results correctly; no fabricated metrics remain in production paths.

## Phase 2 — Complete core CRM workflows

**Goal:** users can manage the entire relationship lifecycle without dead ends.

- Audit Relationships and Accounts forms against the API schemas.
- Complete create/edit/delete flows where appropriate, with confirmation for destructive actions.
- Ensure lead stage changes, notes, activity logging, follow-up task creation/completion and opportunity changes persist and refresh the affected views.
- Make list filters, search, deep links and selected-record context consistent.
- Provide robust loading, empty, validation and error states.
- Ensure company/lead delete behavior preserves or removes related records according to explicit business rules.
- Fix lead CSV import: if no company match exists, return a row error or offer explicit company creation; never default to the first company or ID 1.
- Validate CSV headers, email/URL fields, duplicate rules, numeric/date fields and file size; include rollback and row-level feedback.
- Make CSV export content match the import schema and expose export actions in the UI.
- Verify every visible action button actually performs its advertised behavior.

**Exit criteria:** a QA user can create a company, create/link a lead, log an interaction, schedule and complete a follow-up, create/update an opportunity, filter/search records and export/import without data corruption.

## Phase 3 — Real Nova Copilot

**Goal:** convert the current template generator into an actual context-aware AI assistant.

- Confirm intended provider/model. Current configuration hints at Gemini (`GEMINI_API_KEY`), but no live model connection exists yet.
- Create a provider adapter/service interface and keep vendor SDK calls out of route handlers.
- Add backend environment settings for provider, model, timeout, token limit and API key.
- Build context assemblers for a selected Lead, Company, recent Activities, active Tasks, Opportunities, Signals, Goals and Reports.
- Include only relevant context; do not send the entire database by default.
- Provide distinct actions: connection-note draft, first message, follow-up, email draft, meeting agenda, proposal note, account dossier, service pitch and performance analysis.
- Require the model to ground facts in supplied CRM context; ask it to say when data is missing. Do not fabricate news/hiring signals or personal relationship history.
- Return a structured response with content, assumptions/context references, suggested next steps and warnings where data is incomplete.
- Add a graceful no-key/offline state; avoid returning hardcoded demo content while displaying it as generated AI.
- Add tests with a mocked provider, timeout/error tests, empty-context tests and output-schema validation.
- Render model output safely; treat LLM output as untrusted text, not trusted HTML.

**Exit criteria:** Nova outputs vary based on actual selected record and user prompt, provider errors are handled, factual claims can be traced to CRM fields, and no external action runs without user approval.

## Phase 4 — LinkedIn capture extension MVP

**Goal:** capture an individual profile/company into the CRM with a user-controlled workflow.

- Create an extension folder separate from the FastAPI frontend.
- Use Chrome Manifest V3 with least-privilege host permissions.
- Implement a toolbar popup and content script for the supported profile/company page fields.
- Make capture explicit (user clicks the extension action); display extracted name, title, company, location, profile/company URL and any permitted visible fields in an editable preview.
- Add a clear “Save to BD_Copilot” confirmation.
- Authenticate extension requests to the backend with a per-user token. Never embed server secrets or provider API keys in the extension.
- Add backend duplicate lookup endpoints and conflict resolution; normalize LinkedIn URLs before comparing.
- Store source URL and capture timestamp for provenance.
- Add clear permission/status UI and extension install/setup documentation.
- Do not implement bulk scraping, inbox extraction, automated connection requests or automated messaging. Only add capabilities supported by documented permission and platform policy.

**Exit criteria:** a user can manually capture a supported profile/company, review/edit it, save it to the intended account and see the new record in the CRM; duplicate/error/auth paths are tested.

## Phase 5 — Real external integrations

**Goal:** replace “ready” placeholders with actual integrations.

- Google Sheets: OAuth consent, select spreadsheet/sheet, field mapping, import/export/sync, conflict policy, token refresh and sync logs.
- Email: choose provider and OAuth scope, draft/compose handoff first; sending requires an explicit confirmation. Avoid silent bulk outreach.
- Calendar: create a draft/event after review, request event permissions and handle timezone/invitee changes.
- Store credentials securely on the backend; do not expose refresh tokens in the browser.
- Remove false “connected/active” labels until a connection is authenticated and verified.

**Exit criteria:** each integration has a real account connection test, authorization revocation path, useful failure messages and integration tests/mocks.

## Phase 6 — Security, tenancy and production readiness

**Goal:** protect client/contact data before external deployment.

- Add authentication and authorization; decide single-user vs multi-user tenancy.
- Add owner/workspace scoping to every query and mutation.
- Protect extension/import/AI routes from anonymous access.
- Replace wildcard CORS with known origins.
- Use generated environment secrets and secret-management practices.
- Add rate limiting, request-size limits, CSV upload constraints, server-side validation and security logging.
- Escape untrusted data in the DOM; audit all `innerHTML` usage and add tests for malicious field values.
- Add database migrations, backup/restore and deployment health checks.
- Configure production database and HTTPS/reverse proxy only after auth/access checks are complete.

**Exit criteria:** access-control tests prevent cross-user reads/writes; no secrets are committed; security settings are environment-specific; backup/restore and migrations are exercised.

## Phase 7 — End-to-end QA and release

Test these journeys in a browser against a clean test database:

1. Create an account and decision-maker.
2. Capture or manually add a lead and verify duplicate handling.
3. Move relationship stage and log LinkedIn/email/meeting activity manually.
4. Create a follow-up and mark it complete.
5. Generate a Nova draft and copy/review it without accidental sending.
6. Create and progress an opportunity through stages.
7. Verify dashboard and reports reflect the underlying records and date range.
8. Import/export CSV and review row errors.
9. Disconnect an integration and confirm its UI status changes.
10. Test empty states, validation errors, permission failures, small screens and browser refresh/deep links.

**Release rule:** do not label the product production-ready while any high-severity auth, data integrity, fabricated-metric or integration-placeholder issue remains.
