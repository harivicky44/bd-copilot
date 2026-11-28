# Phase 5A - Whole-Product Production Readiness Audit

**Status:** audit only. No production fixes, schema changes, provider calls,
LinkedIn calls, infrastructure changes, or Phase 5B work were performed.

**Date:** 2026-11-28.

**Repository baseline:** `672fdeb` (`docs: record phase 4e linkedin
readiness`).

**Alembic head:** `0016` (confirmed with `alembic heads`; nothing was applied to
the original database).

**Original database:** unchanged SHA-256
`C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`.

## 1. Executive summary

BD_Copilot has a substantial, coherent CRM application: workspace tenancy,
role enforcement, invited team membership, CRM lifecycle and provenance,
calculated reporting, Nova provider abstraction, encrypted provider
credentials, atomic AI budget reservations, CRM-context consent/redaction, and
a deliberately fail-closed LinkedIn OIDC/publishing integration. The current
backend suite passes **400 tests** and the browser suite passes **87 tests** in
this audit.

The application is **not production-ready as a hosted multi-user product**
yet. The most important blockers are operational rather than missing CRM
screens:

1. A fresh production installation has no supported way to create its first
   user, first workspace, or first administrator.
2. Production invitation delivery is intentionally unavailable; there is no
   SMTP/transactional-email provider. A team cannot be onboarded through the
   product.
3. There is no password reset, password change, email verification, global
   session revocation, or account-administration flow. The `UserToken` table
   exists but is unused.
4. There is no automated production backup, restore drill, or
   point-in-time-recovery procedure. The only backup is a local baseline file,
   and the documented migration path is manual.
5. The PostgreSQL path claimed by the README is not deployable as-is: no
   PostgreSQL driver is declared and several migrations contain
   SQLite-specific assumptions.
6. Production deployment, proxy, security-header, readiness, logging, and
   monitoring configuration is absent.

Nova and LinkedIn are thoughtfully constrained, but live provider behavior is
unverified. LinkedIn publishing remains disabled by default and requires an
external Developer Portal configuration plus an independently verified
`sub` -> Person ID mapping.

**Overall verdict:** suitable for controlled local/single-server evaluation
with synthetic data. Not yet suitable for real customer CRM data, multi-worker
hosting, or a production team onboarding flow.

## 2. Current architecture assessment

| Area | Actual implementation | Assessment |
|---|---|---|
| Backend | FastAPI monolithic application in `backend/app/main.py` | Clear structure; suitable starting point |
| Frontend | Vanilla HTML/CSS/JavaScript served by FastAPI `StaticFiles` | Functional; no build pipeline/asset fingerprinting |
| Database | SQLAlchemy 2.x, Alembic, SQLite default, `DATABASE_URL` configurable | SQLite is the only tested/deployable path today |
| Authentication | Opaque server-side sessions; Argon2id hashes; CSRF header/cookie | Solid core for local-password auth |
| Tenancy | Workspace + membership records; role permission catalog; scoped queries | Strong code-level isolation and tests |
| CRM | Leads, companies, activities, opportunities, tasks, goals, signals, provenance | Substantial and tested |
| Analytics | Calculated reports/analytics with period and timezone handling | Functional; query strategy does not scale indefinitely |
| Nova | Provider registry for Gemini, OpenAI and Anthropic; no fallback | Good provider-neutral boundary |
| AI safety | Encrypted credentials, reservations/budgets, context policy, redaction | Strong design; live catalog/pricing unverified |
| LinkedIn | OIDC own-member connection; separate publishing authorization; flags off | Security-conscious; live capability unverified |
| Background work | None | Missing for email, cleanup and operational reconciliation |
| CI | Backend tests, migration tests, JS syntax, Playwright | Good regression base; no PG/security/deployment checks |
| Deployment | `run.py` local Uvicorn only; no container/systemd/ASGI config | Not production-grade |

### Verified by automated tests

- Tenancy and cross-workspace access tests.
- Role and permission tests, including suspended members and ownership rules.
- CRM CRUD, lifecycle, archive/restore, duplicate and provenance tests.
- AI provider, context, budget, rotation and privacy tests.
- LinkedIn OIDC and publishing tests with mocked provider responses.
- Browser tests for the application's principal workflows.

### Not verified

- Any live AI provider request.
- Any live LinkedIn request, connection, token, profile or publication.
- PostgreSQL install, migration, query or worker behavior.
- Real SMTP/email delivery.
- Production reverse proxy, TLS, DNS, firewall, process supervisor, backup
  service or monitoring.
- Load/performance behavior on realistic large workspaces.

## 3. Deployment readiness

### D-01 - No production server/deployment configuration

- **Severity:** High. **Blocks production:** Yes.
- **Evidence:** `run.py:9` runs Uvicorn on `127.0.0.1:8000` with
  `reload=False`; the default is one local process. There is no Dockerfile,
  Procfile, systemd unit, container manifest, worker configuration, reverse
  proxy configuration or documented production ASGI command.
- **Affected:** `run.py`, `run.bat`, repository root, `README.md`.
- **Why it matters:** the only documented launch path is a developer
  convenience script. It does not define processes, workers, TLS, proxy trust,
  restart policy, log routing or resource limits.
- **Remediation:** define a provider-neutral production entrypoint and process
  supervisor; document TLS termination, forwarded headers, allowed hosts,
  worker count and restart behavior.
- **Blocks release:** Yes, until a deployment baseline exists.

### D-02 - No global security headers or CSP

- **Severity:** High. **Blocks production:** Yes for an internet-facing
  deployment until reviewed.
- **Evidence:** the only application middleware is CORS (`backend/app/main.py`
  around lines 237-243). No middleware or response layer sets
  `Content-Security-Policy`, `X-Frame-Options`/`frame-ancestors`,
  `X-Content-Type-Options`, `Strict-Transport-Security`, a global
  `Referrer-Policy`, or Permissions-Policy. Only LinkedIn responses set a
  `Referrer-Policy` (`backend/app/routes/linkedin_integrations.py:212-215`).
- **Affected:** `backend/app/main.py`, `frontend/index.html`.
- **Why it matters:** the app uses inline styles and inline event handlers,
  but still needs clickjacking, MIME-sniffing and transport protections.
  Embedding the UI or an XSS regression would have fewer browser safeguards.
- **Remediation:** add headers at the reverse proxy or application layer;
  decide a CSP that is compatible with the current inline UI or plan a
  nonce/handler migration.
- **Blocks release:** Frame/MIME/HSTS protections should be in place before
  public exposure.

### D-03 - No TrustedHost or documented proxy-header policy

- **Severity:** High. **Blocks production:** Yes for a proxied deployment
  until configured and tested.
- **Evidence:** `backend/app/main.py` adds CORS but not
  `TrustedHostMiddleware`; `run.py` has no `proxy_headers` or
  `forwarded_allow_ips` settings. `backend/app/auth/throttle.py:1-5`
  explicitly documents a per-process throttle keyed by
  `request.client.host`.
- **Affected:** `backend/app/main.py`, `run.py`, `backend/app/auth/throttle.py`,
  `backend/app/auth/dependencies.py`.
- **Why it matters:** without trusted proxy configuration, every request can
  appear to originate from the proxy address, turning per-IP login throttling
  into a global lockout or making it ineffective. Audit IP addresses also
  become misleading. Host header validation is absent.
- **Remediation:** configure the proxy to overwrite forwarded headers, set
  Uvicorn/ASGI trusted proxy addresses, add an explicit trusted-host allowlist,
  and test client IP attribution.
- **Blocks release:** Yes behind a reverse proxy.

### D-04 - Health endpoint is static; no readiness check

- **Severity:** High. **Blocks production:** Yes for reliable operations.
- **Evidence:** `backend/app/main.py:299-304` returns
  `{"status": "healthy", "app": ..., "version": ...}` without querying the
  database, checking migrations, checking credential encryption, checking
  provider policy or checking queue/background state. The current app exposes
  no `/ready` route (measured: `has_ready=False`).
- **Affected:** `backend/app/main.py`.
- **Why it matters:** an orchestrator will keep a process in rotation when the
  database is unavailable or the key ring is broken. The health signal cannot
  distinguish liveness from readiness.
- **Remediation:** add `/health/live` and `/health/ready`, a bounded DB
  `SELECT 1`, migration-head assertion, and safe encryption/key-ring status.
  Keep provider checks out of readiness unless provider availability is a
  product requirement.
- **Blocks release:** Yes for managed hosting.

### D-05 - `ENVIRONMENT` defaults to development and seeds realistic demo data

- **Severity:** High. **Blocks production:** Yes if deployment defaults are
  used.
- **Evidence:** `backend/app/config.py:10` defaults `ENVIRONMENT="development"`.
  `backend/app/main.py:193-197` seeds development/test/local environments.
  `backend/app/services/seed_data.py` inserts a demo workspace and
  realistic-looking contacts, emails and phone numbers, marked with
  demonstration provenance and `is_demo=True`, but still present in the
  database.
- **Affected:** `backend/app/config.py`, `backend/app/main.py`,
  `backend/app/services/seed_data.py`.
- **Why it matters:** a production deployment that forgets
  `ENVIRONMENT=production` starts with demo users/data and insecure cookie
  defaults. The config validator only requires secure cookies when the
  environment is literally `production`.
- **Remediation:** fail startup unless `ENVIRONMENT` is explicitly set in
  non-local deployments; never seed on startup outside test; add a startup
  banner/check that rejects demo data in a production workspace.
- **Blocks release:** Yes until the production environment contract is
  enforced.

### D-06 - Sensitive API responses are mostly cacheable

- **Severity:** Medium. **Blocks production:** No, but should be fixed before
  shared-device or proxy use.
