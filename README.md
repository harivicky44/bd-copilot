# StressFree BD Copilot v1.0

AI-powered Business Development Operating System built for VFX and Creative Production businesses (Commercial VFX, 3D Asset Creation, Paint & Roto, Animation, AI Production, and VR/XR).

Built around the core BD workflow:
**Target Account → Decision Maker → LinkedIn Relationship → Opportunity → Meeting → Pilot/Test → Client → Revenue**

---

## Quick Start (Single Click)

Double-click `run.bat` in the root folder, or run in your terminal:

```bash
run.bat
```

or with Python:

```bash
python run.py
```

The application will start at **`http://localhost:8000`** and open in your default browser automatically.

On first launch, `run.py` copies the legacy demo database to
`bd_copilot.dev.db`, applies the Alembic migrations to that copy and uses it for
local development. The original `bd_copilot.db` is never migrated in place.

Invitation and account-email workflows require `EMAIL_ENCRYPTION_KEYS` even in
local development; see [Transactional email](#transactional-email) for the
one-line key generator. Without it, invitations fail with an explicit 503 rather
than storing a plaintext link.

---

## Development setup and verification

The repository includes sample data in `bd_copilot.db` for local evaluation. Treat it as demo
data, not live CRM data. Do not commit a `.env` file or a database containing real contact data.

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q
python run.py
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
python run.py
```

Tests use a temporary SQLite database created by `tests/conftest.py`; they must never mutate
`bd_copilot.db`. To refresh the checked-in API contract snapshot:

```powershell
.\.venv\Scripts\python.exe scripts\record_api_contract.py
```

If Node.js is installed, check frontend syntax with:

```powershell
Get-ChildItem frontend\js -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }
```

### Database migrations

Alembic is the only supported schema path; the application refuses to start on
an unmigrated or revision-mismatched database. **Back up `bd_copilot.db` before
doing anything else, and never migrate the original file in place.** Apply
migrations to a verified copy:

```powershell
Copy-Item bd_copilot.db bd_copilot.working-copy.db
$env:DATABASE_URL="sqlite:///./bd_copilot.working-copy.db"
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

Tests create an isolated temporary SQLite database and never touch the original
`bd_copilot.db`.

### Production runtime

PostgreSQL is the supported multi-worker production database. SQLite remains
supported for local development and an intentionally configured single-server
deployment.

1. Install dependencies (`requirements.txt` pins `psycopg` 3).
2. Set `ENVIRONMENT=production`, a unique `SECRET_KEY` of at least 32
   characters, `SESSION_COOKIE_SECURE=true`, explicit HTTPS `CORS_ORIGINS`,
   explicit `TRUSTED_HOSTS`, and `DATABASE_URL`. A raw
   `postgresql://user:password@host/database` URL is normalized to the pinned
   `psycopg` driver.
3. Apply migrations with `alembic -c backend/alembic.ini upgrade head`.
4. On a genuinely fresh database, create the first Owner/workspace with the
   audited bootstrap command. It prompts for a hidden password and never accepts
   one on the command line:

   ```bash
   python -m backend.app.cli bootstrap --operator "deployment-operator"
   ```

   Bootstrap refuses to run if any application data already exists and uses
   PostgreSQL advisory locking or SQLite `BEGIN IMMEDIATE` to prevent concurrent
   initial Owners.
5. Start the production ASGI launcher:

   ```bash
   python run_production.py
   ```

   `run.py` remains the localhost-only development launcher and refuses to run
   with `ENVIRONMENT=production`.
6. Terminate TLS at a trusted reverse proxy. Only peers listed in
   `TRUSTED_PROXY_IPS` may supply `X-Forwarded-For` / `X-Forwarded-Proto`.
   Keep the proxy's Host handling consistent with `TRUSTED_HOSTS`.
7. Probe `GET /health` for liveness and `GET /ready` for database, Alembic
   schema and credential-encryption readiness. Readiness returns HTTP 503 when
   it cannot verify those checks. Neither probe calls an AI provider or
   LinkedIn.

### Transactional email

