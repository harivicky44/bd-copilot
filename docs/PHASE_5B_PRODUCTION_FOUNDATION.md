# Phase 5B — Production Foundation

**Status:** Implemented and verified locally against SQLite and a disposable
PostgreSQL 16.2 server. CI now includes a PostgreSQL 16 service job.

**Alembic head at Phase 5B completion:** `0016`. Later phases add revisions;
the current head is documented in the latest phase document and must be verified
with `alembic heads` before deployment.

**Scope:** PostgreSQL support, production runtime/configuration, request
security, health/readiness probes, structured logging, CI and documentation.
This phase does **not** add hosting, first-user bootstrap, registration,
password reset, email, MFA/SSO, workspace deletion, backups, object storage, new
AI providers or live AI/LinkedIn calls.

---

## 1. Database support

| Database | Intended use | Enforcement |
| --- | --- | --- |
| PostgreSQL | Production, multiple workers | Supported via `DATABASE_URL`; pinned `psycopg[binary]==3.3.9` |
| SQLite | Local development, tests, controlled single-server deployment | WAL + foreign keys + busy timeout; production requires `ALLOW_SQLITE_PRODUCTION=true` and `WEB_CONCURRENCY=1` |

Both databases use the same Alembic chain. `Base.metadata.create_all()` is not
used by the application or tests. The application refuses to start when the
database is missing required tables or is not at Alembic revision `0016`.

### PostgreSQL portability fixes

- **Driver:** added and pinned `psycopg` 3 instead of relying on an absent
  `psycopg2`. `postgres://` and `postgresql://` URLs are normalized to
  `postgresql+psycopg://` in application settings and in `alembic/env.py`.
- **`0002` table rebuilds:** `recreate="always"` is now SQLite-only. PostgreSQL
  uses direct `ALTER TABLE` operations, avoiding table rebuilds that can break
  foreign-key dependencies.
- **`0002` goal rebuild:** named foreign keys are used for the rebuilt goals
  table, and PostgreSQL sequences are advanced past preserved legacy IDs after
  backfill. Without this, the next insert could reuse an explicit legacy ID.
- **`0006` partial indexes:** both `sqlite_where` and `postgresql_where` are
  declared for the shared/individual goal-key unique indexes.
- **`0013` boolean backfill:** the policy update binds a real boolean instead of
  the SQLite-only literal `1`, which PostgreSQL rejects for `BOOLEAN`.
- **`0002` settings scoping:** the legacy global `ix_settings_key` index is
  removed before the workspace-scoped unique constraint is added.

### Connection behavior

- PostgreSQL sessions are pooled with configurable size, overflow, timeout,
  recycle and connect timeout. `pool_pre_ping` detects dead connections.
- SQLite connections enable `PRAGMA foreign_keys=ON`, `busy_timeout`, WAL (file
  databases) and `synchronous=NORMAL`.
- The process-wide engine is disposed during application shutdown.
- Alembic uses `NullPool` and applies the same connect timeouts, so migrations
  do not hold application pool connections.

### Migration compatibility strategy

The complete `0001 → 0016` chain was executed on a clean PostgreSQL database,
with legacy-style data inserted at `0001`, and the `0002 → 0016` upgrade was
also executed with existing CRM records. Downgrade to `0001` and re-upgrade to
`0016` succeeded.

Because **no supported PostgreSQL deployment existed before this phase**,
dialect defects in historical migrations were corrected in place instead of
adding a repair migration for a schema that was never production-supported. An
experimental PostgreSQL database created before this phase must be backed up and
rebuilt, or manually reconciled/stamped only after schema verification. It must
not be silently assumed to be at `0016`.

---

## 2. Production runtime and configuration

