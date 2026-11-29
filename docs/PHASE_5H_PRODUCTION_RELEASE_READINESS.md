# Phase 5H — Final Production Hardening & Release Readiness

**Status:** local audit and disposable deployment rehearsal complete. Remote CI
has not run. No production deployment or live external integration was
performed.

**Alembic head:** `0019`.

**Final verdict:** Ready for a controlled studio pilot **after** the deployment
prerequisites in this document are completed: remote CI, managed PostgreSQL,
approved secrets/key rings, SMTP sender ownership, TLS/reverse proxy, worker
supervision and owner-approved data/recovery policies.

---

## 1. Final architecture summary

- HTML/CSS/vanilla-JavaScript frontend served by FastAPI.
- FastAPI + SQLAlchemy 2 + Pydantic v2 API under `/api`.
- PostgreSQL is the production database; SQLite is supported for local and
  explicitly configured single-server use.
- Opaque server-side sessions, CSRF double-submit protection, Argon2id
  passwords and server-side role/workspace authorization.
- Workspace-scoped CRM, audit, AI usage and integration data.
- Provider-neutral Nova adapters and LinkedIn OIDC integration; live external
  activation remains optional and separately gated.
- Durable encrypted email outbox with external worker.
- Encrypted logical backups with local/S3-compatible storage and restore drills.
- Encrypted expiring workspace/account exports, staged deletion, preservation
  holds and default-disabled transient retention cleanup.
- External scheduler/supervisor required for email, cleanup and operator jobs;
  there is no internal scheduler.

---

## 2. Security review

### Verified by source inspection and automated tests

- Authentication is resolved centrally through the session cookie. Every CRM
  route either has a global workspace dependency or explicit route context.
- Inactive users and expired/revoked sessions are rejected. Session revocation
  is database-backed and applies across workers.
- CSRF is required for all unsafe methods on authenticated routes.
- Viewer read-only behaviour and role permissions are enforced server-side.
- Workspace IDs supplied by clients are selectors only; membership and active
  workspace are rechecked server-side. Cross-workspace access tests pass.
- Operator CLI actions are not exposed as ordinary API endpoints.
- Account deletion deactivates the account and revokes sessions; the same
  session cannot continue into CRM, AI, LinkedIn or exports.
- Sensitive responses now receive `Cache-Control: no-store` for the entire
  `/api` surface unless a route explicitly sets a stricter value.
- Security headers set CSP, nosniff, frame denial, Referrer-Policy,
  Permissions-Policy and production HSTS. `unsafe-eval` is absent.
- Trusted hosts, trusted proxy IPs, Origin checks and explicit CORS remain
  enforced.
- No route/schema returns password hashes, session/CSRF tokens, AI secrets,
  LinkedIn tokens or email bearer tokens.
- Request logs contain method/path/status/duration/request ID only; no query
  strings, bodies, headers, prompts or CRM content. Error logs contain exception
  types, not messages.
- Export/download audit and no-store headers remain enforced.

### Remaining allowances

- CSP still permits `'unsafe-inline'` script/style because the existing frontend
  uses inline handlers and styles extensively. Removing it requires a dedicated
  frontend refactor to external handlers/nonces. `'unsafe-eval'` is not used.
- The login/forgot/verification in-process throttle is best-effort per worker.
  Account lockout, password-recovery cooldowns, verification cooldowns,
  invitation cooldowns and export cooldowns are database-backed. A shared edge
  rate limiter is recommended for multi-worker public deployments, but is not
  required for a controlled pilot with account lockout and DB cooldowns.
- The CSP and cache policy are exercised by the full browser suite.

### Security defects fixed in this phase

1. **Original database guard bypass through SQLite URI paths.** Fixed by
   normalising `file:` URIs, percent-encoded paths, Windows drive prefixes and
   symlink resolution in `backend/app/database.py`. The guard is also applied in
   Alembic and export read sessions.
2. **Sensitive API responses were not uniformly non-cacheable.** Added
   `Cache-Control: no-store` for API responses.
3. **S3 adapter followed HTTP redirects.** Redirects are now rejected, so
   credentials/backup requests cannot be redirected to another endpoint.
