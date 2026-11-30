# Slice 1F — Repeatable Testing and Foundation Verification

This document describes the permanent browser test harness, its fixtures, commands, and troubleshooting. The final results are recorded in `docs/SLICE_1F_VERIFICATION.md`.

## Prerequisites

- Windows, Linux or macOS.
- Python 3.10+ with the project virtual environment.
- Node.js 20+ and npm. The harness is pinned to `@playwright/test` 1.65.1.
- A local Chrome/Chromium installation is provided by Playwright. The harness uses Playwright's bundled Chromium by default.
- No browser extension, LinkedIn session, production database, SMTP account, AI provider key, or LinkedIn developer approval is required.

## Install

From the repository root:

```powershell
# Python application and regression dependencies
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Browser-test dependencies only (not runtime dependencies)
cd e2e
npm ci
npm run test:install
```

`npm ci` is required for reproducible installs; `package-lock.json` is committed. `npm run test:install` installs the pinned Playwright Chromium revision.

## Run browser tests

The Playwright config starts the FastAPI application itself. Do not start a separate server on the configured port.

```powershell
cd e2e

# Headless, default
npm test

# Headed
npm run test:headed

# Interactive debugger
npm run test:debug -- tests/auth.spec.js

# HTML report from the last run
npm run report
```

If the virtual environment is not activated:

```powershell
$env:BD_E2E_PYTHON = (Resolve-Path '..\.venv\Scripts\python.exe').Path
npm test
```

Environment overrides:

| Variable | Default | Purpose |
|---|---|---|
| `BD_E2E_PORT` | `8137` | Local FastAPI test port |
| `BD_E2E_PYTHON` | `python` | Python executable used by `webServer` and the DB helper |
| `BD_E2E_RUN_DIR` | generated under OS temp | Runtime database/outbox directory |
| `BD_E2E_SCREENSHOT_DIR` | `docs/screenshots/slice-1f` | Local screenshot output; not committed |
| `CI` | unset | Enables one retry and `forbidOnly` |

## Database and fixtures

`e2e/scripts/serve.py`:

1. Creates a unique temporary run directory under the OS temp directory.
2. Sets `DATABASE_URL` to a temporary SQLite database, `ENVIRONMENT=test`, local-only cookies, a test-only secret, a test-only invitation outbox, and a high login throttle for the suite.
3. Runs the real Alembic migrations (`upgrade head`) before importing the application.
4. Creates deterministic users, workspaces, memberships and CRM records from `e2e/scripts/fixtures.py`.
5. Starts Uvicorn on the configured port.
6. Writes `runtime.json` with the temporary database, outbox and server PID.
7. The Playwright global teardown terminates the server process and removes the temporary run directory.

The original `bd_copilot.db` is never referenced. The application's development seed is skipped because deterministic fixture users already exist.

Fixtures:

| User | Password | Alpha role | Other workspaces |
|---|---|---|---|
| `owner@e2e.test` | `E2E!Passw0rd2026` | Owner | Beta Admin, Empty Owner |
| `admin@e2e.test` | `E2E!Passw0rd2026` | Admin | — |
| `manager@e2e.test` | `E2E!Passw0rd2026` | Manager | — |
| `member@e2e.test` | `E2E!Passw0rd2026` | Member | — |
| `viewer@e2e.test` | `E2E!Passw0rd2026` | Viewer | — |
| `beta-owner@e2e.test` | `E2E!Passw0rd2026` | — | Beta Owner, Transfer Studio Owner |
| `beta-member@e2e.test` | `E2E!Passw0rd2026` | — | Beta Member, Transfer Studio Member |
| `beta-viewer@e2e.test` | `E2E!Passw0rd2026` | — | Beta Viewer |
| `existing-invitee@e2e.test` | `E2E!Passw0rd2026` | — | Beta Viewer |
| `inactive@e2e.test` | `E2E!Passw0rd2026` | Inactive member | — |

These credentials are disposable test values and must never be reused for a real environment.

Workspaces:

- `1F Alpha Studio` — populated CRM, five primary role users, plus `temp-manage@e2e.test` and `remove-me@e2e.test` for destructive tests.
- `1F Beta Studio` — independent CRM data and separate members.
- `1F Empty Studio` — intentionally empty workspace for empty-state checks.
- `1F Transfer Studio` — disposable ownership-transfer fixture.

`e2e/scripts/db_tool.py` is a test-only helper used to expire sessions and invitations against the disposable database. It is not exposed through the application.

## Test suites

| File | Coverage |
|---|---|
| `tests/auth.spec.js` | Login, invalid/inactive users, logout, cookies/storage, CSRF, rotation, expiry/recovery |
| `tests/workspace-team.spec.js` | Two-workspace isolation, switching, unauthorized selection, creation/archive, role/suspend/remove, actual ownership transfer, audit |
| `tests/invitations.spec.js` | New/existing acceptance, URL token cleanup, mismatch, revoked, expired, resend, concurrent redemption, duplicate creation |
| `tests/roles.spec.js` | All five role experiences, viewer read-only actions, member record ownership, manager/admin permissions |
| `tests/crm.spec.js` | Mission Control, Relationships, Accounts, activities, tasks, opportunities, reports, intelligence, settings, goals, search/filter, empty states |
| `tests/nova.spec.js` | Draft flow, untrusted model HTML escaping, no provider/LinkedIn claims |
| `tests/security-errors.spec.js` | 500/network/timeout handling, loading state, injection, 400/401/403/404/409/422/410, duplicate submissions, CSV scope |
| `tests/api-contract.spec.js` | Frontend-facing endpoint paths, methods, schemas, CSRF, mutations, imports/exports |

Backend regression tests remain separate:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## Test isolation and cleanup

- Each run gets a unique database and outbox.
- `dev_outbox/` for the run is inside the temporary directory, not the repository.
- Invitation tokens are read by tests only from that temporary outbox.
- Playwright trace is disabled; tests do not log tokens or passwords.
- The global teardown removes the temporary directory. If a run is forcibly interrupted, remove `%TEMP%\bd_copilot_e2e` manually.
- Test reports are generated under `e2e/playwright-report/` and are ignored by Git.

## Optional test report

```powershell
cd e2e
npm test
npm run report
```

The HTML report contains test names, errors and failure screenshots. It does not contain browser traces or invitation tokens because trace capture is disabled and tests never log those values.

## Troubleshooting

- **`webServer` fails to start**: confirm Python dependencies are installed and `BD_E2E_PYTHON` points at the project virtual environment. Use a free `BD_E2E_PORT`.
- **Browser executable missing**: run `npm run test:install` again from `e2e/`.
- **Port already in use**: set `$env:BD_E2E_PORT = "8138"` and rerun.
- **Windows temp database not removed**: ensure no test server process is still running. The teardown attempts to terminate the recorded PID; if interrupted, remove `%TEMP%\bd_copilot_e2e` manually.
- **Login throttle in a custom test run**: the harness raises `LOGIN_THROTTLE_ATTEMPTS` for test runs only; do not change production configuration to accommodate tests.
- **Time-sensitive behavior**: use `e2e/scripts/db_tool.py` against the current run directory instead of editing the product database.

## Known limitations

- Browser tests use a single worker for deterministic shared fixtures. Parallel workspaces are not exercised concurrently.
- No CI workflow is committed; the npm scripts are CI-ready.
- No visual pixel-diff regression suite is included.
- Invitation delivery remains development-only (`dev_outbox/`); real SMTP is not implemented.
- Nova remains deterministic template generation; no AI provider or LinkedIn integration is configured.
- Chrome/Chromium is installed through Playwright; a system browser is not required.