`run.py` remains the localhost-only development launcher and now refuses to run
when `ENVIRONMENT=production`. On first launch against the legacy demo
`bd_copilot.db`, it copies the file to `bd_copilot.dev.db`, stamps the copy at
`0001` and upgrades the copy to `0016`, leaving the original untouched. An
explicit `DATABASE_URL` always takes precedence. Production starts through
`run_production.py` (or an equivalent ASGI process manager):

```bash
python run_production.py
```

The production launcher:

- requires `ENVIRONMENT=production`;
- binds to `HOST`/`PORT`;
- uses `WEB_CONCURRENCY` workers;
- disables auto-reload, Uvicorn access logs, the Server header and Uvicorn's
  implicit proxy-header rewriting;
- keeps forwarded-header trust in application middleware, where the peer must
  match `TRUSTED_PROXY_IPS`.

### Production configuration gates

At import time, `ENVIRONMENT=production` requires:

- `SECRET_KEY` of at least 32 characters and not a documented sample value;
- `SESSION_COOKIE_SECURE=true`;
- explicit `TRUSTED_HOSTS`, with no wildcard and no
  `localhost`/`127.0.0.1`/`::1`/`testserver`;
- HTTPS `CORS_ORIGINS` only;
- PostgreSQL, or SQLite with `ALLOW_SQLITE_PRODUCTION=true` and
  `WEB_CONCURRENCY=1`.

Demo seeding runs only in `development`, `local` and `test`; production startup
never creates demo users or CRM records.

### SQLite production

```dotenv
DATABASE_URL="sqlite:///./bd_copilot.db"
ENVIRONMENT="production"
ALLOW_SQLITE_PRODUCTION=true
WEB_CONCURRENCY=1
```

This remains a single-server option only. WAL and busy timeouts reduce lock
contention but do not provide multi-worker safety.

---

## 3. Request security

- **Trusted hosts:** Starlette `TrustedHostMiddleware` uses the explicit
  `TRUSTED_HOSTS` allowlist. The test client host `testserver` is present only in
  the development/test default.
- **Trusted proxies:** `ProxyHeaderGuardMiddleware` accepts
  `X-Forwarded-For`/`X-Forwarded-Proto` only when the direct peer matches
  `TRUSTED_PROXY_IPS` (IP or CIDR). The first valid forwarded address becomes
  the client address; only `http`/`https` forwarded schemes are accepted.
  Untrusted forwarded headers return `400` with a stable error code.
- **Origin guard:** unsafe requests (`POST`, `PUT`, `PATCH`, `DELETE`) with an
  `Origin` that is neither an allowed CORS origin nor the request's own origin
  return `403`, adding defense in depth alongside CSRF tokens.
- **CORS:** explicit origins, methods and headers only; credentials remain
  enabled. Wildcard origins are rejected.
- **Security headers:** `Content-Security-Policy`, `X-Content-Type-Options`,
  `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` and (over HTTPS or
  in production) HSTS.
- **CSP:** the current frontend uses inline event handlers and styles, so
  `script-src`/`style-src` allow `'unsafe-inline'` as a documented temporary
  measure. `'unsafe-eval'` is never allowed. Google Fonts origins are explicitly
  allowed because `frontend/css/global.css` imports them. Removing inline
  handlers/styles and adopting nonces is a separate frontend refactor.
- **Validation errors:** the custom handler no longer echoes submitted input
  values, avoiding password/token/prompt/CRM content reflection in 422 bodies.
- **Credential encryption errors:** the response is generic; internal exception
  text is not returned.

`X-Forwarded-Host`/`X-Forwarded-Port` are not used for routing or host trust.
The reverse proxy must preserve/validate the `Host` header consistently with
`TRUSTED_HOSTS`. RFC 7239 `Forwarded` is treated as a forwarded-header signal
but the supported contract is `X-Forwarded-For`/`X-Forwarded-Proto`.

---

## 4. Health and readiness

- `GET /health` — liveness only. Returns `200` with the historical
  `{"status": "healthy", ...}` shape and `Cache-Control: no-store`.
