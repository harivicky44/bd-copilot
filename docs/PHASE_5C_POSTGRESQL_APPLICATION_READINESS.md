# Phase 5C — PostgreSQL Application Compatibility & CI Verification

**Status:** implementation and local verification complete. Remote GitHub Actions
has not yet run this commit.

**Date:** 2026-11-29.

**Alembic head:** `0016` (no new migration was required).

**Scope:** application-level PostgreSQL compatibility, test isolation,
concurrency verification, concrete compatibility fixes and CI separation. No
new product feature was introduced.

---

## 1. PostgreSQL test architecture

The backend suite now supports two explicit test backends:

| Trigger | Backend | Database |
| --- | --- | --- |
| `BD_COPILOT_TEST_DATABASE_URL` unset | SQLite | New temporary database under the test temp directory |
| `BD_COPILOT_TEST_DATABASE_URL` set | PostgreSQL | Dedicated disposable database named with `test` |

Implementation in `tests/conftest.py`:

- The URL is parsed and validated before any test module imports the app.
- Only PostgreSQL URLs are accepted for the PostgreSQL path.
- The database name must contain `test`; otherwise the run stops before
  modifying anything.
- Remote hosts are refused unless
  `BD_COPILOT_TEST_ALLOW_REMOTE_DATABASE=1` is explicitly set.
- The isolated `public` schema is dropped and recreated at the start of the run.
  No database itself is dropped, and unrelated databases are never touched.
- The complete Alembic chain is applied with `alembic upgrade head`.
- `Base.metadata.create_all()` is not used.
- `DATABASE_URL`, `ENVIRONMENT=test`, the credential-encryption key ring,
  temporary outbox and mock LinkedIn settings are set before the app import.
- The process-wide engine is disposed at session end and temporary non-database
  files are removed.

The migration compatibility suite continues to use a separate URL:
`BD_COPILOT_POSTGRES_TEST_URL`. CI uses different databases for migration tests
and application tests so the migration suite cannot reset the app suite's
database.

A `database_backend` session fixture exposes the selected backend. PostgreSQL-only
concurrency tests use a `postgresql_database` fixture and are explicitly skipped
on SQLite with a reason.

---

## 2. Application modules verified against PostgreSQL

The complete backend suite ran against PostgreSQL 16.2:

- **Authentication:** login/logout, password verification, session creation,
  rotation, expiry/revocation, CSRF and login throttling.
- **Team tenancy:** workspace creation/selection/archive, memberships, role
  changes, suspension/removal, invitations, acceptance and ownership transfer.
- **CRM:** companies, leads, duplicate handling, archive/restore, opportunities,
  stage transitions, outcomes, tasks, activities, notes/signals, provenance and
  optimistic concurrency.
- **Analytics/reporting:** dashboard, goals, date periods, currency handling,
  reports, CSV export, pagination, filtering and search.
- **Nova/AI:** provider configuration, encrypted credentials, usage reservations,
  settlement, budget enforcement, context policy, audit events, uncertain usage
  and concurrent reservations. All providers are mocked.
- **LinkedIn:** OIDC transaction persistence, connection isolation, token
  encryption, publishing authorization lifecycle, metadata-only publication
  history, idempotency and permission checks. All LinkedIn responses are mocked.
- **Phase 5B foundations:** configuration, readiness, security headers, trusted
  hosts/proxies, CORS, log redaction, SQLite pragmas and migration checks.

---

## 3. Compatibility defects discovered and fixed

### 3.1 Test-only SQLite assumption

`tests/test_phase_4b_linkedin.py` inspected `linkedin_connections` with
`PRAGMA table_info(...)`. That is SQLite syntax and failed on PostgreSQL.

**Fix:** use SQLAlchemy's dialect-neutral `inspect(engine).get_columns(...)`.
The assertion remains the same: profile name/email/picture fields are not
persisted.

No application query in that area needed changing.

### 3.2 Concurrent ownership transfer race