4. **Export resource abuse.** Added a shared request cooldown and maximum
   completed artifact count per workspace/account, plus stale temporary export
   work-directory cleanup.
5. **Missing lightweight operational metrics.** Added an optional, token-gated
   aggregate `/metrics` endpoint with no tenant/user labels.

---

## 3. Original database protection review

The guard now checks all of the following without connecting to the original:

- absolute/relative SQLite paths;
- Windows drive paths and case variants;
- normalised `..` paths;
- SQLAlchemy SQLite URI forms (`file:`, `file:///`, `file://localhost/`);
- query parameters such as `mode=ro` and `uri=true`;
- symlink aliases (resolved where the OS permits symlink creation);
- Alembic online/offline URLs;
- export read sessions;
- backup source paths and restore targets.

The application engine raises before applying SQLite journal pragmas. A
regression test attempts a protected URI form without opening the original and
asserts the hash is unchanged. The original SHA-256 remains:

`C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`

No original database connection, migration, backup source or restore was
performed during this phase.

---

## 4. Backup cryptography and storage review

### Verified

- Dedicated backup key ring, AES-256-GCM, per-backup nonce prefix, chunk counter,
  ordered length-prefixed chunks, final-chunk semantics, truncation detection,
  header hash authentication, backup-ID/header binding, manifest AAD binding to
  artifact checksum/key version, wrong-key rejection and tamper tests.
- Artifact and plaintext SHA-256 checks, destination verification and manifest
  completion marker. Partial/incomplete artifacts are not listed as complete.
- Local storage exclusive writes, traversal validation and protected
  permissions. S3-compatible object storage remains path-style.
- S3 SigV4 request construction was compared against `botocore` locally for a
  representative GET request (identical signature) and additional signed
  headers for PUT were inspected. `botocore` is not added as an application
  dependency and no real S3 endpoint was contacted.
- S3 redirects now fail closed. Error responses are sanitized.
- PostgreSQL restores use a new/empty target, a separate confirmation name,
  `--single-transaction` and `--exit-on-error`; restore verification uses a
  disposable database. SQLite restores require a new path and protected
  temporary files.

### Limitations

- A real S3-compatible provider, credentials, region, lifecycle policy and
  off-host independence were not exercised.
- S3 SigV4 was not live-tested against a provider. A controlled pilot should
  perform a provider-specific put/get/list/delete verification with a
  disposable bucket.
- Backup/export temporary artifacts can survive a hard process kill until the
  next cleanup; operators should monitor and run cleanup after host crashes.
- No PITR or provider-managed backup claim is made.

---

## 5. Export, deletion and retention review

- Workspace exports remain Owner-only; account exports self-only. Downloads
  recheck active session, requester, workspace/account binding and Owner status.
  Expired/cancelled artifacts are unavailable.
- No platform-operator metadata, credentials, bearer tokens or cross-workspace
  CRM data are included. The full workspace export includes safe email-outbox
  metadata but never encrypted payloads/bearer links.
- Account erasure preserves shared CRM records and pseudonymous audit
  attribution; workspace deletion uses dependency-safe deletion and retains
  audit/platform history with null workspace links.
- Deletion/hold/retention execution is operator-attributed and requires an
  explicit enablement/grace policy. Retention is default-disabled and dry-run
  first.
- A shared backup/retention lock prevents overlapping destructive cleanup/backup
  operations.
- Export generation remains synchronous. It is bounded/batched and does not load
  the entire workspace into memory. Measured synthetic results:
  - SQLite: 10,000 synthetic company/lead rows exported in ~1.4 s.
  - PostgreSQL 16: 10,000 synthetic company/lead rows exported in ~3.0 s,
    ~192 KB encrypted artifact.
  - Practical documented guidance: keep a single export below roughly 50,000
    rows and perform very large exports during a controlled window; request
    timeouts and worker pool sizing must be set by the deployment.
- Export request cooldown and completed-artifact cap reduce disk/request abuse.

---

## 6. Observability and worker reliability

### Implemented

- JSON/plain request logs with request ID, method/path/status/duration and safe
  exception type.
- Optional `/metrics` token endpoint containing aggregate request counts/latency
  and queue gauges for email outbox, export jobs and AI reservations. It has no
  user/workspace labels and is disabled unless `METRICS_TOKEN` is set.
