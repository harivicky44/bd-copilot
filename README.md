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

See `docs/BASELINE.md` for the verified baseline, known limitations and safe next steps.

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
SQLAlchemy (SQLite default / PostgreSQL ready via DATABASE_URL)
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