Invitation, verification, email-change and password-recovery links are delivered
through a durable encrypted outbox. Set `EMAIL_DELIVERY_ENABLED=true` with
`SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, sender details, the canonical HTTPS
`PUBLIC_APP_BASE_URL` and `EMAIL_ENCRYPTION_KEYS`. Production `/ready` fails if
transactional email is required but not fully configured.

`EMAIL_ENCRYPTION_KEYS` is required even when delivery is disabled, because
queued links are always encrypted at rest. Generate a dedicated key for the
environment; do not reuse `AI_CREDENTIAL_ENCRYPTION_KEYS`:

```bash
python -c "import base64,secrets; print('1:'+base64.b64encode(secrets.token_bytes(32)).decode())"
```

Retain old versions in the key ring until pending outbox rows have been drained.

Run the delivery worker as a separate process or scheduled single batch:

```bash
python -m backend.app.cli email-worker
python -m backend.app.cli email-worker --once --limit 20
```

Development and test modes do not contact SMTP; invitation and account email
links are written to the git-ignored `dev_outbox/` directory. The outbox stores
only encrypted payloads and hashes bearer tokens; successful delivery clears the
encrypted payload. See `docs/PHASE_5E_TRANSACTIONAL_EMAIL.md`.

### Encrypted backups and recovery

Database backups are encrypted with the dedicated `BACKUP_ENCRYPTION_KEYS` key
ring. Generate the key the same way as the email key, but do not reuse a key:

```bash
python -c "import base64,secrets; print('1:'+base64.b64encode(secrets.token_bytes(32)).decode())"
```

Create, list, verify and drill a restore:

```bash
python -m backend.app.cli backup create --label "pre-deploy"
python -m backend.app.cli backup list
python -m backend.app.cli backup verify --backup-id <id>
python -m backend.app.cli backup restore-verify --backup-id <id>
```

SQLite backups use SQLite's backup API; PostgreSQL backups use `pg_dump` custom
format. Restore requires a new, explicitly confirmed target and never overwrites
the configured database or the original `bd_copilot.db`.

The default `filesystem` storage is local-only and is **not** independent
off-host disaster recovery. Set `BACKUP_STORAGE_BACKEND=s3` with a compatible
endpoint and bucket for an off-host destination; no provider account is created
by this repository. Pruning is disabled until an owner-approved
`BACKUP_RETENTION_DAYS` policy is configured. See
`docs/PHASE_5F_BACKUP_RECOVERY.md` for the full runbook and unresolved RPO/RTO
decisions.

### Data exports, deletion and retention

Owners can request a complete encrypted workspace export from Settings. Every
authenticated user can request a personal account export. Exports are temporary
encrypted ZIP artifacts, scoped to the requester, expiring, and downloadable
only after rechecking session, membership and workspace context. They exclude
passwords, tokens, credentials and platform operator metadata.

```bash
python -m backend.app.cli exports status
python -m backend.app.cli exports cleanup
python -m backend.app.cli retention status
python -m backend.app.cli retention cleanup --category expired_sessions
python -m backend.app.cli hold list
python -m backend.app.cli deletion preview --scope workspace --workspace-id 1
```

Workspace and account deletion use staged requests. Permanent execution is
disabled by default and requires explicit operator configuration, a non-zero
grace period, confirmation and an operator audit event. Shared CRM records are
never deleted merely because an individual account is erased. See
`docs/PHASE_5G_DATA_LIFECYCLE.md`.

SQLite in production is opt-in and single-worker only:

```dotenv
DATABASE_URL="sqlite:///./bd_copilot.db"
ENVIRONMENT="production"
ALLOW_SQLITE_PRODUCTION=true
WEB_CONCURRENCY=1
```

The default CSP allows inline scripts/styles because the current frontend uses
them extensively; it does not allow `unsafe-eval`. Provider credentials and
LinkedIn tokens still require the `AI_CREDENTIAL_ENCRYPTION_KEYS` key ring.

See `docs/PHASE_5B_PRODUCTION_FOUNDATION.md` for runtime, security, readiness,
logging, PostgreSQL CI and rollback details; `docs/PHASE_5D_ACCOUNT_LIFECYCLE.md`
for first-Owner bootstrap, password/session security and operator account
commands; `docs/PHASE_5E_TRANSACTIONAL_EMAIL.md` for email delivery and account
email workflows; `docs/PHASE_5F_BACKUP_RECOVERY.md` for backup, restore and
disaster-recovery operations; `docs/PHASE_5G_DATA_LIFECYCLE.md` for exports,
deletion, holds and retention; `docs/PHASE_5H_PRODUCTION_RELEASE_READINESS.md`
for the final security/performance audit, deployment rehearsal, blockers and
launch checklist; and `docs/BASELINE.md` for the verified baseline and safe next
steps.

### Supported versions and release checks

- Python 3.12
- PostgreSQL 16
- Node.js 22 for Playwright/JavaScript CI
- SQLite 3 for local and controlled single-server use

`requirements.txt` at the repository root is the single dependency specification.
Provider SDKs and the PostgreSQL driver are pinned; run `pip check` and
`pip-audit -r requirements.txt` before release. The optional aggregate
`/metrics` endpoint is disabled unless `METRICS_TOKEN` is configured and should
only be exposed on a trusted private network or authenticated proxy path.


---

## LinkedIn OpenID Connect (own member account only)

Phase 4B adds a user-owned LinkedIn OIDC connection. It requests only
`openid`, `profile` and `email`; it does not scrape profiles, read connections
or inboxes, use Sales Navigator, post, message or automate LinkedIn actions.

Configure all three deployment values (or leave all blank to show an honest
unavailable state):

```dotenv
LINKEDIN_CLIENT_ID=""
LINKEDIN_CLIENT_SECRET=""
LINKEDIN_REDIRECT_URI="https://your-host/api/integrations/linkedin/callback"
```

The redirect URI must exactly match the LinkedIn developer app. The client
secret remains server-side. Tokens are encrypted with the existing
`AI_CREDENTIAL_ENCRYPTION_KEYS` key ring. The connection is stored per workspace
and user; profile data is fetched on demand and is not stored.

LinkedIn's current web OIDC flow does not advertise PKCE S256, and its ID tokens
currently omit the OIDC nonce. The implementation sends a nonce and always
verifies one when present; `LINKEDIN_REQUIRE_ID_TOKEN_NONCE=true` makes a
missing nonce fatal but will fail against LinkedIn's current tokens. Live
LinkedIn verification requires the LinkedIn app's "Sign In with LinkedIn using
OpenID Connect" product to be enabled and valid credentials to be configured.
No live verification has been performed in this repository. See
`docs/PHASE_4B_LINKEDIN_OIDC_IMPLEMENTATION.md`.

Phase 4C adds user-supplied LinkedIn profile/company URLs to the existing lead
and company records. URLs are validated and normalized without contacting
LinkedIn, included in duplicate review and CSV import, and stored with
field-level provenance. Keeping a CRM record's LinkedIn URL is separate from the
user's own OIDC connection. See `docs/PHASE_4C_LINKEDIN_CRM_ASSOCIATION.md`.

Phase 4D adds an optional, explicitly reviewed LinkedIn member publishing
workflow. It requires the separate Share on LinkedIn product and
`w_member_social`, a second consent flow, a final per-post confirmation and safe
publication metadata. It never publishes automatically. The current default is
**publishing disabled** because official documentation does not explicitly
confirm that the pairwise OIDC `sub` is a Person ID; an operator must verify
that mapping and set `LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=true` before the
server will construct an author URN. See
`docs/PHASE_4D_LINKEDIN_SHARING_IMPLEMENTATION.md`.

Phase 4E hardens and documents the complete LinkedIn integration. It adds
strict Viewer read-only behavior, cross-member/workspace isolation tests,
publishing-OAuth replay and binding checks, atomic token-replacement tests,
stricter article-URL validation, ambiguous-response handling, a working
publishing reauthorization path, no-store AI drafts and uncertain-outcome UI
locking. **Live LinkedIn behavior is still unverified and publishing remains
disabled by default.** See `docs/PHASE_4E_LINKEDIN_READINESS.md` for the final
architecture, security boundaries, remaining external dependencies and the
manual live-activation checklist.

---

## System Architecture

```
Frontend (Modular HTML5 + Vanilla CSS + Vanilla JS)
        │
        ▼ REST API