- `/health` is liveness only. `/ready` checks database, current Alembic head,
  configured encryption and configured email. It does not claim that external
  providers or workers are healthy.
- Email worker claims safely, reclaims stale processing rows, retries with
  backoff, cancels stale links and clears encrypted payloads after success.
- Backup creation is protected by PostgreSQL advisory locks or SQLite file
  locks; retention uses the same shared exclusion. Export duplicate-prevention
  uses active-job uniqueness.
- Deletion execution uses row locks and requires explicit confirmations.
- Jobs are externally scheduled; no internal daemon is assumed.

### Operational requirements

- Supervise `run_production.py`, `email-worker`, backups, export cleanup and
  retention cleanup separately.
- Alert on `/ready` failure, growing email `failed`/`retry_scheduled` gauges,
  export failures, backup failures and worker absence. Worker liveness is not
  inferred by `/ready`.

---

## 7. Performance and scalability review

Verified by source inspection and synthetic exports:

- Export queries are per-entity and batched; no unbounded row materialisation.
- CRM list endpoints generally paginate; report/analytics calculations still
  materialise the period’s activities/history/opportunities and the full
  opportunity history. This is acceptable for pilot-scale workspaces but is a
  documented P2 scaling limit for very large histories.
- Existing CSV company/lead/report exports are convenience exports and can load
  their result sets into memory. The complete workspace export is the scalable
  path.
- Database indexes cover workspace/date/owner/status paths used by CRM and
  reporting. No new speculative indexes were added without evidence.
- PostgreSQL connection pools are configurable; backup/export code uses
  `NullPool` for its auxiliary engines to avoid holding application pool slots.
- No destructive load test was performed.

**P2 performance follow-ups:** aggregate analytics/report calculations in SQL;
stream legacy CSV exports; measure dashboard latency on the actual pilot
workspace; set statement/request timeouts appropriate to the hosting provider.

---

## 8. Dependencies, versions and CI

### Supported versions

- Python 3.12 (CI `3.12`, local verification `3.12.10`).
- PostgreSQL 16 (local `16.2`; CI service `postgres:16`).
- Node.js 22 for Playwright/JavaScript CI.
- SQLite 3 for local/single-server compatibility.

### Dependency specification

`requirements.txt` at repository root is the single specification used by
backend and Playwright CI. Provider SDKs and the PostgreSQL driver are pinned;
other libraries use minimum constraints. There is no hash-locked lockfile.
Run `pip check` and `pip-audit` before release; local `pip-audit` against
`requirements.txt` reported **no known vulnerabilities** at audit time.

CI now includes a `pip-audit` job. Remote execution is still pending.

---

## 9. External integration readiness

- **Nova:** Gemini/OpenAI/Anthropic adapters remain tested only with mocks.
  Model catalogs and prices are maintained source data and are not current
  provider verification. No live AI request was made.
- **LinkedIn:** OIDC connection and publishing code remain present. Both
  `LINKEDIN_SHARE_PRODUCT_ENABLED=false` and
  `LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=false` remain enforced. No live LinkedIn
  request, app registration or credential was made.
- **Email:** SMTP implementation and encrypted outbox tested with mocks/dev
  outbox. No real email was sent. Sender-domain SPF/DKIM/DMARC and SMTP
  deliverability require external configuration.
- **Storage:** local and fake S3-compatible tests only. No cloud credentials or
  real bucket were used.

---

## 10. Deployment rehearsal

Performed with disposable PostgreSQL 16.2 databases, synthetic data and local
test keys/outbox. No cloud, real email, real AI or LinkedIn call was made.

### Functional rehearsal

- Fresh PostgreSQL database provisioned.
- `alembic upgrade head` completed through `0019`.
- First Owner bootstrap via the real CLI with hidden stdin password.
- Owner login and `/auth/me` with `no-store`.
- Owner email verification via development outbox.
- Team invitation and acceptance via development outbox.
- Password recovery via development outbox and new-password login.
- Workspace export and account export created and downloaded.
- LinkedIn status returned `configured: false`.
- `/health` and `/ready` returned 200 in the test-environment rehearsal.
- Encrypted PostgreSQL backup created/verified.
- Restore into a separate disposable PostgreSQL database succeeded; 36
  application tables verified.
