# BD_Copilot — Verified Baseline

**Recorded:** 2026-11-26  
**Scope:** Verification and baseline protection only. No application behavior or UI was intentionally changed.
**Source of truth:** `bd_copilot.db` (local sample database), `backend/`, `frontend/`, `tests/`.

## 1. Environment

| Item | Value |
|---|---|
| OS | Windows (`win32`) |
| Python | 3.12.10 |
| Virtual environment | `.venv/` (local, git-ignored) |
| Dependencies | `requirements.txt` installed successfully; `pip check` reports no broken requirements |
| Node.js | Not installed globally; portable Node.js 26.13.1 used only for `node --check` |
| Git | Git 2.55.0 |

The Windows Store Python initially had no FastAPI/SQLAlchemy packages installed. The baseline
uses a local `.venv` so the host Python and the user's real database are untouched.

## 2. Protected baseline data

| Item | Value |
|---|---|
| Database | `bd_copilot.db` |
| Size | 126,976 bytes |
| SHA-256 | `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C` |
| SQLite integrity | `ok` |
| Backup | `backups/bd_copilot.baseline-2026-11-26.db` (same SHA-256, locally git-ignored) |

Record counts:

| Table | Rows |
|---|---:|
| users | 1 |
| companies | 8 |
| leads | 10 |
| activities | 7 |
| opportunities | 5 |
| tasks | 6 |
| goals | 5 |
| signals | 5 |
| settings | 5 |

There is no `alembic_version` table and there are no Alembic revision files. The application
currently calls `Base.metadata.create_all()` and seeds sample data during import in
`backend/app/main.py`.

> The included records are realistic-looking demo data, including invented contacts, emails,
> signals and opportunities. They must not be presented as live LinkedIn research or real CRM data.

## 3. Baseline checks performed

| Check | Command | Result |
|---|---|---|
| Backend tests | `.venv\Scripts\python.exe -m pytest -q` | **8 passed**, 73 warnings, 4.55 s |
| Real DB isolation | SHA-256 before/after tests | **Unchanged** |
| API smoke suite | TestClient against a separate temporary DB | **56 checks passed**, plus 4 targeted company/goal update checks |
| API contract snapshot | `scripts\record_api_contract.py` | **39 paths / 50 operations** written to `docs/openapi_baseline.json` |
| JavaScript syntax | `node --check` on all 14 frontend JS files | **Passed** |
| Static references | 26 `/static/...` references in `index.html` | **All files exist** |
| Python compile | `python -m compileall -q backend` | **Passed** |
| Dependency health | `python -m pip check` | **No broken requirements** |

The API smoke run covered health/docs, all read endpoints, company create/read/delete and
lead/task/activity/opportunity CRUD, settings writes, CSV import/export, extension capture and
duplicate handling, the Google Sheets stub, Nova chat/outreach/company/report endpoints, and 404
paths. A supplementary run verified company-code updates and goal-target updates.

## 4. Baseline safety additions

- Initialized Git and committed the unchanged application plus the files below.
- Added `.gitignore` for `.env`, virtual environments, Python caches, local databases, backups,
  generated exports, logs and editor/OS files.
- Replaced the sample `SECRET_KEY` in `.env.example` with an explicit placeholder and generation
  instruction.
- Added `tests/conftest.py`, which points `DATABASE_URL` at a fresh temporary SQLite database
  before the app is imported. Test runs cannot write to `bd_copilot.db`.
- Added `pytest.ini` (`testpaths`, `pythonpath`, `-ra`).
- Added `scripts/record_api_contract.py` and `docs/openapi_baseline.json`.
- Added setup and verification commands to `README.md`.

## 5. Verified limitations (not fixed in this baseline)

These are confirmed in the current code and remain unsafe or untrustworthy until addressed.

### Data correctness

- `routes/dashboard.py` still uses `max(actual_count, reference_value)`, a hard-coded
  `prospects_pool = 112`, fixed action-item counts, fixed mission KPIs and a fixed morning brief.
- `services/report_calculator.py` still returns fixed pipeline, engagement, region, service,
  trend, outreach and recommendation data. The `period` value is echoed but does not filter data.
- `services/intelligence_engine.py` still returns a fixed five-account radar, fixed
  recommendations, fixed market statistics and a fixed summary. The radar is labelled "Live Ranked".
- Several page templates still hard-code KPIs instead of rendering the API response:
  Mission Control goals, Relationship AI summary and filter counts, Accounts fit matrix and
  "Updated 2h ago", Reports insight copy, and Nova Copilot panel cards.
- `NovaService` is deterministic template code, not a live LLM integration. Some templates
  contain fixed names, events and metrics.
- Reports use the fixed period `May 1 – May 31, 2025`; dashboard/report period controls do not
  perform date-scoped calculation.
- Seed data is not visibly marked as sample/demo data in the UI.
- `datetime.utcnow()` is used throughout, producing 73 deprecation warnings and naive timestamps.

### Security and access control

- There is no authentication or authorization. Do not expose this server or put real CRM data in it.
- CORS is `allow_origins=["*"]` with credentials enabled.
- Extension capture endpoints are unauthenticated and labelled "active".
- Multiple frontend templates interpolate API/user/database text into `innerHTML` without escaping,
  including search results, activity descriptions, account/company fields, error messages, toasts,
  and Nova responses. `nova-copilot.js` computes `safeContent` but does not use it.
- `SECRET_KEY` is not currently used by an auth layer.

### Misleading statuses and non-functional actions

- Nova suggested-action buttons only show a toast saying the action was "triggered".
- "Scan New Signals" shows a fake success message ("14 new signals parsed").
- Reports LinkedIn/email drill-down links only show a toast; the detailed drawer repeats fixed values.
- Settings integrations claim PostgreSQL "Connected", Google Sheets "API Ready" and extension
  "Endpoints Active". Only a local SQLite database exists; Google Sheets is a stub returning fixed
  counts; no browser extension is present.
- Saving Business Goals only updates goal id 3 (monthly revenue) while showing a success toast for
  all four fields. Target Markets, Services, Pipeline Stages and Nova preferences are read-only.
- Notification badge/modal content and several "last activity" timestamps are fixed demo values.

### Imports and contracts

- Lead CSV import falls back to the first company (or company id 1) when no company matches instead
  of returning a row error or creating/linking explicitly.
- CSV uploads have no file-size/type/header validation and commit partial rows; invalid numeric
  values can raise an unhandled 500.
- The frontend import helper does not check HTTP status and can show a success toast for a failed
  import.
- Several routes lack explicit response models; stage/status values and scores are not constrained
  by enums/ranges.
- No Alembic revisions exist; schema evolution still relies on `create_all()`.
- Data is single-workspace only; no owner/tenant scoping.

## 6. Safe next step

Phase 1 of `OPENCODE_IMPLEMENTATION_ROADMAP.md`: replace fabricated dashboard, report and
intelligence values with queries over CRM records, define date/timezone semantics, and add tests
with known records for empty data, date boundaries and stage changes. Do not build the LinkedIn
extension or enable external integrations until authentication and result provenance exist.

## 7. Reproducing this baseline

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q
.\.venv\Scripts\python.exe scripts\record_api_contract.py
Get-ChildItem frontend\js -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }
```

Expected: 8 passing tests; the checked-in API snapshot reports 39 paths / 50 operations; no real
database file is modified by the tests.