FastAPI Backend (Python 3.12)
        │
        ▼ ORM Layer
SQLAlchemy (SQLite for local development; PostgreSQL for production)
        │
        ▼ Intelligence & Automation
Nova AI Copilot Engine & Alembic Migrations
```

---

## Approved Navigation & Workspaces

1. **Mission Control (`#mission-control`)**: Answers *"What should I do today?"* — KPI row, 2x5 Pipeline Snapshot, Business Goals with progress tracking, Action Items, and Nova Morning Brief.
2. **Relationships (`#relationships`)**: Answers *"How do I move this person forward?"* — Lead list with filters (`In Conversation`, `Follow-up`, `Connected`, `Pending`), Lead Header with editable stage, AI Relationship Summary, Recent Activity timeline, and Nova Outreach Drafter.
3. **Accounts (`#accounts`)**: Answers *"Is this company worth pursuing, and how should I win it?"* — Account list, Company Header with editable **Company Code**, Account Health Score, Business Fit Matrix (Traditional VFX, 3D Assets, AI Commercials, Animation, VR/XR), Top Opportunity Areas, Key Decision Makers table, and Active Opportunities.
4. **Nova Intelligence (`#intelligence`)**: Answers *"What opportunities or important signals am I missing?"* — Today's Intelligence brief, Live Studio Hiring Signals, Opportunity Radar ranking target accounts, and Natural Language AI search.
5. **Reports & Performance (`#reports`)**: Answers *"How am I performing?"* — Monthly overview KPIs ($14,200 / $20,000, 71%), Pipeline Funnel, Engagement comparison (LinkedIn vs Email), Top Regions, Top Services, 6-Month Monthly Trend chart, Nova Monthly Analysis, and detailed drill-down drawers.
6. **Workspace Settings (`#settings`)**: Answers *"How do I configure the system?"* — Card-based configuration for Profile, Business Goals, Target Markets, Service Portfolio, Pipeline Stages, Nova AI preferences, Integrations, and CSV Import/Export with duplicate detection.
7. **Nova Copilot (Right Dock Panel)**: Global context-aware assistant generating custom connection notes, first messages, follow-up messages, email pitches, meeting agendas, and company dossiers.

---

## API Documentation

When the server is running, visit **`http://localhost:8000/docs`** for interactive Swagger API documentation.