- `exports status`, `retention status` and workspace deletion preview CLI
  commands succeeded.

### Production runtime rehearsal

- Fresh PostgreSQL database migrated through `0019`.
- `run_production.py` started with `ENVIRONMENT=production`, HTTPS public base
  URL, secure cookie flag, explicit trusted hosts/CORS, fake SMTP configuration,
  isolated encryption key rings, JSON logging and a metrics token.
- `/health` returned 200.
- `/ready` returned 200 with database/schema/encryption/email checks configured.
- `/metrics` returned 200 with the configured bearer token.
- Process shut down cleanly.
- No worker was started during this check, so `/ready` was not treated as worker
  health proof.

---

## 11. Critical blockers

None found in the local application source/tests that require stopping the
controlled pilot before the following external prerequisites are met.

**Release remains blocked until external verification is complete** for:
- remote CI jobs (SQLite, PostgreSQL app, PostgreSQL migrations, dependency
  audit, Playwright);
- managed PostgreSQL configuration, backups/PITR and restore drill;
- production secrets/key rings and off-host backup storage;
- TLS/reverse proxy/domain and SMTP sender domain;
- worker supervision and monitoring/alerting;
- owner approval of deletion/retention/RPO/RTO policies.

---

## 12. High-priority findings

1. **P1 — original DB guard URI bypass:** fixed and regression-tested.
2. **P1 — API cache policy:** fixed with no-store on `/api`.
3. **P1 — S3 redirects:** fixed to fail closed.
4. **P1 — export abuse/disk pressure:** cooldown, completed-artifact cap and temp
   cleanup added.
5. **P1 — worker health ambiguity:** documented; `/ready` does not claim worker
   health. A deployment must monitor workers separately.

---

## 13. Medium/low findings

- P2: analytics/report calculations materialise large period/history sets.
- P2: legacy CSV routes are not streaming.
- P2: CSP inline allowances remain.
- P2: in-process login throttle is not globally coordinated.
- P2: no hash-locked dependency file.
- P2: backup S3 SigV4 not live-provider-tested.
- P2: export generation is synchronous with a practical volume limit.
- P3: metrics are process-local counters plus DB queue gauges; no historical
  metrics store.
- P3: no built-in alert delivery or external error tracker.

---

## 14. Recommended deployment architecture

- TLS-terminating reverse proxy → `run_production.py` with PostgreSQL.
- Managed PostgreSQL 16 with encrypted automated backups/PITR if selected.
- Secrets in a managed secret store: session secret, AI/email/backup/export key
  rings, SMTP, LinkedIn and database credentials.
- Off-host encrypted backup destination on an independent failure domain.
- Supervised email worker, backup scheduler, export cleanup and retention
  cleanup; no internal scheduler.
- Structured logs to the deployment log collector; `/health` and `/ready` probes;
  optional authenticated `/metrics` scrape.
- Separate staging environment with a disposable database, mock SMTP sink and
  restore drills.

---

## 15. Outstanding owner decisions

- Hosting provider, production domain, TLS/reverse proxy.
- PostgreSQL hosting and whether managed PITR is required.
- Secret manager, key-ring escrow and rotation cadence.
- Logging/monitoring destination and on-call ownership.
- Worker supervision model.
- RPO/RTO, backup frequency, retention periods, off-host destination,
  cross-region requirements and restore-drill frequency.
- Workspace/account deletion grace periods.
- Export artifact expiration (current technical default 24 hours).
- Business/audit/AI-usage retention periods and legal-hold release authority.
- Whether Admins may download workspace exports.
- SMTP provider, sender domain, SPF/DKIM/DMARC.
- Provider accounts/models/pricing/retention terms; LinkedIn approval and live
  activation.

---

## 16. Production configuration checklist