- `GET /ready` — readiness. Returns `200` only when:
  - a bounded `SELECT 1` succeeds;
  - `alembic_version` equals `0016`;
  - credential encryption is configured when required.

  Otherwise it returns `503` with a safe `status`, `checks` and
  `required_encryption` payload. It does not call an AI provider or LinkedIn.

Production readiness requires the `AI_CREDENTIAL_ENCRYPTION_KEYS` key ring by
default. Local development may opt in with `READINESS_REQUIRE_ENCRYPTION=true`.
Failure responses contain stable state codes, never exception messages,
connection strings or credentials.

---

## 5. Structured logging and redaction

- `LOG_FORMAT=json` emits one JSON object per record; `plain` remains the local
  default.
- Request logs are written under the `bd_copilot` logger with a generated
  request ID, method, path, status code and duration. The ID is returned in the
  `X-Request-ID` response header.
- Query strings, bodies, headers, cookies, prompts, provider responses and CRM
  content are not logged by the request middleware.
- `redact_for_log()` provides conservative key-based redaction for future
  diagnostic records (passwords, tokens, authorization, cookies, credentials,
  API keys, prompt/content/body, email/phone/profile, CRM/LinkedIn/OAuth keys).
- Unhandled exceptions log only the exception type, never the message.
- Uvicorn access logging is disabled by the production launcher.

Log aggregation, retention and external alerting are deployment concerns and
are not implemented in this phase.

---

## 6. CI

`.github/workflows/ci.yml` retains the existing backend, JavaScript and
Playwright jobs and adds a PostgreSQL 16 service job that:

1. installs the pinned requirements;
2. compiles the backend;
3. runs `tests/test_postgres_compatibility.py` against the disposable service.

The PostgreSQL tests are skipped automatically when
`BD_COPILOT_POSTGRES_TEST_URL` is absent, so the normal SQLite backend job is
unaffected. The PostgreSQL job covers clean installation, a legacy-style data
upgrade, the `0013` boolean backfill, partial indexes, foreign keys,
transaction rollback, downgrade/re-upgrade, engine pooling and `/ready` checks.

---

## 7. Configuration reference (Phase 5B additions)

| Variable | Default | Purpose |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | `development`, `local`, `test` or `production` |
| `DATABASE_URL` | `sqlite:///./bd_copilot.db` | SQLite or PostgreSQL URL |
| `DATABASE_POOL_SIZE` | `5` | PostgreSQL pool size |
| `DATABASE_MAX_OVERFLOW` | `10` | PostgreSQL pool overflow |
| `DATABASE_POOL_TIMEOUT_SECONDS` | `30` | Pool checkout timeout |
| `DATABASE_POOL_RECYCLE_SECONDS` | `1800` | Recycle idle connections |
| `DATABASE_CONNECT_TIMEOUT_SECONDS` | `10` | PostgreSQL connect timeout |
| `SQLITE_WAL_ENABLED` | `true` | WAL for file SQLite databases |
| `SQLITE_BUSY_TIMEOUT_MS` | `5000` | SQLite busy timeout |
| `ALLOW_SQLITE_PRODUCTION` | `false` | Explicit single-server SQLite opt-in |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | Production bind address |
| `WEB_CONCURRENCY` | `1` | Uvicorn worker count |
| `TRUSTED_HOSTS` | `localhost,127.0.0.1,testserver` | Host allowlist |
| `TRUSTED_PROXY_IPS` | empty | Proxy peers allowed to send forwarded headers |
| `SECURITY_HEADERS_ENABLED` | `true` | Enable response security headers |
| `HSTS_ENABLED` | `true` | HSTS over HTTPS/production |
| `HSTS_MAX_AGE_SECONDS` | `31536000` | HSTS max-age |
| `CSP_POLICY` | built-in policy | Optional CSP override; empty disables |
| `PERMISSIONS_POLICY` | built-in policy | Optional Permissions-Policy override |
| `REFERRER_POLICY` | `strict-origin-when-cross-origin` | Referrer policy |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `LOG_FORMAT` | `plain` | `plain` or `json` |
| `READINESS_REQUIRE_ENCRYPTION` | `false` | Require key ring outside production |

