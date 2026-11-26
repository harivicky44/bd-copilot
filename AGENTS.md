# AGENTS.md — BD_Copilot Project Rules

## Project mission

Continue the existing **StressFree BD Copilot** application: a business-development CRM for VFX and creative production studios. Its intended workflow is:

`Target Account → Decision Maker → LinkedIn Relationship → Opportunity → Meeting → Pilot/Test → Client → Revenue`

The supplied codebase is an existing prototype. Improve it incrementally. Do not rebuild it from scratch or discard working UI/API behavior without a clear technical reason.

## Read first

Before making changes, read:

- `README.md`
- `BD_COPILOT_AUDIT.md` (if copied into the project root)
- `OPENCODE_IMPLEMENTATION_ROADMAP.md` (if copied into the project root)
- relevant frontend page/component, backend route/service, ORM model, Pydantic schema and tests for the task

The original audit established a passing baseline of 8 pytest tests and clean JavaScript syntax. Re-run checks before and after changes.

## Existing stack — preserve by default

- Frontend: HTML, CSS and vanilla JavaScript.
- Backend: FastAPI + Uvicorn.
- ORM: SQLAlchemy.
- Validation: Pydantic v2.
- Database: SQLite for local development; `DATABASE_URL` is configurable.
- API prefix: `/api`.

Do not migrate to React, Next.js, Vue, a different backend framework or a new ORM unless explicitly requested or a concrete blocker is demonstrated and approved.

## Engineering rules

1. Inspect before editing. Identify the page module, API client method, backend route, service/model/schema and tests that own the behavior.
2. Make the smallest coherent change. Keep responsibilities separated: DOM/UI in frontend modules, HTTP in `ApiService`, request validation in schemas, persistence in route/service layers, and database structure in ORM models plus Alembic migrations.
3. Do not silently break existing routes or response fields. Prefer backwards-compatible additions and document intentional API changes.
4. Do not use hardcoded demo numbers as live business metrics. Calculate them from records and date filters. Where the database has no evidence, display “No data” or an explicit demo label; never fabricate a successful activity, signal, reply, meeting, revenue number or AI finding.
5. Keep development seed data isolated and visibly marked as sample data. Do not seed sample records into production or overwrite an existing user database.
6. Do not call an integration “connected”, “active” or “synced” unless the integration was actually authorized and tested. A stub endpoint must be labelled as a stub or unavailable.
7. Every button must perform its described action, be disabled with a clear explanation, or be clearly marked as not implemented. Never show a success toast for an action that only displayed a toast.
8. Provide loading, empty, success and error states for asynchronous UI flows.
9. Validate all incoming data. Use explicit response models, correct HTTP status codes and useful error messages.
10. Prevent unsafe HTML injection. Do not insert untrusted database, model, imported CSV or LLM strings directly into `innerHTML`. Use text nodes or a thoroughly tested HTML-escaping helper.
11. Keep date/time values timezone-aware and use UTC for storage. Convert to the user's configured timezone for display and date-scoped reporting.
12. Do not add dependencies without explaining why and updating the appropriate requirements file.
13. Do not add API keys, passwords, tokens, real contact exports or production `.env` files to source control.
14. Add/update automated tests for every meaningful backend or integration change. Do not rely only on manual inspection.
15. Run the project's tests and JavaScript syntax checks after changes. Report failures honestly; do not hide or skip failing tests to claim success.

## Database and migrations

- Do not rely on `Base.metadata.create_all()` as the long-term schema migration strategy.
- Create an Alembic revision for each schema change and verify both fresh-install and upgrade paths.
- Keep a backup before any destructive migration or database transformation.
- Use isolated SQLite databases for tests; tests must not mutate the user's local `bd_copilot.db`.
- Validate foreign keys and relationship ownership explicitly. Do not silently associate an imported lead with an unrelated first company when a company match fails.

## AI / Nova rules

- The current `NovaService` is deterministic template code; do not describe it as a live LLM integration.
- Introduce a provider/service abstraction so the UI and business logic do not depend on one vendor SDK.
- `GEMINI_API_KEY` exists in current configuration, but provider choice is not confirmed. Confirm the intended provider/model before locking the implementation. Read secrets only from environment configuration on the backend.
- Supply the model only the minimum relevant lead/company/activity/opportunity context required for the task.
- Distinguish database facts from inferred suggestions. Do not invent hiring signals, campaign news, relationship history, revenue, email addresses, project details or service fit scores.
- Return structured output where practical, include the CRM context used, handle rate limits/timeouts/provider failures and keep a safe user-review step before external actions.
- Never send a message or create an external event without explicit user confirmation.

## LinkedIn and browser-extension rules

- The archive contains API endpoints that accept lead/company capture payloads; it does **not** contain an implemented browser extension or a real LinkedIn integration.
- Build any extension as a separate, clearly named extension folder using Chrome Manifest V3.
- Capture must be explicitly user-triggered, show a preview of extracted fields, allow edits and ask for confirmation before saving.
- Use only documented/authorized integration capabilities and comply with the platform's current terms and API permissions. Do not bypass login, CAPTCHAs, rate limits, access controls or anti-bot protections.
- Do not build bulk profile scraping, automated connection requests, automated messaging, inbox scraping or other unapproved LinkedIn automation. If a capability requires an official API permission that is unavailable, state the limitation and leave it out.
- Authenticate extension-to-backend requests. Do not put private provider credentials or database secrets in extension code or content scripts.
- Deduplicate by normalized LinkedIn URL and email where supplied, but let the user resolve ambiguous duplicates rather than silently merging records.

## Security and deployment

- The current code has no authentication/authorization layer. Do not expose a hosted instance with real CRM data until authentication and record-level ownership/tenant checks exist.
- Replace permissive CORS with an explicit origin allowlist per environment.
- Generate secrets per environment; do not rely on the sample `SECRET_KEY` in `.env.example`.
- Add upload size/type limits, CSV validation, transaction rollback and row-level import errors.
- Apply rate limiting and audit logging to external-facing endpoints where appropriate.
- Keep the local development server bound to localhost unless the user explicitly configures a secure deployment.

## UI and design direction

- Preserve the navy/purple StressFree visual identity and the three-column workspace/coplanar layout shown in the supplied reference.
- Keep spacing, typography, navigation and responsive behavior consistent with existing CSS variables/components.
- Do not redesign the UI unless the task requests it. Prioritize functional correctness and truthful statuses.

## Required response format after each development task

At completion, report:

1. What changed (files and behavior).
2. Why the change was needed.
3. Tests/checks run and their exact results.
4. Known limitations or follow-up tasks.
5. Any migration/environment steps the user must run.

Never claim an integration or feature is complete merely because an endpoint or UI placeholder exists.