- **Evidence:** `Cache-Control: no-store` is set on auth/LinkedIn endpoints and
  the AI stream/draft endpoints, but not on CRM GETs, reports, dashboard,
  intelligence, workspace/member/audit reads, or CSV exports. The CSV routes
  return `Response(..., media_type="text/csv")` with only a static
  `Content-Disposition` (`backend/app/routes/import_export.py:164-167`,
  `189-192`, `323-326`).
- **Affected:** `backend/app/main.py`, `backend/app/routes/*.py`.
- **Why it matters:** authenticated CRM data and exports can be retained by
  browser or intermediary caches and can remain in a shared browser profile.
- **Remediation:** add a response policy for authenticated API data
  (`Cache-Control: no-store` or at least `private, no-store`), especially
  exports, profile/session reads and AI/LinkedIn material.
- **Blocks release:** No, but a privacy hardening item.

### D-07 - Static assets have no build fingerprint or cache policy

- **Severity:** Medium. **Blocks production:** No.
- **Evidence:** `backend/app/main.py` mounts `StaticFiles(directory=frontend)`
  and `frontend/index.html` references unversioned `/static/css/...` and
  `/static/js/...` paths. There is no bundler, minifier, hashed asset name or
  explicit `Cache-Control` policy.
- **Affected:** `backend/app/main.py`, `frontend/index.html`, and the
  `frontend/` static asset tree.
- **Why it matters:** cache revalidation may be inefficient; a deploy can
  leave HTML and JS versions mismatched if an intermediary caches `index.html`
  or a browser holds old scripts.
- **Remediation:** version asset URLs or add build hashes; set a short
  no-cache policy for `index.html` and a long immutable policy for hashed
  assets; optionally compress at the proxy.
- **Blocks release:** No.

### D-08 - Public API documentation and default FastAPI surface

- **Severity:** Medium. **Blocks production:** No, but should be decided.
- **Evidence:** `FastAPI(...)` is created without `docs_url=None`,
  `redoc_url=None` or `openapi_url=None`; the current app exposes `/docs`
  (measured `has_docs=True`).
- **Affected:** `backend/app/main.py`.
- **Why it matters:** API shape and schema names are exposed to unauthenticated
  visitors. This is not a data breach, but it expands attack surface and is
  usually unnecessary for a private SaaS UI.
- **Remediation:** disable docs in production or protect them behind an
  operator-only control; document the decision.
- **Blocks release:** No.

### D-09 - No application-level graceful shutdown/lifespan management

- **Severity:** Low. **Blocks production:** No.
- **Evidence:** `backend/app/main.py` has no `lifespan` context and no global
  resource disposal. Uvicorn supplies its own signal handling, and most HTTP
  clients are per-request.
- **Affected:** `backend/app/main.py`.
- **Why it matters:** current resources are mostly request-scoped, so risk is
  limited; future background workers/caches would need explicit lifecycle
  management.
- **Remediation:** introduce a lifespan boundary when adding any shared
  resource, worker or provider client.
- **Blocks release:** No.

### D-10 - Frontend assumes root-path hosting

- **Severity:** Medium. **Blocks production:** Conditional on deployment path.
- **Evidence:** `frontend/index.html` uses absolute `/static/...` URLs;
  `frontend/js/api.js` uses `const API_BASE = '/api'`; the FastAPI root serves
  `index.html`.
- **Affected:** `frontend/index.html`, `frontend/js/api.js`,
  `backend/app/main.py`.
- **Why it matters:** hosting under `/app` or another reverse-proxy prefix
  requires rewrites and is not supported by the current asset/API paths.
- **Remediation:** decide on root hosting or add a documented base-path
  strategy.
- **Blocks release:** No if hosted at the domain root.

### D-11 - Reverse-proxy/TLS assumptions are only partly enforced

- **Severity:** High. **Blocks production:** Yes until configured.
- **Evidence:** `SESSION_COOKIE_SECURE` is validated when
  `ENVIRONMENT=production`, but there is no HTTPS redirect, HSTS, proxy-scheme
  validation or documented TLS termination. CORS origins are explicit but are
  not validated as HTTPS (only `*` is rejected).
- **Affected:** `backend/app/config.py`, `backend/app/main.py`, `run.py`.
- **Why it matters:** a misconfigured proxy or an operator setting the wrong
  environment can produce insecure cookies or broken redirects. The app cannot
  itself prove that a request arrived over TLS.
- **Remediation:** require HTTPS at the proxy, set HSTS there, validate
  production origins, and document proxy requirements.
- **Blocks release:** Yes for public exposure.

## 4. Database and recovery assessment

### DB-01 - No production backup, restore or PITR procedure

- **Severity:** Critical. **Blocks production:** Yes.
- **Evidence:** the repository has one local baseline backup
  (`backups/bd_copilot.baseline-2026-11-26.db`) and manual migration/copy
  instructions in `docs/MIGRATION_SLICE_1A.md`. There is no scheduled backup
  script, retention policy, restore drill, checksum verification, encryption,
  off-host storage or point-in-time recovery plan. `backups/` is git-ignored.
- **Affected:** `backups/`, `docs/MIGRATION_SLICE_1A.md`, deployment layer.
- **Why it matters:** CRM data, audit history, encrypted credentials and
  LinkedIn grants have no tested recovery path. A failed migration or disk
  incident can cause irreversible loss.
- **Remediation:** select a managed database backup/PITR capability or an
  automated encrypted snapshot process; define RPO/RTO; test a full restore to
  a clean environment; document credentials/key-ring recovery.
- **Blocks release:** Yes.

### DB-02 - The claimed PostgreSQL path is not deployable as-is

- **Severity:** High. **Blocks production:** Yes if PostgreSQL is selected.
- **Evidence:**
  - `.env.example:32-34` advertises `postgresql://...`, and
    `README.md:136` says "PostgreSQL ready via DATABASE_URL".
  - `requirements.txt` and `backend/requirements.txt` declare no
    `psycopg`, `psycopg2`, `asyncpg` or `pg8000` driver.
  - `backend/app/database.py` supplies no PostgreSQL-specific driver or pool
    configuration.
  - `backend/alembic/versions/0013_ai_usage_enforcement_evaluation.py:48-51`
    executes `UPDATE ... hard_limit_enabled = 1`; PostgreSQL boolean columns do
    not accept the integer literal `1`.
  - `backend/alembic/versions/0006_measurable_goals.py:64-71` and
    `backend/app/models/models.py:779-789` use only `sqlite_where` for unique
    partial indexes. On PostgreSQL the predicate is not emitted, so the
    shared-goal index becomes an unconditional unique constraint and the
    owner-specific index is not partial.
  - `backend/alembic/versions/0002...py:647-655` uses
    `batch_alter_table(..., recreate="always")` for tenancy migration; this is
    SQLite-oriented and has not been validated on PostgreSQL.
- **Affected:** `requirements.txt`, `backend/requirements.txt`,
  `backend/app/database.py`, Alembic revisions `0002`, `0006`, `0013`.
- **Why it matters:** a PostgreSQL deployment would fail before or during
  migration, or create wrong uniqueness constraints. The documented database
  choice is therefore unsafe.
- **Remediation:** choose a database target, add the correct driver and pool
  settings, rewrite/guard SQLite-specific migration operations, use
  `postgresql_where` or application-level constraints, run a real PostgreSQL
  migration and test suite, and update the README.
- **Blocks release:** Yes for PostgreSQL; not if a documented single-server
  SQLite deployment is chosen.

### DB-03 - SQLite is not safe for the multi-worker deployment we would want

- **Severity:** High. **Blocks production:** Yes for multi-worker use.
- **Evidence:** `backend/app/database.py` uses only
  `check_same_thread=False` and a SQLite foreign-key pragma. It does not enable
  WAL mode, `busy_timeout`, connection pooling safeguards or a single-writer
  discipline. `backend/app/services/ai_usage_service.py:718-766` explicitly
  uses `BEGIN IMMEDIATE` on SQLite; other writes and session `last_seen`
  updates compete for the same file lock.
- **Affected:** `backend/app/database.py`, `backend/app/auth/dependencies.py`,
  `backend/app/services/ai_usage_service.py`.
- **Why it matters:** concurrent users/workers can hit database-locked errors,
  and SQLite does not provide the durability, PITR or horizontal scaling
  expected from a production CRM.
- **Remediation:** use managed PostgreSQL for production. If a temporary
  single-server SQLite deployment is accepted, document one worker,
  WAL/busy-timeout settings, file-level backups and a migration date.
- **Blocks release:** Yes for multiple workers.

### DB-04 - No production pool, timeout or pre-ping configuration

- **Severity:** High. **Blocks production:** Conditional on PostgreSQL use.
- **Evidence:** `backend/app/database.py` calls `create_engine` with only
  `connect_args`, `echo=False` and no `pool_pre_ping`, `pool_size`,
  `max_overflow`, `pool_recycle`, connection timeout or statement timeout.
- **Affected:** `backend/app/database.py`.
- **Why it matters:** stale connections after a database failover, connection
  exhaustion and unbounded query time can turn a transient incident into a
  prolonged outage.
- **Remediation:** define pool/timeouts via environment settings for the
  selected database; test failover/reconnect behavior.
- **Blocks release:** Yes for managed PostgreSQL.

### DB-05 - No data-retention or deletion lifecycle

- **Severity:** High. **Blocks production:** Yes for real customer/PII data
  without an explicit policy.
- **Evidence:** workspace archive sets `is_active=False` and `deleted_at` but
  explicitly does not delete CRM data (`backend/app/routes/workspaces.py:247-280`).
  There is no workspace hard-delete, user deletion/deactivation API, CRM purge,
  AI-usage retention job, LinkedIn-token purge after workspace archive, audit
  retention job or complete account-data export. Sessions, invitations,
  OAuth transactions and publication metadata accumulate indefinitely.
- **Affected:** `backend/app/routes/workspaces.py`, `backend/app/routes/auth.py`,
  `backend/app/models/models.py`, deployment/operations layer.
- **Why it matters:** dormant workspaces retain PII and encrypted LinkedIn/AI
  credentials indefinitely. A deletion request cannot be fulfilled through
  supported product operations.
