# BD_Copilot — Codebase Audit

**Reviewed archive:** `BD_Copilot.rar`  
**Project identity in source:** StressFree BD Copilot v1.0  
**Review type:** Static code review, API/test smoke checks, data/schema inspection  
**Important:** This is an audit of the uploaded source only. No application source files were changed during the review.

## 1. Executive assessment

BD_Copilot is a promising, partially functional CRM prototype for business development in VFX and creative production studios. It already has a coherent product concept, a polished multi-workspace UI, a FastAPI backend, a relational data model, seeded sample records, and working CRUD/API foundations.

It should **not** yet be treated as a production-ready LinkedIn integration or AI-powered CRM. Several screens look complete because they are populated with carefully chosen sample values, but some of those values are hardcoded. Nova is currently a deterministic template engine rather than a connected LLM. The archive contains LinkedIn-capture API endpoints, but it does not contain a browser extension or a real LinkedIn integration.

**Recommended direction:** preserve the current visual design and vanilla-JS/FastAPI architecture. First make the CRM data and metrics trustworthy; then implement Nova through a provider adapter; then build a permission-based LinkedIn capture extension and the other integrations. Do not rewrite the application from scratch.

## 2. Product intent found in the project

The README describes the product workflow as:

`Target Account → Decision Maker → LinkedIn Relationship → Opportunity → Meeting → Pilot/Test → Client → Revenue`

The application is aimed at VFX and creative production businesses, with service categories including Commercial VFX, 3D Asset Creation, Paint & Roto, Animation, AI Production, and VR/XR.

The six documented workspaces are:

1. **Mission Control** — daily priorities, pipeline snapshot, goals, action items and morning brief.
2. **Relationships** — lead list, relationship stages, activity timeline, tasks and outreach drafting.
3. **Accounts** — company profiles, decision makers, account health, fit matrix and opportunities.
4. **Nova Intelligence** — hiring/company signals, opportunity radar and natural-language search.
5. **Reports & Performance** — revenue/goals, pipeline, engagement, regions, services and monthly trends.
6. **Workspace Settings** — profile, goals, markets, services, pipeline stages, Nova preferences, integrations and CSV import/export.

A persistent right-side **Nova Copilot** panel changes its available actions based on the current workspace.

## 3. Architecture observed

```text
Browser
  └── frontend/index.html
      ├── Vanilla JavaScript page modules
      ├── Vanilla CSS workspaces/components
      └── ApiService (/api/*)
              │
              ▼
        FastAPI application
          ├── REST route modules
          ├── NovaService (currently template-based)
          ├── intelligence/report/import services
          └── SQLAlchemy ORM
                  │
                  ▼
              SQLite by default
              PostgreSQL URL supported in configuration
```

### Stack and project structure

- **Frontend:** HTML5, vanilla CSS and vanilla JavaScript; no React/Vue build system and no `package.json` were included.
- **Backend:** Python + FastAPI + Uvicorn.
- **ORM/database:** SQLAlchemy 2.x; SQLite default; configuration accepts a `DATABASE_URL` for another SQLAlchemy-supported database.
- **Validation:** Pydantic v2-style schemas.
- **Migrations:** Alembic configuration/environment files exist, but there are no migration revision files.
- **AI configuration:** `GEMINI_API_KEY` is defined in `.env.example` and `config.py`, but no Gemini client/dependency or API invocation exists in the inspected code.
- **Entrypoints:** `run.py` and `run.bat`; expected local URL is `http://localhost:8000`.

### Main source folders

```text
backend/app/
  ai/nova_service.py
  models/models.py
  routes/                  # 14 route modules
  schemas/schemas.py
  services/                # seed, intelligence, import and report logic
frontend/
  index.html
  css/
  js/api.js
  js/app.js
  js/components/
  js/pages/
tests/test_api.py
bd_copilot.db
README.md
.env.example
```

## 4. What is implemented and working

### Backend/data foundations

The ORM defines nine main entities/tables:

- `User`
- `Company`
- `Lead`
- `Activity`
- `Opportunity`
- `Task`
- `Goal`
- `Signal`
- `Setting`

The supplied SQLite database contains sample records: 1 user, 8 companies, 10 leads, 7 activities, 5 opportunities, 6 tasks, 5 signals, 5 goals and 5 settings.

The following foundations are implemented:

- Lead list/detail/create/update/delete endpoints.
- Company list/detail/create/update/delete endpoints.
- Opportunity list/create/update/delete endpoints.
- Activity list/create endpoints.
- Task list/create/update/delete endpoints.
- Goal list/update endpoints.
- Settings read/update and profile update endpoints.
- Global search across CRM records.
- CSV company/lead import and CSV exports for companies, leads and reports.
- Database seeding for a fresh local database.
- FastAPI's interactive API docs at `/docs`.

### Frontend workspaces

The frontend has actual page modules for Mission Control, Relationships, Accounts, Intelligence, Reports and Settings. The existing design system is split into reusable component CSS and page CSS. The page modules call the backend for several real operations, including listing/detail retrieval, lead creation/stage updates, activity logging, account creation/code updates, opportunity creation, task creation, settings updates and imports.

### LinkedIn capture API foundation

`backend/app/routes/extension.py` contains:

- `GET /api/extension/status`
- `POST /api/extension/leads`
- `POST /api/extension/companies`

The POST endpoints accept a supplied contact/company payload, perform basic duplicate checks and create CRM records. This is a backend receiving point only; it does not itself read LinkedIn pages or send anything to LinkedIn.

## 5. What is incomplete, mocked or not present

| Area | Current state | What remains |
|---|---|---|
| Nova Copilot | Template-based deterministic Python strings | Real LLM provider integration, prompt/context design, safe output handling, error/fallback handling and tests |
| Mission Control | Real lead stage counts are queried, but reference minimums and several KPIs are hardcoded | Calculate all metrics from date-scoped tasks, activities, leads, opportunities and goals |
| Reports | Revenue goal fields come from `Goal`; funnel, engagement, regions, services, trends and several recommendations are fixed arrays/values | Build calculations from stored records and clearly represent unavailable data |
| Nova Intelligence | Signal rows are queried, but radar/recommendations/market stats include hardcoded company IDs, names, scores and copy | Rank existing accounts from real signals/activity/opportunity data; add a legitimate signal ingestion source if required |
| Natural-language intelligence search | Keyword/branch rules, not an LLM search engine | Structured filters first; optional LLM query interpretation second; return traceable matching records |
| LinkedIn browser extension | No extension source was included | Chrome Manifest V3 extension, popup/content script, explicit user-triggered capture, preview, dedupe and authenticated API call |
| LinkedIn messaging/inbox | Not implemented | Do not imply send/read access. Determine permitted official API capabilities and product scope before implementation |
| Google Sheets | Endpoint returns a fixed “ready” response and sample counts | OAuth, permission handling, actual import/export/sync, conflict handling and tests |
| Email/calendar | Suggested actions exist in the UI/templates | Actual integrations and explicit user authorization are absent |
| Suggested Nova actions | Some actions only show a toast saying that the action was triggered | Implement each action or label it as unavailable/coming later; do not report fake success |
| Authentication | No login, session, token validation or authorization dependency was found | Authentication, per-user access control and ownership/tenant scoping before remote deployment |
| Database migrations | Alembic setup exists without revisions; `create_all()` runs during app import | Versioned migrations and a controlled startup/deployment migration step |
| Production configuration | Local SQLite defaults and permissive settings | Production-safe secrets, CORS, database, logging, backup and deployment configuration |

### Specific hardcoded-data findings

- `backend/app/routes/dashboard.py` sets fixed values for follow-ups, new replies, calls, proposals, action-item counts and the morning brief. It also applies `max(actual_count, reference_value)` to several pipeline cards, so displayed counts can be much higher than the real database counts.
- `backend/app/services/report_calculator.py` contains fixed pipeline funnel counts, LinkedIn/email engagement statistics, region revenue, service win rates, monthly trend values, outreach summary values and recommendations.
- `backend/app/services/intelligence_engine.py` contains a fixed five-account opportunity radar, three fixed recommendations and fixed market statistics.
- `NovaService` returns handcrafted strings; it does not call Gemini or another AI provider. `GEMINI_API_KEY` is currently unused.
- The report route defaults to a May 2025 date range, while the dashboard seed/content has other hardcoded date language. Review and standardize date semantics and timezone handling.
- Seed data includes sample VFX companies and invented contact/activity/opportunity context. Keep this clearly marked as development/demo data and never treat it as live LinkedIn research.

### Suggested-action mismatch

In `frontend/js/components/nova-copilot.js`, the actions returned by Nova are rendered as buttons whose click handler calls `Toast.show(..., 'info')`. They do not send LinkedIn messages, open mail, create calendar events, export PDFs or execute the named workflow. The UI should only advertise an action as available when it actually performs that action.

## 6. Risks to address before real user data or remote deployment

### Critical: no authentication or authorization