`POST /api/workspaces/{id}/transfer-ownership` read the workspace Owner and both
memberships before updating them. Two concurrent transfers could both pass the
owner check and leave two `Owner` memberships with a mismatched
`workspaces.owner_user_id`.

**Fix in `backend/app/routes/workspaces.py`:**

- lock the workspace row with `SELECT ... FOR UPDATE`;
- refresh the workspace and the acting membership after acquiring the lock;
- re-check that the caller is still the Owner;
- lock and refresh the target membership;
- then update the target, demote the previous Owner and update
  `workspaces.owner_user_id` in one transaction.

PostgreSQL serializes the transfer; the second request sees the new Owner and is
rejected. SQLite ignores `FOR UPDATE`, but its single-writer transaction behavior
keeps the existing sequential behavior. No schema migration was required.

### 3.3 No other application defects found

The full suite passed against PostgreSQL after the test fix and ownership lock.
No additional SQL dialect rewrites, ORM replacements or speculative abstractions
were introduced.

Application query review found:

- search and filters already use `ilike` where case-insensitive matching is
  intended;
- AI reservation writes already use `BEGIN IMMEDIATE` only on SQLite and lock the
  workspace row on other databases;
- reservation settlement and release use `with_for_update()` and idempotency
  checks;
- invitation acceptance uses an atomic conditional `UPDATE ... WHERE
  accepted_at IS NULL` with rowcount checking;
- no unguarded SQLite-specific date, JSON, `PRAGMA`, `INSERT OR` or
  `GROUP_CONCAT` expressions remain in application code.

---

## 4. Dialect-specific behavior covered

Added `tests/test_phase5c_dialect.py`, which runs on both backends:

- Boolean persistence and `IS FALSE` / `IS TRUE` comparisons.
- `NULL` semantics for nullable ownership columns.
- Date/time persistence and inclusive/exclusive range comparisons.
- Unique constraints and partial unique indexes (shared vs individual goals).
- Foreign-key enforcement and transaction rollback.
- Savepoint (`begin_nested`) rollback without losing outer work.
- Integer sequence allocation and text/JSON round-tripping.
- ORM optimistic version conflicts (`StaleDataError`).

PostgreSQL migration tests additionally cover Boolean column types, partial index
predicates, foreign-key names, sequence backfill and clean/downgrade migration
paths.

---

## 5. Concurrency verification

Added PostgreSQL-only tests in
`tests/test_phase5c_postgres_concurrency.py`:

| Scenario | Result |
| --- | --- |
| Two versioned company updates with the same expected version | Exactly one `200`, one `409 version_conflict`; final version `2` |
| Two inserts of the same shared goal key | Exactly one row; one `IntegrityError` |
| Two redemptions of one invitation token | Exactly one active membership; one request rejected |
| Two concurrent ownership transfers to different members | Exactly one Owner membership; one success; previous Owner becomes Admin |
| Two settlements of one AI reservation | Exactly one usage record; reservation settled once |

The existing `test_concurrent_reservations_cannot_exceed_limit` also ran against
PostgreSQL: two concurrent reservations with a strict budget produced one
reservation and one `402` budget rejection.

These tests were repeated three times locally without failure.

SQLite is not used for these concurrency assertions because it is a
single-writer database and does not provide PostgreSQL row-lock semantics. The
same application behavior is covered sequentially on SQLite.

---

## 6. CI

`.github/workflows/ci.yml` now has independent database-backend jobs:

1. **Backend tests and migrations** — full suite on isolated SQLite.
2. **PostgreSQL migration compatibility** — PostgreSQL 16 service,
   `BD_COPILOT_POSTGRES_TEST_URL`, migration/constraint suite.
3. **PostgreSQL application suite** — PostgreSQL 16 service,
   `BD_COPILOT_TEST_DATABASE_URL`, complete backend suite. The migration-only
   module skips in this job because its URL is not configured.
4. **JavaScript syntax** — unchanged.
5. **Playwright browser regression** — unchanged, still needs backend and
   JavaScript jobs.