- **Remediation:** define retention periods by data class, implement authorized
  workspace/user purge and export, purge archived-workspace tokens, and add
  scheduled cleanup jobs.
- **Blocks release:** Yes for a privacy-sensitive hosted product; a documented
  single-tenant pilot could be handled manually.

### DB-06 - Startup does not assert the Alembic revision

- **Severity:** Medium. **Blocks production:** No, but weakens migration
  safety.
- **Evidence:** `backend/app/main.py:43-190` checks required tables and
  columns but never queries the `alembic_version` value. `backend/app/cli.py`
  similarly checks `alembic_version` table existence and a few columns, not the
  head revision.
- **Affected:** `backend/app/main.py`, `backend/app/cli.py`.
- **Why it matters:** a partially migrated or unexpectedly ahead database can
  pass the structural guard and serve data against an unverified schema.
- **Remediation:** compare `alembic_version.version_num` with the expected
  head during deployment/startup; fail closed with a clear operator message.
- **Blocks release:** No; recommended before migrations become routine.

### DB-07 - Migration tests cover SQLite, but not the selected production DB

- **Severity:** Medium. **Blocks production:** Conditional on PostgreSQL.
- **Evidence:** `tests/test_migrations.py` creates fresh and legacy SQLite
  databases, verifies head `0016`, foreign keys, uniqueness, and downgrade to
  `0001`. There is no PostgreSQL service or migration test in CI.
- **Affected:** `tests/test_migrations.py`, `.github/workflows/ci.yml`.
- **Why it matters:** the migration suite is meaningful for SQLite but cannot
  detect the PostgreSQL issues noted in DB-02.
- **Remediation:** add a PostgreSQL CI job and fresh/upgrade/downgrade checks
  once a database target is chosen.
- **Blocks release:** Yes for PostgreSQL.

### DB-08 - Migration 0002 performs destructive table rebuilds

- **Severity:** Medium. **Blocks production:** No with backups and a tested
  migration; high risk without them.
- **Evidence:** `backend/alembic/versions/0002...py:556-601` creates
  `goals_new`, copies rows, drops `goals`, renames the copy, and
  `_finalize_tenant_tables` uses `recreate="always"`.
- **Affected:** `backend/alembic/versions/0002...py`.
- **Why it matters:** migration failure or a missing backup can lose or
  corrupt data; DDL behavior differs across databases.
- **Remediation:** test the full upgrade on a production-like copy, retain the
  pre-migration backup, and review the rebuild for PostgreSQL.
- **Blocks release:** No with a verified backup; yes without one.

### DB-09 - Integrity checks are test-time, not operational

- **Severity:** Low. **Blocks production:** No.
- **Evidence:** the original database was checked read-only in this audit:
  `PRAGMA integrity_check=ok`, `PRAGMA foreign_key_check=[]`, 9 legacy tables,
  no `alembic_version` table. No production integrity-check command or
  schedule is documented.
- **Affected:** deployment/operations layer.
- **Why it matters:** storage corruption may go undetected until an incident.
- **Remediation:** run provider-native integrity checks/backup verification
  and document the procedure.
- **Blocks release:** No.

## 5. Authentication and SaaS security assessment

### AUTH-01 - No fresh-production bootstrap path

- **Severity:** Critical. **Blocks production:** Yes.
- **Evidence:**
  - `backend/app/main.py:193-197` seeds only in development/test/local.
  - `backend/app/routes/auth.py:40-141` exposes only login, `/me`, logout and
    session rotation; there is no registration/signup.
  - `backend/app/routes/workspaces.py:176-217` requires an authenticated
    session to create a workspace.
  - `backend/app/cli.py:42-113` only sets a password for an already-existing
    user and refuses to overwrite one.
  - `backend/app/services/invitation_service.py:58-65` refuses invitation
    delivery outside development/test/local.
- **Affected:** auth routes, workspace routes, CLI, startup seeding, invitation
  service.
- **Why it matters:** a clean production deployment has no supported path to
  create the first user, first workspace or first Owner. Reaching for the
  development seeder would insert demo data and realistic-looking demo PII.
- **Remediation:** add a deliberate, documented, one-time bootstrap mechanism:
  a CLI/one-shot admin creation command and a first-workspace flow, with
  explicit password policy and audit; or make the product provision-only via a
  controlled operator workflow.
- **Blocks release:** Yes.

### AUTH-02 - Production invitations/email delivery are unavailable

- **Severity:** Critical. **Blocks production:** Yes for team use.
- **Evidence:** `backend/app/services/invitation_service.py:58-65` raises
  `503` when `DEV_ENVIRONMENTS` does not include the environment.
  `backend/app/services/dev_outbox.py` writes raw invitation tokens to a local
  JSONL outbox only in development/test/local. There is no SMTP/provider
  dependency or send service.
  `tests/test_team_lifecycle.py:744-757` explicitly verifies the production
  `503`.
- **Affected:** `backend/app/services/invitation_service.py`,
  `backend/app/services/dev_outbox.py`, `backend/app/routes/invitations.py`,
  dependencies.
- **Why it matters:** an Owner cannot invite an Admin, Manager, Member or
  Viewer in production. The team model is structurally complete but
  operationally unonboardable.
- **Remediation:** implement transactional email delivery with signed links,
  retry/outbox semantics, bounce handling, template/branding, rate limits,
  audit and a non-token-leaking log policy; test with a sandbox provider.
- **Blocks release:** Yes.

### AUTH-03 - No password recovery, password change, email verification or account administration

- **Severity:** Critical. **Blocks production:** Yes for a self-service
  product.
- **Evidence:** `UserToken` exists (`backend/app/models/models.py:242-268`) but
  no route or service uses it. `User.email_verified_at` exists
  (`models.py:40`) but invitation-created accounts set it to `None`
  (`invitation_service.py:360`) and no verification route sets it. The auth
  router has no password-reset, verify-email, change-password or
  deactivate-account operation. `cli.py:67-70` refuses to overwrite an
  existing password, so an operator cannot recover a forgotten password with
  the documented CLI.
- **Affected:** `models.py`, `routes/auth.py`, `routes/workspaces.py`,
  `cli.py`, `services/invitation_service.py`.
- **Why it matters:** users who forget/need to rotate a password are locked
  out; a compromised session cannot be globally revoked; a changed email is
  not verified; administrators cannot deactivate a user account through the
  product.
- **Remediation:** implement expiring single-use reset/verification tokens,
  authenticated password change, session revocation/list, admin user
  activation/deactivation, and email change verification; audit all events
  without token values.
- **Blocks release:** Yes for hosted users.

### AUTH-04 - Owner/membership integrity race

- **Severity:** High. **Blocks production:** No, but should be fixed before
  team administration is used.
- **Evidence:** `WorkspaceMembership` has a unique `(workspace_id, user_id)`
  constraint but no uniqueness/partial constraint for the `Owner` role
  (`backend/app/models/models.py:113-148`). `transfer_ownership`
  (`backend/app/routes/workspaces.py:405-452`) reads the current owner,
  promotes a target and demotes the caller without a row lock, optimistic
  version or conditional update.
- **Affected:** `backend/app/models/models.py`,
  `backend/app/routes/workspaces.py`.
- **Why it matters:** two concurrent ownership transfers (or a transfer racing
  with a role change) can leave two members with the Owner role or a
  `workspace.owner_user_id` inconsistent with the Owner membership. There is
  no database invariant preventing multiple Owners.
- **Remediation:** serialize ownership changes on the workspace row, use a
  conditional update/version, and add a database/app-level single-Owner
  invariant with a repair check.
- **Blocks release:** No, but a high-priority correctness/security fix.

### AUTH-05 - Login throttling is process-local; no shared rate limiting

- **Severity:** High. **Blocks production:** Yes for multi-worker/abuse
  protection.
- **Evidence:** `backend/app/auth/throttle.py:1-5` explicitly says the
  per-IP throttle is in-process and not a substitute for a shared store.
  Account lockout is durable in the user row, but the per-IP throttle resets on
  restart and is separate per worker. No rate limit is applied to AI, export,
  invitation acceptance or workspace creation.
- **Affected:** `backend/app/auth/throttle.py`, `backend/app/routes/*.py`.
- **Why it matters:** credential-stuffing throttling can be bypassed by
  scaling workers or restarting; expensive AI/export endpoints can be abused
  within budget/token limits.
- **Remediation:** use a shared limiter at the proxy or application tier with
  appropriate keys and limits; retain durable account lockout as a second
  control.
- **Blocks release:** Yes for public internet exposure.

### AUTH-06 - No authentication audit/monitoring

- **Severity:** High. **Blocks production:** No, but a serious operational gap.
- **Evidence:** `routes/auth.py` records no audit events for successful login,
  failed login, lockout, logout or session rotation. Audit events exist for
  workspace/member actions and some profile changes, but there is no
  authentication-abuse view.
- **Affected:** `backend/app/routes/auth.py`, `backend/app/services/audit_service.py`.
- **Why it matters:** operators cannot investigate credential stuffing,
  takeover attempts or suspicious session activity using the product's audit
  history.
- **Remediation:** emit safe auth audit events (email hash or user ID where
  appropriate, IP/UA, outcome, reason code), centralize them, and define
  alerting thresholds. Avoid storing passwords/tokens.
- **Blocks release:** No, but should be addressed with monitoring.

### AUTH-07 - No global session revocation or MFA

- **Severity:** High. **Blocks production:** Conditional on security policy.
- **Evidence:** `/api/auth/session/rotate` rotates the current session;
  `/api/auth/logout` revokes the current session. There is no "revoke all
  sessions", session list, admin revoke, MFA or step-up authentication.
- **Affected:** `backend/app/routes/auth.py`, `backend/app/models/models.py`,
  `frontend/js/pages/settings.js`.