`LINKEDIN_SHARE_PRODUCT_ENABLED` and
`LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID` remain `false`. No LinkedIn or AI
provider call was enabled or made in this phase.

---

## 8. Production migration runbook

1. Stop application traffic; take a verified database backup.
2. For the original SQLite demo database, **never migrate `bd_copilot.db` in
   place**. Copy it, point `DATABASE_URL` at the copy and migrate the copy.
3. Apply migrations:

   ```bash
   alembic -c backend/alembic.ini upgrade head
   ```

4. Confirm `alembic_version` is `0016`.
5. Start `run_production.py` with the production environment variables.
6. Probe `/ready`; it must return `200` before the instance receives traffic.
7. For rollback, restore the backup or run a verified Alembic downgrade with
   the application stopped. Do not downgrade a database containing data that
   violates the older constraints.

For PostgreSQL, keep the maintenance window and connection pool sized for the
migration. For SQLite, stop all writers and keep a copy before changing the
schema.

---

## 9. Verification performed

Verified on 2026-11-28:

| Check | Result |
| --- | --- |
| Full backend pytest suite (isolated SQLite) | **434 passed, 6 skipped** (PostgreSQL-only tests skipped without a URL) |
| PostgreSQL migration/portability suite | **6 passed** against a disposable PostgreSQL 16.2 server |
| SQLite migration suite | **6 passed** |
| Backend/runner compile check | `python -m compileall -q backend run.py run_production.py tests` — passed |
| Frontend JavaScript syntax | all `frontend/js/**/*.js` passed `node --check` with Node 22 |
| Playwright browser regression | **89 passed** |
| Original `bd_copilot.db` SHA-256 | `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C` (unchanged) |

The PostgreSQL checks covered a clean `0001 → 0016` chain, a legacy-data
upgrade at `0001`, the `0013` boolean backfill with an existing policy row,
partial-index uniqueness, foreign-key enforcement, transaction rollback,
`0001` downgrade followed by re-upgrade, pooled engine connectivity and
readiness against PostgreSQL.

One browser regression exposed a pre-existing optimistic-concurrency race in
the opportunity detail UI when a slower detail response arrived after an
outcome modal was opened. The UI now keeps the newest known version for the same
record and fetches the latest detail before opening the outcome form. This is a
small correctness fix, not a UI redesign.

---

## 10. Known limitations and follow-ups

- **CSP:** inline handlers/styles remain, so `'unsafe-inline'` is required until
  the frontend is refactored to external handlers and nonces/hashes.
- **No infrastructure:** this phase does not provision a database, TLS
  certificate, reverse proxy, hosting, backup, object storage or monitoring.
- **No identity bootstrap:** first-user bootstrap, public registration, email
  verification delivery, password reset delivery, MFA/SSO and workspace deletion
  remain out of scope.
- **PostgreSQL-only application coverage:** CI proves the migration chain,
  engine options, constraints, transaction behavior and readiness query on
  PostgreSQL. The complete application test suite still runs on SQLite; a full
  PostgreSQL app-suite run is a recommended hardening step.
- **Proxy contract:** only `X-Forwarded-For` and `X-Forwarded-Proto` affect the
  request; the proxy must preserve `Host`. RFC 7239 `Forwarded` is not used for
  client/scheme rewriting.
- **Readiness:** production requires the credential encryption key ring;
  deployments that intentionally run CRM-only without integrations must change
  that policy deliberately, not silently.
- **External approvals:** no LinkedIn product approval or live AI credentials
  are implied. Enabling those still requires the documented manual activation
  and verification steps from earlier phases.