Each PostgreSQL job starts its own disposable service and waits for
`pg_isready`. No connection URL or secret beyond the disposable CI test password
is printed by the test harness.

**Remote status:** not run yet in this session. Local execution is reported
below; remote success must be confirmed from GitHub Actions after pushing.

---

## 7. Verification matrix

| Capability | SQLite local | PostgreSQL local | Remote GitHub Actions |
| --- | --- | --- | --- |
| Complete backend suite | **441 passed, 11 skipped** | **446 passed, 6 skipped** | Not yet run |
| PostgreSQL migration/constraint suite | N/A (SQLite equivalent below) | **6 passed** | Not yet run |
| SQLite migration suite | **6 passed** | **6 passed** (isolated SQLite temp DBs) | Not yet run |
| Concurrency suite | 5 skipped (PostgreSQL-only) | **5 passed** (three repeat runs) | Not yet run |
| Dialect behavior suite | **7 passed** | **7 passed** | Not yet run |
| Playwright browser suite | **87 passed** (frontend unchanged) | N/A | Not yet run |
| Python compile check | Passed | Passed | Not yet run |
| Frontend JavaScript syntax | Passed (Node 22.23.5) | N/A | Not yet run |

Skipped tests:

- SQLite run: 5 PostgreSQL-only concurrency tests + 6 PostgreSQL migration tests
  (no PostgreSQL URL configured).
- PostgreSQL application run: 6 PostgreSQL migration tests (`POSTGRES_TEST_URL`
  not configured for the app-suite job).

No application test was silently skipped merely because PostgreSQL was the
backend.

---

## 8. How to run locally

SQLite:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

PostgreSQL application suite:

```powershell
$env:BD_COPILOT_TEST_DATABASE_URL="postgresql+psycopg://user:password@127.0.0.1:5432/bd_copilot_test"
.\.venv\Scripts\python.exe -m pytest -q
```

PostgreSQL migration compatibility suite:

```powershell
$env:BD_COPILOT_POSTGRES_TEST_URL="postgresql+psycopg://user:password@127.0.0.1:5432/bd_copilot_migration_test"
.\.venv\Scripts\python.exe -m pytest -q tests/test_postgres_compatibility.py
```

The database name must contain `test`; remote databases require the explicit
opt-in variable documented in section 1.

---

## 9. Files changed

- `tests/conftest.py` — dual SQLite/PostgreSQL test backend, guarded schema
  reset, migrations, fixtures.
- `tests/test_phase_5c_dialect.py` — cross-database behavior tests.
- `tests/test_phase5c_postgres_concurrency.py` — PostgreSQL concurrency tests.
- `tests/test_phase_4b_linkedin.py` — dialect-neutral column inspection.
- `backend/app/routes/workspaces.py` — ownership-transfer serialization.
- `.github/workflows/ci.yml` — separate PostgreSQL migration and application
  jobs.
- `docs/PHASE_5C_POSTGRESQL_APPLICATION_READINESS.md` — this document.

No migration revision was added.

---

## 10. Known limitations

- The complete suite now passes against local PostgreSQL 16.2, but GitHub
  Actions has not yet executed the new jobs.
- Concurrency tests intentionally run only on PostgreSQL; SQLite is single-writer
  and the tests are skipped with an explicit reason.
- External AI and LinkedIn calls remain mocked. No live provider or LinkedIn
  request was made.
- Hosting, backups/PITR, first-Owner bootstrap, registration, password reset,
  email delivery, retention automation and infrastructure provisioning remain
  out of scope for Phase 5C.
- SQLite remains a supported local/single-server backend, not a multi-worker
  production database.
- The original `bd_copilot.db` was not used as a test target. Its SHA-256 remains
  `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`.

---

## 11. Original database protection

The original database SHA-256 was checked after the SQLite and PostgreSQL runs:

`C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`

No test, migration or app startup used the original file as its target.