- **Why it matters:** after credential compromise or employee offboarding, the
  operator cannot force all browser sessions out except by direct DB work.
- **Remediation:** add session inventory/revoke-all, admin revocation and MFA
  or SSO as product policy requires.
- **Blocks release:** No, but strongly recommended for real CRM data.

### AUTH-08 - Invitation concurrency and partial uniqueness

- **Severity:** Medium. **Blocks production:** No.
- **Evidence:** `create_invitation` checks for a pending invitation then
  inserts (`invitation_service.py:100-160`); there is no database partial
  unique constraint for `(workspace_id, email_normalized, pending)`. Resend and
  accept are separate operations; acceptance updates by invitation ID without
  re-checking the token hash (`invitation_service.py:383-401`).
- **Affected:** `backend/app/services/invitation_service.py`,
  `backend/app/models/models.py`.
- **Why it matters:** concurrent admin requests can create duplicate pending
  invitations; a concurrent resend/accept can produce confusing token
  invalidation even though redemption is atomic.
- **Remediation:** add a partial unique constraint or serialized transaction;
  make acceptance conditional on the token hash still matching.
- **Blocks release:** No.

### AUTH-09 - Email change does not reset verification state

- **Severity:** Medium. **Blocks production:** No, but relevant once email
  verification is implemented.
- **Evidence:** `routes/settings.py:update_profile` updates `email` without
  clearing `email_verified_at` or requiring a verification message. New
  invitation accounts start with `email_verified_at=None`
  (`invitation_service.py:360`); no verification route exists.
- **Affected:** `backend/app/routes/settings.py`, `models.py`, auth/invitation
  services.
- **Why it matters:** an email change is not proven and, once verification is
  enabled, a historically verified flag could remain attached to a new address.
- **Remediation:** invalidate verification on email change, require
  re-verification, and audit the change without storing the email value in
  clear text where policy forbids.
- **Blocks release:** No.

### AUTH-10 - Default 422 validation errors can echo submitted values

- **Severity:** Medium. **Blocks production:** No, but privacy review needed.
- **Evidence:** FastAPI's default validation handler is used; the app has no
  `RequestValidationError` handler. A local reproduction showed a validation
  error echoing `input` values, including submitted password-like strings.
  Sensitive request models include `LoginRequest.password`,
  `InvitationAcceptRequest.password` and `AIProviderUpdateRequest.api_key`
  (`backend/app/auth/schemas.py`, `backend/app/schemas/team.py`,
  `backend/app/schemas/ai.py`).
- **Affected:** `backend/app/main.py`, request schemas.
- **Why it matters:** malformed requests can reflect secrets in API responses,
  browser error handling or future request logs.
- **Remediation:** add a validation-error handler that removes `input`,
  `ctx` and sensitive values, or ensure sensitive fields cannot appear in
  validation errors.
- **Blocks release:** No, but should be fixed before public exposure.

### AUTH-11 - Profile email changes are not re-authenticated or verified

- **Severity:** Medium. **Blocks production:** No.
- **Evidence:** `PUT /api/settings/profile` accepts an email change with only
  the current session and CSRF; it does not request the current password or
  send verification.
- **Affected:** `backend/app/routes/settings.py`.
- **Why it matters:** a stolen session can change the account email without
  proof of the current credential, complicating recovery and support.
- **Remediation:** require current-password confirmation or step-up auth for
  email changes, and verify the new address.
- **Blocks release:** No.

### Authentication positives

- Opaque 256-bit-class session tokens are stored only as SHA-256 hashes; the
  raw session token is an HttpOnly cookie. The CSRF token is a separate
  double-submit value and is compared with `hmac.compare_digest`.
- Argon2id hashing is provided by `pwdlib`; dummy verification reduces
  login timing differences; lockout is durable.
- Unsafe methods require a CSRF header; tests cover missing CSRF.
- Session idle and absolute expiry are enforced; session rotation revokes the
  old token.
- Workspace scoping is enforced through `get_current_workspace`,
  `get_workspace_context`, `scoped_query` and scoped relationship validation.
- Role permissions are backend-enforced; browser tests cover Owner, Admin,
  Manager, Member and Viewer behavior.
- Invitation redemption is a single atomic conditional update.
- CRM records use optimistic version columns for the principal mutable models.
- The original database was not touched by tests; 400 backend tests and 87
  browser tests passed in this audit.

## 6. Nova AI production readiness

### AI-01 - Model catalog and pricing are static, unverified assumptions

- **Severity:** High. **Blocks production:** Yes for live AI operation until
  provider verification is completed.
- **Evidence:** provider model lists and prices are hardcoded in
  `backend/app/ai/adapters.py`, `backend/app/ai/openai_adapter.py`,
  `backend/app/ai/anthropic_adapter.py`, `backend/app/ai/pricing.py`,
  `backend/app/ai/openai_pricing.py` and `backend/app/ai/anthropic_pricing.py`.
  Catalog versions are dated 2026-11-27. There is no startup/CI check against a
  live provider model list, and no live provider call is made by any test.
- **Affected:** the six AI catalog/pricing modules.
- **Why it matters:** model IDs, context limits, capabilities and prices can
  change. A stale catalog can cause 404s, wrong context/output caps, incorrect
  budget reservations or misleading cost estimates.
- **Remediation:** assign catalog ownership and review cadence; add a
  non-production live canary for each provider; keep versioned price history;
  distinguish missing price data from zero cost (already done); document
  provider billing/retention assumptions.
- **Blocks release:** Yes for live provider deployment until the actual
  provider account, models and prices are verified.

### AI-02 - Provider verification is not required before generation

- **Severity:** Medium. **Blocks production:** No.
- **Evidence:** `resolve_selection` checks configured, enabled and
  workspace-allowed model, but not `verification_status`
  (`backend/app/services/ai_provider_service.py:955-1018`). A provider can be
  enabled and used while `verification_status` remains `configured_unverified`.
- **Affected:** `backend/app/services/ai_provider_service.py`,
  `backend/app/services/nova_provider_service.py`.
- **Why it matters:** a workspace can discover a bad credential only on its
  first real generation; the UI does show an unverified state, but the
  backend does not enforce a successful connection test.
- **Remediation:** decide whether generation requires a recent successful
  verification, or clearly document and retain the current "unverified but
  usable" policy. If required, enforce it server-side.
- **Blocks release:** No.

### AI-03 - Key rotation does not cover LinkedIn tokens

- **Severity:** Medium. **Blocks production:** No, but an operational risk.
- **Evidence:** `AI_CREDENTIAL_ENCRYPTION_KEYS` is shared by
  `backend/app/ai/credentials.py` for AI credentials and
  `backend/app/services/linkedin_connections.py` for OAuth grants. The
  re-encryption route (`backend/app/services/ai_provider_service.py:304-380`)
  only iterates `AIProviderCredential`; there is no LinkedIn re-encryption
  operation.
- **Affected:** `backend/app/ai/credentials.py`,
  `backend/app/services/linkedin_connections.py`,
  `backend/app/services/ai_provider_service.py`.
- **Why it matters:** retiring an old key after AI rotation can make LinkedIn
  tokens undecryptable; users must reconnect, and there is no documented
  procedure.
- **Remediation:** add a safe LinkedIn token re-encryption/rotation procedure,
  or keep retired keys until all LinkedIn connections are intentionally
  revoked.
- **Blocks release:** No.

### AI-04 - Stale reservations/uncertain usage require operator reconciliation

- **Severity:** Medium. **Blocks production:** No.
- **Evidence:** `expire_stale_reservations` runs opportunistically from
  `_reserve_exposure` and `usage_summary`
  (`backend/app/services/ai_usage_service.py:686-766, 1651-1653`). There is no
  background reaper and no API/UI to reconcile an `uncertain` reservation.
- **Affected:** `backend/app/services/ai_usage_service.py`,
  `backend/app/routes/ai_providers.py`.
- **Why it matters:** a quiet workspace can hold conservative reserved
  exposure until someone opens usage; operators cannot correct a known billing
  outcome.
- **Remediation:** add a scheduled cleanup/reconciliation job and an
  authorized, audited adjustment workflow.
- **Blocks release:** No.

### AI-05 - No external AI budget/alert monitoring

- **Severity:** Medium. **Blocks production:** No.
- **Evidence:** `AIUsageAlert` records and UI summaries exist
  (`ai_usage_service.py`, AI provider routes), but there is no email/webhook/
  monitoring integration and no alert delivery beyond the app.
- **Affected:** `backend/app/services/ai_usage_service.py`,
  `backend/app/routes/ai_providers.py`.
- **Why it matters:** budget anomalies are visible only after someone opens
  Settings; a runaway or compromised workspace may not be noticed.
- **Remediation:** export usage metrics and alerts to the monitoring stack;
  define thresholds and on-call ownership.
- **Blocks release:** No.

### AI-06 - No production prompt/response retention policy

- **Severity:** Medium. **Blocks production:** No, but privacy review
  required.
- **Evidence:** prompts are not intentionally persisted in usage records and
  the adapters request provider non-storage where supported; however provider
  retention/abuse monitoring is external, and there is no application-level
  retention policy for AI usage metadata or evaluation records.
- **Affected:** AI adapters, `ai_usage_service.py`,
  `ai_evaluation_service.py`, provider terms.
- **Why it matters:** "not stored by the app" is not the same as "not retained
  by the provider"; contracts and deletion terms need review.
- **Remediation:** document provider data-processing/retention terms per
  provider, restrict sensitive context by policy, and define retention for
  usage/evaluation records.
- **Blocks release:** No, but required for customer privacy commitments.

### AI positives

- Provider registry is strictly Gemini, OpenAI and Anthropic; no local/
  additional providers are registered.
- No automatic fallback: selection errors tell the user no fallback is
  performed.
- Members can only choose workspace-enabled models.
- Provider credentials are AES-256-GCM encrypted with workspace/provider AAD;
  plaintext is never returned.