No authentication/authorization layer was found on the API routes. The app currently behaves like a single local workspace. Do not expose it to a public network or put real client/contact data into a hosted instance until access control and ownership scoping are implemented.

### High: permissive CORS and extension endpoints

`main.py` configures `allow_origins=["*"]` with credentials enabled. Replace this with an explicit development/production origin allowlist. The extension capture endpoints currently have no API token or user authorization; protect them before accepting data from a real browser extension.

### High: unsafe display of dynamic text

The frontend frequently builds HTML with template strings. In `nova-copilot.js`, response content/title are inserted into `innerHTML`; a `safeContent` variable is created but is not used to render the body. Review every API-derived/user-controlled string for HTML escaping or safe DOM insertion to prevent stored/reflected DOM XSS.

### High: secrets and credentials

`.env.example` contains a fixed default `SECRET_KEY` value. Treat it as a placeholder, replace with a generated secret in each environment, and do not commit a real `.env`. The current code does not appear to use this key for authentication yet.

### Medium: import validation and record linking

- CSV uploads have no visible size limit or robust file/header validation.
- Lead import can silently link an unrecognized company to the first company in the database (or use company ID 1). This can corrupt CRM relationships. Prefer a row-level error or a deliberate create-company option.
- Numeric/date conversions need row-level validation and transaction rollback behavior.
- The browser import helper should inspect HTTP status and display structured import errors.

### Medium: schema and runtime maintenance

- `Base.metadata.create_all(bind=engine)` is executed at module import in `main.py`.
- Alembic has no migration revisions.
- Multiple uses of `datetime.utcnow()` trigger deprecation warnings; move to timezone-aware UTC timestamps consistently.
- `config.py` uses class-based Pydantic settings config, which emits a Pydantic v2 deprecation warning.
- The archive includes `__pycache__`, `.pyc` files and `.pytest_cache`; add a proper `.gitignore` and do not track generated caches or local database files that contain real data.

## 7. Verification performed

The following checks were run against the uploaded extracted project:

- `python -m pytest -q`: **8 passed**.
- Repeated the same tests against a new, isolated SQLite database: **8 passed**; the application successfully seeded the sample dataset.
- `node --check` on all frontend JavaScript files: **passed**.
- GET smoke checks across health, root, dashboard, leads, companies, activities, opportunities, tasks, goals, intelligence, intelligence signals/search, reports and report subroutes, settings, global search, extension status and CSV exports: **all returned HTTP 200**.
- Representative Nova chat actions for relationship, account and mission-control contexts: **HTTP 200**, but the content is generated by fixed templates.
- Basic create/update/delete smoke flow for company and lead, plus activity/task/opportunity creation: **HTTP 200**.

**Not tested:** a full browser session/visual regression, real Google OAuth, real Gemini calls, a real Chrome extension, a real LinkedIn account, email/calendar integrations, production deployment, multi-user permissions or security penetration tests.

Passing the current tests means the existing API skeleton is internally reachable; it does not prove that the business metrics are correct or that external integrations work.

## 8. Recommended order of work

1. **Protect the baseline:** initialize Git, add `.gitignore`, preserve a backup of the supplied SQLite DB, create isolated test fixtures and record the current working state.
2. **Fix correctness and trust:** replace hardcoded dashboard/report/intelligence numbers with database-backed calculations; define KPI/date/timezone rules; prevent sample data from appearing as live data.
3. **Complete core CRM workflows:** ensure forms, filters, detail views, edit/delete flows, task completion and activity history are reliable and have loading/empty/error states.
4. **Make Nova real:** introduce a provider adapter, use the selected model only when configured, pass only relevant CRM context, and make outputs factual, reviewable and safe. The environment currently hints at Gemini but does not establish a final provider choice.
5. **Build the LinkedIn capture extension:** add a separate extension folder and authenticated, explicit capture flow. Treat send-message/inbox automation as a separate scope requiring verified permitted APIs; do not simulate it.
6. **Connect other integrations:** Google Sheets, email and calendar only after the user/account model and OAuth/security design are ready.
7. **Production hardening:** authentication, authorization, tenant/owner scoping, CORS allowlist, secret management, upload limits, XSS protection, audit logging, backups and deployment checks.
8. **Regression QA:** run API tests, frontend browser tests and end-to-end workflows against a clean test database.

## 9. Important implementation rule

Do not replace the existing design or stack simply because a new framework is fashionable. The current vanilla-JS + FastAPI structure is serviceable for this application. Make targeted improvements, preserve existing routes where practical, add migrations for schema changes, and verify each workflow end-to-end before marking it complete.