- [ ] `ENVIRONMENT=production`
- [ ] Strong unique `SECRET_KEY`
- [ ] `SESSION_COOKIE_SECURE=true`
- [ ] Explicit HTTPS `TRUSTED_HOSTS` and `CORS_ORIGINS`
- [ ] `PUBLIC_APP_BASE_URL=https://...`
- [ ] PostgreSQL `DATABASE_URL` with TLS/CA as applicable
- [ ] Pool sizes/timeouts appropriate to database and worker count
- [ ] AI/email/backup/export encryption key rings and active versions
- [ ] SMTP host, TLS mode, credentials, sender and verified domain
- [ ] `EMAIL_DELIVERY_ENABLED=true` only after delivery test
- [ ] Backup storage/off-host destination and restore target
- [ ] `EMAIL_DELIVERY_ENABLED` worker supervision and monitoring
- [ ] `METRICS_TOKEN` if metrics endpoint is enabled; private network boundary
- [ ] Deletion enable/grace and retention policies explicitly approved
- [ ] LinkedIn publishing flags remain false unless separately approved
- [ ] No `.env` or real secrets committed

---

## 17. Production launch checklist

- [ ] Back up the target database and verify restore path.
- [ ] Apply Alembic to `0019`; verify head.
- [ ] Bootstrap first Owner; verify login and email verification.
- [ ] Run `/health` and `/ready`; confirm expected checks and HTTP status.
- [ ] Start/supervise email worker and run a test-sink delivery.
- [ ] Run a real invitation and account-recovery test in a staging environment.
- [ ] Create/verify an encrypted backup and complete a restore drill.
- [ ] Confirm audit/export/download authorization and no-store headers.
- [ ] Confirm worker, backup and retention schedules are externally supervised.
- [ ] Confirm alerts for readiness, email failures, exports, backups and AI
  reservations.
- [ ] Record the release commit, migration head, configuration inventory and
  operator approval.

---

## 18. Rollback and disaster recovery

1. Stop application traffic and record the incident.
2. Preserve logs/audit evidence; do not modify backups.
3. Stop workers where required to prevent duplicate delivery or cleanup.
4. Restore the prior application release only if its schema is compatible; this
   application requires exactly its supported Alembic head.
5. For database recovery, restore the latest verified backup into an isolated
   database, run `backup restore-verify`, check schema/data and use a controlled
   cutover.
6. Recover external key rings/secrets/credentials before declaring recovery.
7. Reconcile deletion requests/holds created after the backup snapshot.
8. Run `/health`/`/ready`, smoke tests and worker checks.
9. Record backup ID, restore target, timestamps, data-loss window and approvals.

No RPO/RTO is promised until the owner and hosting provider define it.

---

## 19. Verification classification

- **Verified by source inspection:** route dependencies, headers, guards,
  worker code, deletion/retention logic, S3 signing structure.
- **Verified by automated test:** full SQLite/PostgreSQL suites, backup/export,
  deletion/holds/retention, security headers, cache, guard, S3 redirect and
  metrics tests.
- **Verified in disposable rehearsal:** PostgreSQL migration/bootstrap/email
  outbox/invite/recovery/exports/backup-restore and production launcher health.
- **Requires remote CI:** GitHub Actions jobs have not run on this commit.
- **Requires external provider configuration:** SMTP, AI, LinkedIn, real S3 and
  managed PostgreSQL.
- **Requires actual production deployment:** TLS/proxy/domain, real monitoring,
  worker supervision and owner-approved policy values.

No security certification, regulatory compliance or production deployment is
claimed.

---

## 20. Exact local verification

- Full SQLite backend: **510 passed, 21 skipped**
- Full PostgreSQL backend: **530 passed, 1 skipped**
- Phase 5H hardening suite: **6 passed, 1 skipped** (symlink creation is
  disallowed in this Windows environment)
- Phase 5G SQLite lifecycle suite: **9 passed**
- Phase 5G CLI suite: **1 passed**
- PostgreSQL Phase 5G suite: **2 passed**
- SQLite migration suite: **6 passed**
- PostgreSQL migration suite: **6 passed**
- Full Playwright: **92 passed**
- Python compileall: passed
- JavaScript syntax: passed
- `pip check`: no broken requirements
- `pip-audit -r requirements.txt`: no known vulnerabilities at audit time
- Alembic head: `0019`
- `git diff --check`: passed
- Original `bd_copilot.db` SHA-256:
  `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`

Skipped tests are PostgreSQL-only suites on the SQLite backend, the
Windows-unavailable symlink test, and PostgreSQL compatibility tests where the
migration URL was not configured. Remote CI remains unverified.