- Several safeguards are enabled: provider verification, key validation, error
  normalization, no SDK retries, explicit timeouts and request-size caps.
- Atomic budget reservations, usage settlement, uncertain usage and pricing
  provenance exist and are tested.
- CRM context requires Owner/Admin approval, provider verification/model
  approval, model allowlists, default free-text exclusion, redaction and
  explicit unredacted confirmation.
- Prompt-injection, tool authorization, redaction and no-PII-in-audit tests
  exist.
- AI output is treated as untrusted text; Nova does not publish or mutate CRM
  records through the LinkedIn path.

## 7. Privacy and information security

### P-01 - No supported data-deletion/retention/export-all lifecycle

- **Severity:** High. **Blocks production:** Yes for customer PII without a
  manual policy.
- **Evidence:** see DB-05 and AUTH-03. Workspace archive is non-destructive;
  there is no user/account delete, workspace hard-delete, token purge or
  complete export. Audit/session/usage/publication records have no retention
  policy.
- **Affected:** workspace/auth/AI/LinkedIn routes and operations.
- **Why it matters:** deletion/access requests, offboarding and data
  minimisation cannot be fulfilled through the product.
- **Remediation:** implement data-class inventory, retention periods,
  authorized deletion/export, and purge jobs; test with synthetic data.
- **Blocks release:** Yes for real PII/hosted customers.

### P-02 - Backup files and exports are plaintext

- **Severity:** High. **Blocks production:** Conditional on data handling.
- **Evidence:** the local baseline backup is a plain SQLite file; CSV exports
  are plaintext responses; no encryption, access control, expiry or watermark
  is documented for exports/backups.
- **Affected:** `backups/`, `backend/app/routes/import_export.py`, operations.
- **Why it matters:** a leaked backup or downloaded export exposes CRM
  contacts, notes and LinkedIn URLs.
- **Remediation:** encrypt/access-control backups, define retention and
  download audit/expiry, and restrict export destinations.
- **Blocks release:** No for a manually controlled pilot; yes for shared
  hosting.

### P-03 - Sensitive response caching

- **Severity:** Medium. **Blocks production:** No.
- **Evidence:** see D-06.
- **Affected:** API routes.
- **Why it matters:** CRM data, exports and profile data can remain in local/
  shared caches.
- **Remediation:** apply no-store/private policy to authenticated data.
- **Blocks release:** No.

### P-04 - Audit/session retention includes IP and user agent indefinitely

- **Severity:** Medium. **Blocks production:** No.
- **Evidence:** `AuditEvent` stores IP/user-agent; `UserSession` stores the
  same; neither has a cleanup/retention path. Audit metadata redaction exists
  but retention does not.
- **Affected:** `backend/app/models/models.py`,
  `backend/app/services/audit_service.py`, `backend/app/auth/sessions.py`.
- **Why it matters:** IP/user-agent are personal data and become a growing
  privacy inventory.
- **Remediation:** define security-log retention/legal-hold rules and a purge
  job; restrict access to audit data.
- **Blocks release:** No, but part of privacy readiness.

### P-05 - Audit redaction is good but not exhaustive

- **Severity:** Low. **Blocks production:** No.
- **Evidence:** `_safe_metadata` filters keys containing token/secret/password/
  credential/authorization/cookie (`audit_service.py:17-76`) and
  `audit_changes` redacts email/phone/notes/description fields
  (`audit_service.py:29-39, 83-109`). It does not have a general email/phone
  key filter for arbitrary future `extra` metadata; callers must remember.
- **Affected:** `backend/app/services/audit_service.py`.
- **Why it matters:** a future audit call could add PII under an unexpected
  key.
- **Remediation:** add a centralized PII-key allowlist/filter and tests for
  new audit event types.
- **Blocks release:** No.

### P-06 - Profile/avatar external requests and referrer policy

- **Severity:** Low. **Blocks production:** No.
- **Evidence:** the seed uses an external Unsplash avatar; profile avatar
  accepts arbitrary HTTP(S) URLs; frontend avatar markup renders `<img>` with
  no `referrerpolicy`/CSP restriction.
- **Affected:** `frontend/js/pages/accounts.js`,
  `frontend/js/pages/relationships.js`, `backend/app/routes/settings.py`.
- **Why it matters:** external image requests can disclose user IP/browser
  metadata; not a CRM-data leak by itself.
- **Remediation:** use a global referrer policy/CSP, proxy or disallow external
  avatars, and avoid external sample images in production.
- **Blocks release:** No.

### P-07 - Default validation errors can echo sensitive input

- **Severity:** Medium. **Blocks production:** No.
- **Evidence/Remediation:** see AUTH-10.
- **Affected:** FastAPI validation layer.
- **Blocks release:** No.

### Privacy positives

- No tokens/passwords are written to browser localStorage/sessionStorage;
  tests cover this.
- LinkedIn profile claims are not persisted; only encrypted grants and safe
  metadata.
- AI provider credentials and LinkedIn grants are encrypted at rest with AAD;
  no plaintext secret is returned by provider APIs.
- Publication history is metadata-only; post text/full article URL/tokens are
  not stored.
- Audit metadata redacts sensitive fields and tests assert redacted context is
  absent from usage/audit.
- CSV formula injection is neutralized for company/lead exports, with a
  remaining report-export gap (see M-04).
- Demo data is labeled at workspace/header/reports level and marked with
  demonstration provenance.
- No third-party analytics or advertising scripts are present in the frontend.

## 8. External integration readiness

### AI providers

- **Implemented and mocked:** Gemini, OpenAI and Anthropic adapters, streaming,
  verification, normalized errors, budgets, context policy and redaction.
- **Requires external access/live testing:** real API keys, current model IDs,
  current prices, rate limits, retention terms, structured-output behavior and
  provider-specific failure modes.
- **Not verified:** no live AI call was made in this audit or in the automated
  suite.

### LinkedIn

- **Implemented and mocked:** OIDC connection, state/session binding, encrypted
  tokens, separate `w_member_social` authorization, publishing confirmation,
  idempotency, metadata-only history and fail-closed Person URN gate.
- **Current defaults:** `LINKEDIN_SHARE_PRODUCT_ENABLED=false`,
  `LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=false`.
- **Requires external configuration:** LinkedIn developer app, OIDC product,
  Share on LinkedIn product, `w_member_social`, exact redirect URI and
  Developer Portal approval.
- **Requires real-account verification:** OIDC consent, publishing consent,
  actual granted scopes, `sub` -> Person ID mapping, live post.
- **Not verified:** no live LinkedIn request, credential or post.

### Other integrations

- Google Sheets sync returns `501` (`import_export.py:330-339`); no OAuth.
- Email/calendar are explicitly unconnected in Settings; no SMTP/calendar
  provider.
- No browser extension/DOM extraction, no scraping, no messaging/inbox, no
  automated connection requests.
- CSV import is the only data-ingestion path beyond manual CRUD; it has size,
  row, encoding, validation, duplicate and formula protections.

## 9. Performance, reliability and observability

### PERF-01 - Analytics/dashboard/report queries load and aggregate in memory

- **Severity:** Medium. **Blocks production:** No for a small V1; a scaling
  risk.
- **Evidence:** `calculate_analytics` loads leads, opportunity history,
  activities, tasks and opportunities with `.all()` and then computes Python
  lists (`backend/app/services/analytics_service.py:413-502`). Dashboard calls
  analytics and separately loads all scoped leads and priorities
  (`routes/dashboard.py:41-75`). Each report sub-endpoint calls the full
  monthly report (`routes/reports.py:14-118`).
- **Affected:** `analytics_service.py`, `dashboard.py`, `report_calculator.py`,
  `reports.py`, `intelligence_service.py`.
- **Why it matters:** memory/CPU grow with workspace history; multiple report
  requests can duplicate the same scan.
- **Remediation:** profile with realistic data, add database-side aggregation/
  indexes, cache immutable report periods, and cap report/export ranges.
- **Blocks release:** No for a small pilot; a scaling remediation.

### PERF-02 - CSV exports build the entire file in memory

- **Severity:** Low. **Blocks production:** No.
- **Evidence:** `export_companies_csv`, `export_leads_csv` and report export
  build `io.StringIO` and return a full response; no row limit or streaming.
- **Affected:** `backend/app/services/import_service.py`,
  `backend/app/routes/import_export.py`.
- **Why it matters:** a large workspace can consume worker memory and delay
  responses.
- **Remediation:** stream CSV rows, impose a size/row cap, or use an
  asynchronous export job with object storage.
- **Blocks release:** No.

### PERF-03 - No structured logs, metrics, traces or error reporting

- **Severity:** High. **Blocks production:** Yes for reliable operations.
- **Evidence:** no `logging`, `getLogger`, Sentry/OpenTelemetry/Prometheus
  usage in application code; only Alembic logging and default Uvicorn output.
  Request IDs are absent; exceptions are returned without an operational
  correlation ID.
- **Affected:** entire backend, deployment layer.
- **Why it matters:** staff cannot correlate a user-visible error with a DB,
  provider or LinkedIn failure; no latency/error-rate/alerting signal exists.
- **Remediation:** structured JSON logs with request/session correlation IDs
  (not tokens/content), error tracking, metrics (request rate/latency/errors,
  AI spend, DB pool), and uptime/readiness checks.
- **Blocks release:** Yes.

### PERF-04 - Health/readiness cannot detect dependency failure

- **Severity:** High. **Blocks production:** Yes.
- **Evidence:** see D-04.
- **Affected:** `main.py`.
- **Remediation:** implement live/ready checks and dependency monitoring.
- **Blocks release:** Yes.

### PERF-05 - No background cleanup/reconciliation/email worker

- **Severity:** Medium. **Blocks production:** No, but contributes to growth and
  operational toil.
- **Evidence:** no task queue, scheduler or worker module. Stale AI
  reservations are handled opportunistically; expired sessions/invitations/
  OAuth transactions and old publication/audit/usage rows are not cleaned.
- **Affected:** repository architecture.
- **Why it matters:** table growth, conservative reserved budgets and pending
  state can persist without a user opening a view.
- **Remediation:** add a provider-neutral worker/cron for email delivery,
  cleanup, usage reconciliation and alert dispatch.
- **Blocks release:** No.

### PERF-06 - No load/performance baseline

- **Severity:** Medium. **Blocks production:** No.
- **Evidence:** no load tests or performance budgets; browser tests use small
  fixtures. No production query-count/response-time instrumentation.
- **Affected:** test/deployment layer.
- **Why it matters:** the first real workspace size may reveal report/dashboard
  latency and DB lock behavior not visible in tests.
- **Remediation:** seed a synthetic large workspace and measure read/report/
  export/AI endpoints under a safe non-destructive load profile.
- **Blocks release:** No, but should be done before a large customer.

### PERF-07 - Session touched at most once/minute per request

- **Severity:** Low. **Blocks production:** No.
- **Evidence:** `get_current_session` updates `last_seen_at` and commits when
  the last update is at least one minute old (`backend/app/auth/dependencies.py`).
- **Affected:** auth dependencies.
- **Why it matters:** active users generate periodic writes; on SQLite this
  adds contention.
- **Remediation:** use a lower-contention cache/queue or PostgreSQL; retain
  idle-expiry correctness.
- **Blocks release:** No.

## 10. CI/CD, dependencies and release engineering

### CI-01 - Positive CI coverage

- **Severity:** Positive. **Blocks production:** N/A.
- **Evidence:** `.github/workflows/ci.yml` runs backend `compileall` and
  `pytest`, JavaScript syntax over `frontend/js`, then Playwright with a real
  temporary migrated DB; it uploads browser reports/failures.
- **Affected:** `.github/workflows/ci.yml`.
- **Why it matters:** this is a good regression base for the application's
  most important flows.

### CI-02 - No PostgreSQL, security or dependency scanning in CI

- **Severity:** High. **Blocks production:** Conditional on PG/security
  policy.
- **Evidence:** CI installs only `requirements.txt`; no PostgreSQL service,
  `pip-audit`, `npm audit`, secret scanner, SAST, coverage gate or image scan.
- **Affected:** `.github/workflows/ci.yml`.
- **Why it matters:** the PostgreSQL claim and dependency vulnerabilities are
  not exercised.
- **Remediation:** add a PG job, dependency audit, secret scan and SAST once
  tooling is selected; keep failures visible.
- **Blocks release:** Yes for PostgreSQL; recommended otherwise.

### CI-03 - Python dependencies are not reproducibly pinned

- **Severity:** Medium. **Blocks production:** No, but release risk.
- **Evidence:** `requirements.txt` uses ranges for most dependencies
  (`fastapi>=`, `uvicorn>=`, etc.), while provider SDKs are pinned. There is no
  lockfile/hash file. `backend/requirements.txt` is a stale duplicate missing
  provider SDKs and `cryptography`.
- **Affected:** `requirements.txt`, `backend/requirements.txt`.
- **Why it matters:** CI/production can install different transitive versions;
  a fresh install may fail or behave differently. The backend requirements file
  would produce a broken app if used.
- **Remediation:** choose one requirements file, pin/lock production
  dependencies, separate dev/test dependencies, and add `pip check`/audit to
  CI.
- **Blocks release:** No, but a release-engineering prerequisite.

### CI-04 - Unused/incorrect dependency inventory

- **Severity:** Low. **Blocks production:** No.
- **Evidence:** `pandas` and `openpyxl` are declared but no backend code
  imports them (repository search). `backend/requirements.txt` lacks
  `cryptography`, `google-genai`, `openai` and `anthropic` even though the code
  imports them.
- **Affected:** `requirements.txt`, `backend/requirements.txt`.
- **Why it matters:** confusing deployment instructions and avoidable
  attack surface.
- **Remediation:** remove unused deps and maintain one canonical manifest.
- **Blocks release:** No.

### CI-05 - No release/versioning/rollback workflow

- **Severity:** Medium. **Blocks production:** No, but needed for controlled
  releases.
- **Evidence:** version is hardcoded as `1.0.0` in `config.py`/`.env.example`;
  no tags/changelog/release workflow, no deployment job, no migration gate, no
  smoke test after deploy, no rollback procedure.
- **Affected:** `backend/app/config.py`, `.env.example`, `.github/workflows`.
- **Why it matters:** operators cannot identify or safely reverse a bad
  release.
- **Remediation:** define versioning, changelog, migration/backup gate,
  post-deploy health/smoke check and rollback procedure.
- **Blocks release:** No, but part of production readiness.

### CI-06 - API contract snapshot is stale

- **Severity:** Low. **Blocks production:** No.
- **Evidence:** `docs/openapi_baseline.json` contains **39 paths / 50
  operations** (repo snapshot), while a fresh safe app inspection produced
  **96 paths / 121 operations**. The current snapshot is not updated by CI.
- **Affected:** `docs/openapi_baseline.json`, `scripts/record_api_contract.py`,
  CI.
- **Why it matters:** the recorded contract no longer represents the
  application and can mislead integration/release review.
- **Remediation:** regenerate the snapshot and add a CI drift check or label it
  explicitly as a historical baseline.
- **Blocks release:** No.

### CI-07 - README contains stale product claims

- **Severity:** Low. **Blocking:** No.
- **Evidence:** `README.md:136` says "PostgreSQL ready via DATABASE_URL" and
  the product description around lines 147-152 still contains fixed report
  metrics/examples from the prototype. Current implementation uses calculated
  values and does not have a deployable PostgreSQL path.
- **Affected:** `README.md`.
- **Why it matters:** operators may make infrastructure or product decisions
  from inaccurate documentation.
- **Remediation:** mark stale sections as prototype history or rewrite them
  from the current audit/architecture.
- **Blocks release:** No.

## 11. Product and operational usability

### U-01 - First-run/onboarding gap

- **Severity:** Critical (same root as AUTH-01). **Blocks:** Yes.
- **Evidence:** no first-user creation, no first-workspace wizard in
  production, no email delivery.
- **Affected:** auth/workspace/product paths.
- **Remediation:** supported operator bootstrap and a self-service/invite
  onboarding decision.

### U-02 - Account/workspace lifecycle is incomplete

- **Severity:** High. **Blocks:** No for a pilot; yes for a customer lifecycle.
- **Evidence:** no password change/reset, no user deactivation, no workspace
  rename/unarchive/hard-delete, no complete data export, no current session
  management.
- **Affected:** Settings/Team/Auth UI and APIs.
- **Why it matters:** a real BD team cannot self-manage credentials, offboard
  safely or recover from mistakes.
- **Remediation:** implement the lifecycle workflows and make destructive
  actions explicit, confirmed and audited.

### U-03 - Positive CRM usability and truthfulness

- **Severity:** Positive. **Blocks:** N/A.
- **Evidence:** role-specific UI, empty/error/loading states, provenance
  labels, duplicate review, archive/restore, calculated reports, period
  controls, intentionally calculation-based KPIs, explicit demo labeling,
  Nova usage/context previews, provider setup, LinkedIn consent/status and
  publishing warnings are implemented and browser-tested.
- **Affected:** frontend pages/components; backend services.
- **Why it matters:** this is a solid product base; the missing pieces are
  operational/SaaS lifecycle, not a need to redesign the CRM.

### U-04 - Provider setup remains expert-oriented

- **Severity:** Low. **Blocks:** No.
- **Evidence:** Settings exposes provider configuration, model allowlists,
  verification, context policy, budget policy and re-encryption, but there is
  no guided onboarding/health checklist for a non-technical Owner.
- **Affected:** Settings/AI Providers UI.
- **Remediation:** add a concise setup checklist and operator runbook.
- **Blocks release:** No.

### U-05 - No unified operational admin console

- **Severity:** Medium. **Blocks:** No.
- **Evidence:** workspace audit/team views exist, but no cross-workspace
  operations view, backup status, integration health, AI spend alerts,
  authentication abuse or system health. That is intentional for tenant
  isolation but leaves the operator without a control plane.
- **Affected:** product/operations layer.
- **Remediation:** choose a separate operator console or deployment monitoring
  approach; do not expose it to workspace members.
- **Blocks release:** No, but needed for support.

## 12. Critical findings

These are release blockers for any real customer deployment with real CRM
data:

| ID | Finding | Evidence | Blocking |
|---|---|---|---|
| CR-01 / AUTH-01 | No supported first user/workspace/Owner bootstrap | `main.py:193-197`; `auth.py:40-141`; `workspaces.py:176-217`; `cli.py:42-113` | Yes |
| CR-02 / AUTH-02 | No production email/invitation delivery | `invitation_service.py:58-65`; `dev_outbox.py`; test `test_team_lifecycle.py:744-757` | Yes |
| CR-03 / AUTH-03 | No password reset/change, email verification, session-wide revocation or user administration | `UserToken` unused; `email_verified_at` never set; auth routes only login/me/logout/rotate; `cli.py:67-70` | Yes |
| CR-04 / DB-01 | No production backup/restore/PITR procedure or tested restore | `backups/`; `docs/MIGRATION_SLICE_1A.md`; no automation/script | Yes |
| CR-05 / DB-05, P-01 | No data retention/deletion/export-all lifecycle for PII, tokens and archived workspaces | `workspaces.py:247-280`; no user/workspace purge or retention jobs | Yes for real PII |

`CR-05` overlaps `DB-05`/`P-01`; it is listed separately because it is both a
privacy and operational blocker.

## 13. High-priority findings

| ID | Finding | Evidence | Blocking |
|---|---|---|---|
| H-01 / D-01 | No production ASGI/process/deployment baseline | `run.py:9`; no Docker/systemd/proxy config | Yes |
| H-02 / D-02, D-11 | No global security headers/CSP/HSTS/TrustedHost/TLS policy | `main.py:237-243`; only CORS | Yes after public exposure |
| H-03 / D-04, PERF-03, PERF-04 | No real health/readiness, logs, metrics, errors or alerting | `main.py:299-304`; no logging/telemetry | Yes |
| H-04 / DB-02 | PostgreSQL claim is not deployable: no driver, incompatible migrations/index predicates | `requirements.txt`; `0013:48-51`; `0006:64-71`; `0002:647-655` | Yes if PG |
| H-05 / DB-03, DB-04 | SQLite single-writer/multi-worker limits; no pool/pre-ping/timeout config | `database.py`; `ai_usage_service.py:718-766` | Yes for multi-worker |
| H-06 / D-05 | Default `development` can seed realistic demo data and insecure cookies | `config.py:10`; `main.py:195-197`; `seed_data.py` | Yes until enforced |
| H-07 / AUTH-04 | Ownership transfer can race and create multiple Owners/drift | `models.py:113-148`; `workspaces.py:405-452` | No, but high priority |
| H-08 / AUTH-05 | No shared rate limiting; login throttle is per-process | `throttle.py:1-5`; no middleware | Yes for internet exposure |
| H-09 / AI-01 | Model/pricing catalogs are hardcoded, unverified and unmaintained | AI adapter/pricing modules; no live tests | Yes for live AI |
| H-10 / AUTH-06, AI-05 | No authentication/budget/integration operational alerts | no auth audit; in-app-only AI alerts | No, but high priority |
| H-11 / P-02 | Plaintext backups/exports and no retention/encryption controls | `backups/`; CSV responses | No for pilot; yes for shared hosting |

## 14. Medium-priority findings

| ID | Finding | Evidence | Blocking |
|---|---|---|---|
| M-01 / AUTH-08 | Invitation creation/resend/accept race and no pending partial unique constraint | `invitation_service.py`; model lacks constraint | No |
| M-02 / AUTH-09 | Email change does not clear verification / no verification route | `settings.py:update_profile`; `models.py:40`; no route | No |
| M-03 / AUTH-10 | Default 422 errors can echo sensitive input | FastAPI default handler; local reproduction | No |
| M-04 / P-03, D-06 | Most authenticated CRM/export responses lack no-store | only auth/LinkedIn/AI responses set it | No |
| M-05 / CSV report gap | Report export source cells can contain user goal titles without formula neutralization | `import_export.py:237-270`; `report_calculator.py:120-126` | No |
| M-06 / DB-04 | No DB pool/pre-ping/timeout settings | `database.py` | Conditional |
| M-07 / DB-06, CI-06, CI-07 | Startup does not assert migration head; OpenAPI snapshot/README stale | `main.py:43-190`; snapshot 39/50 vs current 96/121 | No |
| M-08 / CI-03 | Python dependencies not reproducibly pinned; backend requirements stale | `requirements.txt`; `backend/requirements.txt` | No |
| M-09 / PERF-01 | Reports/dashboard load all workspace rows into memory and duplicate scans | analytics/dashboard/report services | No |
| M-10 / PERF-05 | No background cleanup/reconciliation/email worker | no worker/scheduler module | No |
| M-11 / AI-02, AI-03 | Provider verification not enforced; LinkedIn tokens not covered by key rotation | `ai_provider_service.py:955-1018`; `ai_provider_service.py:304-380` | No |
| M-12 / D-08 | API docs/OpenAPI exposed by default | FastAPI defaults; measured `/docs` | No |
| M-13 / D-07 | Unversioned static assets/no cache policy | `main.py` StaticFiles; `index.html` | No |
| M-14 / AUTH-07 | No session inventory/revoke-all or MFA | auth/session models/routes | No |
| M-15 / AUTH-11 | Email change not re-authenticated or verified | `settings.py` | No |
| M-16 / PERF-02 | CSV exports build full file in memory | export services | No |
| M-17 / D-10 | Root-path-only frontend/API paths | `index.html`; `api.js` | Conditional |

## 15. Low-priority findings

- **L-01:** `SECRET_KEY` is declared and documented but unused by the opaque
  session implementation (`config.py`, `.env.example`, `docs/BASELINE.md`).
  It is misleading but not a secret-storage defect.
- **L-02:** Version `1.0.0` is hardcoded; no changelog/tags/release notes.
- **L-03:** `backend/requirements.txt` is a stale duplicate of root
  requirements and omits provider/crypto dependencies.
- **L-04:** `pandas` and `openpyxl` are unused production dependencies.
- **L-05:** CORS allows all methods/headers (origins are explicit, so no
  wildcard-origin vulnerability).
- **L-06:** Cookies lack `__Host-`/Priority/Partitioned hardening decisions.
- **L-07:** No application-level gzip/brotli; proxy may handle it.
- **L-08:** Login throttle's IP map has no expiry/cleanup of old keys.
- **L-09:** External avatars can disclose IP/referrer; no global referrer
  policy.
- **L-10:** README still contains prototype-era product copy and fixed example
  numbers; historical docs are not all updated.
- **L-11:** API is unversioned at `/api`; no explicit deprecation policy.
- **L-12:** No coverage threshold, `git diff --check`, lint/type/security job
  in CI.
- **L-13:** No explicit request ID in error responses (covered by PERF-03).
- **L-14:** No scheduled cleanup for expired sessions/invitations/OAuth
  transactions/audit/usage/publications.
- **L-15:** No accessibility/keyboard audit evidence; UI has some ARIA but no
  automated accessibility suite.

## 16. Positive findings and capabilities already implemented

1. **Tenancy is not just UI filtering.** Every principal CRM entity has
   `workspace_id`; scoped query helpers and relationship validation are used;
   cross-workspace tests exist.
2. **Role enforcement is server-side.** Owner/Admin/Manager/Member/Viewer
   permissions are checked in dependencies and routes; browser tests cover
   role experiences.
3. **Session security is sound for a local-password app.** Opaque hashed
   sessions, Argon2id, CSRF double-submit, idle/absolute expiry, rotation and
   cookie-attribute tests.
4. **Invitation redemption is single-use and atomic** under a conditional DB
   update, with expired/revoked/reused tests.
5. **CRM truthfulness improved substantially.** Calculated reports, period
   filtering, provenance, duplicate review, soft-delete/restore, audit and
   demo labeling are present.
6. **AI provider abstraction is real.** Gemini/OpenAI/Anthropic adapters,
   capability metadata, normalized errors, no silent fallback and manual
   selection.
7. **AI credentials are encrypted** with AES-256-GCM and AAD; key-version
   inventory/rotation exists for AI credentials.
8. **AI usage enforcement is conservative.** Atomic reservations, budgets,
   provider-reported vs estimated vs uncertain usage, pricing provenance and
   tests.
9. **CRM context is consent-gated.** Owner/Admin approval, provider/model
   allowlists, provider verification, default free-text exclusion, PII
   redaction, fingerprinting and prompt-injection tests.
10. **LinkedIn is deliberately fail-closed.** OIDC only, encrypted tokens,
    separate publishing consent, explicit per-post confirmation, idempotency,
    no automatic retry and Person URN disabled by default.
11. **Secrets are not exposed to the browser.** No provider/LinkedIn token in
    API responses; no browser storage tokens; tests assert redaction.
12. **CSV import/export is more robust than the prototype.** Size/row limits,
    UTF-8 validation, row-level savepoints, formula neutralization, duplicate
    review and provenance.
13. **Test coverage is meaningful.** 400 backend and 87 browser tests pass,
    including migration fresh/legacy/downgrade, tenant isolation, roles,
    AI privacy/budgets and LinkedIn mocked protocol responses.
14. **CI already runs backend, JS and browser regression** on a migrated
    temporary SQLite database.
15. **The original database was protected.** Read-only integrity check
    returned `ok`; foreign-key check returned no violations; SHA-256 remains
    unchanged. Tests use an isolated temporary database.

## 17. Recommended production architecture (provider-neutral)

### Recommended baseline

- **Reverse proxy/TLS:** managed load balancer or hardened Nginx/Caddy in front
  of the app; HTTPS-only, HSTS at the proxy, explicit host/origin allowlists,
  request body/rate limits and access logs with sensitive data redacted.
- **Application:** Linux container/VM, Python 3.12, a pinned production
  dependency set, **at least two** Uvicorn workers behind the proxy. Workers
  must share a database and any rate-limit/queue state.
- **Database:** managed PostgreSQL with automated encrypted backups and
  point-in-time recovery. Add a PostgreSQL driver, fix the migrations/index
  predicates, configure pool/pre-ping/timeouts and run the full suite against
  PostgreSQL before release.
- **Secrets:** managed secret store for `SECRET_KEY`, the AI/LinkedIn
  encryption key ring, LinkedIn client secret and future SMTP credentials.
  Keep retired key versions until no stored ciphertext needs them.
- **Object storage:** not required for the current app. Use it only when
  adding asynchronous report exports, media uploads or durable email/outbox
  attachments. CSV exports can remain streamed for now.
- **Background worker:** a small provider-neutral worker/cron for transactional
  email, invitation delivery, expired-state cleanup, AI reservation
  reconciliation and operational alerts. This is required once SMTP is added.
- **Observability:** centralized structured logs, error tracking, request/
  session correlation IDs, uptime checks, DB pool/latency/error metrics,
  AI spend/anomaly alerts, auth-failure alerts and LinkedIn integration
  failure alerts.
- **Backup/recovery:** automated encrypted backups, off-host storage,
  retention policy, restore runbook and a scheduled restore drill; document
  RPO/RTO.

### Deployment alternatives

| Option | Suitable for | Main consequences |
|---|---|---|
| Single server + SQLite | Local pilot/demo only | One worker; no horizontal scale; backups file-level; no PITR; SQLite locking; not recommended for real team data |
| Single server + PostgreSQL | Small controlled production | Multiple app workers possible; still needs proxy/TLS/backups/monitoring; single point of failure |
| Multiple app workers + managed PostgreSQL | Recommended target | Shared DB/rate limits; managed backups/PITR; requires PG migration validation and pool config |
| Container/managed PaaS or VMs | Provider choice still open | Keep app stateless; externalize DB, secrets, email/worker, logs, backups |

No cloud provider or infrastructure was provisioned in this audit.

## 18. Prioritised remediation roadmap

### P0 - Must complete before any real-data production release

1. **Bootstrap:** implement a supported one-time admin/user/workspace
   creation path, with audit and password policy. Do not use the demo seeder.
2. **Email + invitations:** add transactional email delivery, signed
   invitation links, resend/bounce/outbox handling and production delivery
   tests.
3. **Account lifecycle:** password reset/change, email verification (or an
   explicit invite-only/no-verification policy), session list/revoke-all,
   user deactivation and admin recovery.
4. **Backup/recovery:** choose managed PostgreSQL + PITR or a tested
   single-server backup process; run a restore drill; document RPO/RTO.
5. **Deployment/security baseline:** production ASGI/process config, TLS/
   proxy trust, allowed hosts, security headers/CSP, production env hard-fail,
   docs exposure decision, health/readiness.
6. **Observability:** structured logs, error tracking, metrics, alerts and
   health checks.
7. **Data lifecycle:** retention/deletion/export policy, archived-workspace
   token purge, session/audit/usage cleanup.
8. **Database decision:** PostgreSQL is recommended; fix driver, migrations,
   partial indexes, pool settings and CI before choosing it.

### P1 - High-priority before broad team rollout

- Ownership transfer serialization/single-Owner invariant.
- Shared rate limiting at proxy/app tier.
- Auth/login/session audit and abuse alerts.
- Sensitive API cache/no-store policy.
- AI model/pricing catalog verification and live canary.
- LinkedIn token key-rotation procedure.
- Report CSV formula-neutralization gap.
- Startup Alembic-head assertion and API contract snapshot refresh.
- Dependency pinning/lockfile and one canonical requirements file.
- Data export/download security (encryption/expiry/audit).

### P2 - Medium-priority hardening

- Invitation pending-uniqueness/race fixes.
- Email change verification and step-up auth.
- Validation-error input redaction.
- PostgreSQL migration/index test suite.
- Background cleanup/reconciliation worker.
- Report/dashboard query profiling and aggregation.
- Streaming/background export for large CSVs.
- Request body/rate limits for AI/export/invite/workspace creation.
- Provider verification-before-generation policy.
- Static asset fingerprinting/compression/cache policy.
- Accessibility and responsive QA.

### P3 - Low-priority polish

- Remove/implement `SECRET_KEY`.
- Remove unused `pandas`/`openpyxl`.
- Versioning/changelog/release notes.
- Cookie prefix/priority decisions.
- Login throttle memory cleanup.
- External avatar/referrer policy.
- README historical-copy cleanup.
- API versioning/deprecation policy.
- CI whitespace/coverage/type/lint additions.

## 19. Outstanding decisions requiring owner input

1. **Hosting/database:** managed PostgreSQL (recommended) versus a documented
   single-server SQLite pilot. This decides worker count, backups, migration
   work and cost.
2. **Authentication model:** local passwords only, invite-only accounts, MFA,
   SSO, self-registration, email verification and password reset policy.
3. **Email provider:** transactional email vendor/SMTP, sender domain,
   deliverability, bounce handling and data-processing terms.
4. **Data policy:** retention by data class, deletion/export process, legal
   hold, audit/session retention, RPO/RTO, backup encryption/off-host storage.
5. **Secrets:** secret manager choice, key-ring ownership, rotation cadence,
   recovery/escrow, LinkedIn token rotation.
6. **Operator model:** support staff access to cross-workspace metadata,
   separate admin console, break-glass procedure and audit requirements.
7. **Monitoring/alerting:** logging/metrics/error vendor or self-hosted stack,
   on-call ownership and thresholds.
8. **AI providers:** approved provider accounts/models, actual pricing and
   retention terms, live-test accounts, data-sharing policy and budget
   ownership.
9. **LinkedIn:** Developer Portal app/product approvals, the authoritative
   `sub` -> Person ID confirmation, live test account and publishing policy.
10. **Deployment path:** root domain versus subpath, reverse proxy choice,
    worker model, static asset strategy and CDN decision.
11. **Background work:** worker/cron platform, email retry queue and cleanup
    schedule.
12. **Legal/privacy:** privacy policy, terms, DPA, subprocessors, data
    residency and deletion commitments. Code inspection cannot establish legal
    compliance.

## 20. Production release checklist

### Environment and deployment

- [ ] `ENVIRONMENT=production` is explicitly set and enforced.
- [ ] `SESSION_COOKIE_SECURE=true`; HTTPS is the only public entrypoint.
- [ ] Explicit `CORS_ORIGINS` and trusted hosts/proxy addresses are configured.
- [ ] Reverse proxy sets HSTS, frame/MIME/referrer protections and a reviewed
      CSP.
- [ ] API docs are disabled or operator-protected.
- [ ] At least two workers or a documented single-worker architecture exists.
- [ ] Static asset cache/version strategy is verified.
- [ ] `/health/live` and `/health/ready` pass and detect DB/encryption failure.
- [ ] Graceful restart/rollback behavior is documented and tested.

### Database and recovery

- [ ] Alembic `head = 0016` is asserted before startup.
- [ ] PostgreSQL driver/migrations/indexes pass a fresh and upgrade test
      (if PostgreSQL).
- [ ] Pool/pre-ping/timeouts are configured.
- [ ] Encrypted automated backups and PITR/restore are verified.
- [ ] A restore drill restored a production-like copy successfully.
- [ ] RPO/RTO, retention and off-host storage are documented.
- [ ] Original/legacy database was not migrated in place; a verified copy was
      used.

### Identity and team

- [ ] First Owner/user/workspace bootstrap is performed through a supported
      audited mechanism.
- [ ] Invitation email delivery works with a real sandbox/provider.
- [ ] Password reset, password change and email verification work end to end.
- [ ] Session list/revoke-all and user deactivation work.
- [ ] Owner transfer cannot produce multiple Owners under concurrency.
- [ ] Viewer/Member/Manager/Admin permission matrix is rechecked in production.
- [ ] Login/session/auth-failure audit and alerting are live.

### Privacy and data

- [ ] Retention/deletion/export procedures are approved and tested.
- [ ] Archived workspace tokens, AI credentials and PII have a defined purge
      path.
- [ ] Backups/exports are encrypted, access-controlled and expiring.
- [ ] Sensitive GET/export responses use no-store/private caching.
- [ ] Validation errors do not echo secrets/PII.
- [ ] AI provider terms/retention/subprocessors are reviewed.
- [ ] Audit/session/user-agent retention is approved.

### AI

- [ ] Provider accounts, model IDs, capabilities and prices are verified live.
- [ ] Per-provider verification and generation smoke tests pass.
- [ ] Budgets, reservations, alerts and uncertain-usage reconciliation are
      tested with real provider usage.
- [ ] CRM context policy/redaction is reviewed with representative data.
- [ ] No automatic fallback is enabled.
- [ ] Key rotation/recovery covers AI **and** LinkedIn ciphertext.
- [ ] Provider outage/rate-limit behavior is monitored.

### LinkedIn

- [ ] Developer Portal app and OIDC/Share products are approved.
- [ ] Exact redirect URI and client secret are configured server-side.
- [ ] `w_member_social` is actually provisioned and observed in the token.
- [ ] OIDC `sub` -> Person ID mapping is independently confirmed.
- [ ] Both publishing flags remain false until live verification.
- [ ] One controlled personal test post succeeds and is checked on LinkedIn.
- [ ] Ambiguous/timeout outcomes are manually verified and not auto-retried.
- [ ] Local removal/disconnect wording remains accurate (no remote revocation).

### Release engineering

- [ ] Python dependencies are locked/pinned and provider SDKs are present.
- [ ] One canonical requirements file is used; unused dependencies are removed.
- [ ] PostgreSQL/security/dependency scans run in CI.
- [ ] API contract snapshot is current or explicitly historical.
- [ ] Release version/changelog and rollback procedure exist.
- [ ] Post-deploy health, smoke, auth, CRM, AI and LinkedIn checks pass.
- [ ] Unrelated user-authored files/screenshots are untouched.

## Verification recorded by this audit

### Tests actually run

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**400 passed in 65.56s.**

```powershell
$env:BD_E2E_PYTHON='C:\Users\LOQ\Downloads\LinkedInTool\BD_Copilot\.venv\Scripts\python.exe'
node e2e\node_modules\@playwright\test\cli.js test
```

**87 passed in 3.5 minutes.**

```powershell
.\.venv\Scripts\python.exe -m pip check
```

**No broken requirements found.**

`alembic heads` reported `0016 (head)`. The original database was inspected
read-only: `PRAGMA integrity_check=ok`, `PRAGMA foreign_key_check=[]`, 9 legacy
tables, no `alembic_version` table. SHA-256 remained
`C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`.

A safe temporary-database inspection of the current app reported **96 OpenAPI
paths / 121 operations**, `/docs` present and no `/ready` route. The checked-in
`docs/openapi_baseline.json` reports **39 paths / 50 operations**, confirming
the snapshot is stale.

### Deliberately not run

- No live AI provider request.
- No live LinkedIn request, token exchange, profile request or post.
- No PostgreSQL instance or migration.
- No SMTP/email delivery.
- No load, destructive, or production-data test.
- No original-database migration or write.

## Audit limitations

This audit is based on code inspection, the existing automated tests/manual
safe checks above, and repository documentation. It does not certify security,
privacy, legal compliance, provider availability, LinkedIn access, or
production performance. External service behavior and deployment-environment
behavior require the corresponding live accounts/environments and explicit
operator approval.

**No remediation was implemented in Phase 5A. Phase 5B was not started.**
