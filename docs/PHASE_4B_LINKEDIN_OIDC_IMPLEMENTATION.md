# Phase 4B - LinkedIn OpenID Connect Own-Member Connection

**Status:** implemented and tested with mocked LinkedIn protocol responses.
**Live LinkedIn verification:** **not performed and still pending.** No real
LinkedIn developer credentials, approved product activation or member account
were used.

**Implementation date:** 2026-11-28.

**Baseline:** Phase 3F accepted (`e005efd`, `bd0b99e`), Phase 4A audit
(`450c55e`), Alembic head `0013`, backend **307 passed**, browser **67 passed**.

## 1. Scope

Phase 4B adds one narrow capability: an already authenticated BD_Copilot user
can connect their own LinkedIn member account to the selected workspace using
LinkedIn's self-service **Sign In with LinkedIn using OpenID Connect** product.

Requested scopes are exactly:

- `openid`
- `profile`
- `email`

The connection is **not** a BD_Copilot login method. It does not match users by
LinkedIn email, change the BD_Copilot email, merge accounts or claim real-world
identity verification. LinkedIn's own documentation states that OIDC does not
verify member identities.

### Explicit non-goals

Phase 4B does **not** implement or call:

- profile/page scraping, browser extensions, DOM extraction or content scripts;
- Connections API, inbox/message scraping or automated messaging;
- automated connection requests, posting or engagement automation;
- Sales Navigator, SNAP, CRM Sync or Advanced Plus features;
- Marketing, Community Management, organization pages or Lead Sync;
- prospect lookup, profile enrichment or automatic Lead/Company creation;
- LinkedIn OAuth as a sign-in/sign-up mechanism for BD_Copilot;
- remote token revocation (no documented public revocation endpoint was
  confirmed).

Manual CRM entry, consented CSV import and every existing CRM workflow remain
fully usable without LinkedIn.

## 2. Official protocol facts used

Checked against the live official discovery document and LinkedIn/Microsoft
Learn documentation on 2026-11-28:

```json
{
  "issuer": "https://www.linkedin.com/oauth",
  "authorization_endpoint": "https://www.linkedin.com/oauth/v2/authorization",
  "token_endpoint": "https://www.linkedin.com/oauth/v2/accessToken",
  "userinfo_endpoint": "https://api.linkedin.com/v2/userinfo",
  "jwks_uri": "https://www.linkedin.com/oauth/openid/jwks",
  "response_types_supported": ["code"],
  "subject_types_supported": ["pairwise"],
  "id_token_signing_alg_values_supported": ["RS256"],
  "scopes_supported": ["openid", "profile", "email"]
}
```

Important provider deviations:

1. **Issuer.** Older LinkedIn documentation shows
   `https://www.linkedin.com`; the current discovery document returns
   `https://www.linkedin.com/oauth`. The implementation requires the discovery
   issuer exactly and rejects the old value.
2. **Nonce.** LinkedIn currently omits the OIDC `nonce` claim from its ID
   tokens even when the authorization request includes one. A nonce that is
   present is always verified. By default, absence is accepted only because the
   ID token is read directly from the server-to-server token response, while
   server-side single-use state and client authentication remain mandatory.
   `LINKEDIN_REQUIRE_ID_TOKEN_NONCE=true` makes absence fatal, but this will
   fail against LinkedIn's current tokens.
3. **PKCE.** LinkedIn's current web OIDC flow does not advertise
   `code_challenge_methods_supported` and community reports indicate that the
   token endpoint may reject `code_verifier`. The S256 implementation exists
   behind `LINKEDIN_PKCE_ENABLED` but defaults to **false**. Enable it only if
   LinkedIn explicitly supports PKCE for this application; otherwise the live
   flow can fail at token exchange.
4. **Refresh grants.** A refresh token is encrypted and stored if LinkedIn
   returns one, but Phase 4B does not perform background refresh. Expired access
   grants require a new authorization flow.
5. **Expiry.** The access-token expiry is calculated only from the provider's
   `expires_in`. There is no hardcoded 60-day fallback. If LinkedIn omits the
   value, the connection displays an unknown expiry and stays usable until the
   provider rejects it.

## 3. Files and architecture

### Backend

- `backend/app/config.py`
  - deployment-level `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET`,
    `LINKEDIN_REDIRECT_URI`;
  - all-or-none configuration validation;
  - HTTPS redirect validation outside local development;
  - `LINKEDIN_PKCE_ENABLED` and `LINKEDIN_REQUIRE_ID_TOKEN_NONCE`;
  - no secret is stored in the database or returned by an API.
- `backend/app/models/models.py`
  - `LinkedInOAuthTransaction`;
  - `LinkedInConnection`.
- `backend/alembic/versions/0014_linkedin_oidc_connections.py`
  - creates both tables, constraints and indexes;
  - no CRM row is created, linked or rewritten.
- `backend/app/ai/credentials.py`
  - generic AES-256-GCM `encrypt_bound_text` / `decrypt_bound_text` helpers;
  - existing workspace AI credential behavior is unchanged.
- `backend/app/services/linkedin_oidc.py`
  - official discovery fetch/validation;
  - JWKS cache and key-rotation retry;
  - RS256 signature verification with `cryptography` (no new dependency);
  - exact issuer/audience/time/nonce checks;
  - token exchange and own-member userinfo validation.
- `backend/app/services/linkedin_connections.py`
  - state hashing, transaction creation/claiming, AAD, token encryption,
    conflict policy and expiry derivation.
- `backend/app/routes/linkedin_integrations.py`
  - status, connect, callback, profile and disconnect endpoints;
  - session/workspace/user binding and audit events.
- `backend/app/schemas/linkedin.py`
  - explicit request/response models.
- `backend/app/main.py`
  - router registration and migrated-schema guard for the two new tables.
- `backend/app/auth/roles.py`
  - `integrations.connect_self` for Owner, Admin, Manager and Member;
  - Viewer remains read-only.

### Frontend

- `frontend/js/api.js`
  - status, connect, profile and disconnect API methods.
- `frontend/js/pages/settings.js`
  - truthful Integrations drawer states;
  - scope/consent disclosure and version;
  - required consent checkbox;
  - OAuth navigation only to `https://www.linkedin.com`;
  - connected/expired/unavailable/not-connected rendering;
  - on-demand own profile display;
  - local disconnect confirmation with the no-remote-revocation warning;
  - callback result notices.

### Tests and configuration

- `tests/test_phase_4b_linkedin.py` - 25 mocked backend tests, including the
  real token-exchange and userinfo parsers through an `httpx` mock transport.
- `tests/test_migrations.py` - head `0014` and new-table/column assertions.
- `tests/conftest.py` - fake deployment values and generated test key ring.
- `e2e/tests/linkedin-integration.spec.js` - 5 browser tests with mocked API
  responses.
- `e2e/tests/nova.spec.js` - updated integration-status assertion.
- `.env.example`, `README.md` - deployment and limitation documentation.

## 4. Database design

### `linkedin_oauth_transactions`

A short-lived, single-use transaction bound to the exact user, workspace and
BD_Copilot session:

- `state_hash`: SHA-256 of the browser-visible state; raw state is never stored;
- `nonce`: generated and sent to LinkedIn;
- `code_verifier_encrypted` + `code_verifier_key_version`: only when PKCE is
  enabled, encrypted with AAD
  `bd-copilot:linkedin-oauth:v1:{workspace}:{user}:{transaction}:code-verifier`;
- `client_id`, `redirect_uri` and scopes frozen at authorization time;
- `consent_version`, `consented_at`;
- `status`: `pending`, `processing`, `completed`, `denied`, `failed`,
  `conflict`, `expired` or `superseded`;
- ten-minute expiry and consumed timestamp.

The callback atomically updates `pending -> processing` with a conditional SQL
update, so a replayed or concurrently reused state cannot complete twice.

### `linkedin_connections`

One optional connection per workspace user and one pairwise subject per
workspace:

- `workspace_id`, `user_id`, `provider_subject` (pairwise `sub`);
- granted scopes, token type, `consent_version`, `consented_at`, `connected_at`;
- encrypted access grant and optional encrypted refresh grant with independent
  key versions;
- provider-derived access/refresh expiry timestamps;
- last on-demand profile verification timestamp.

AAD for the access grant:

```text
bd-copilot:linkedin-connection:v1:{workspace}:{user}:{connection}:access-token
```

The refresh grant uses the same construction with `refresh-token`. Copying a
row to another workspace/user or swapping grant fields fails authentication.

No ID token, name, email, locale, profile picture or other profile claim is
stored. The frontend only receives profile data from the explicit on-demand
endpoint.

## 5. OAuth flow and security controls

### Initiation - `POST /api/integrations/linkedin/connect`

Requires an authenticated session, an active selected workspace, an active
membership and the `integrations.connect_self` permission. The request must
include CSRF protection, `consent_accepted=true` and the current disclosure
version.

The server:

1. confirms LinkedIn configuration and server credential encryption are
   available;
2. fetches and validates the official discovery document;
3. generates a cryptographic state, OIDC nonce and optional PKCE verifier;
4. persists only the state hash and encrypted verifier;
5. returns an authorization URL using exactly `openid profile email`;
6. never returns the client secret.

### Callback - `GET /api/integrations/linkedin/callback`

The browser returns to the same application with the session cookie. The
callback:

1. requires an authenticated session and active workspace;
2. finds the transaction by state hash;
3. requires exact `workspace_id`, `user_id` and `session_id` match;
4. rejects consumed, expired or superseded transactions;
5. atomically claims the transaction once;
6. handles `access_denied` and provider errors without creating a connection;
7. exchanges the code server-to-server with the client secret;
8. validates the ID token signature, RS256 algorithm, key id, exact discovery
   issuer, audience/authorized party, expiry, issued-at, optional not-before and
   nonce;
9. enforces the duplicate/conflict policy;
10. encrypts the grants and commits the connection with an audit event;
11. redirects to `/#settings?linkedin=<truthful-result>`.

No token, code, ID token, state, nonce or provider error body is logged or
placed in audit metadata.

### Duplicate and pairwise-subject policy

- Same workspace + same user + same pairwise `sub`: reauthorization replaces
  the encrypted grants and updates `connected_at`; no duplicate row.
- Same workspace + same user + different `sub`: **conflict**; the user must
  disconnect first.
- Same workspace + another user + same `sub`: **conflict**; no ownership
  transfer occurs.
- Different workspace + same `sub`: allowed, because the connection is
  workspace-scoped and the subject is pairwise.
- LinkedIn email is never used to match BD_Copilot users.

### Profile - `GET /api/integrations/linkedin/profile`

Fetches `https://api.linkedin.com/v2/userinfo` with the decrypted access token
only when the user explicitly requests it. The returned `sub` must match the
connected subject. Profile values are typed/validated, returned as untrusted
plain data and not persisted. A 401/403 or subject mismatch marks the grant
expired so the UI asks for reauthorization.

### Disconnect - `DELETE /api/integrations/linkedin/connection`

User-owned and workspace-scoped. It cancels pending authorization transactions,
deletes the encrypted local connection row and writes an audit event. It does
**not** call LinkedIn revocation and says so explicitly. The user can also
remove the application's access in LinkedIn settings.

## 6. API summary

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/integrations/linkedin/status` | Truthful state, scopes, disclosure and connection metadata |
| `POST` | `/api/integrations/linkedin/connect` | Consent-bound authorization URL |
| `GET` | `/api/integrations/linkedin/callback` | State/nonce/code validation and encrypted connection |
| `GET` | `/api/integrations/linkedin/profile` | On-demand own-member userinfo |
| `DELETE` | `/api/integrations/linkedin/connection` | Local disconnect/delete |

All responses use `Cache-Control: no-store`; the callback redirect also sets
`Referrer-Policy: no-referrer`.

## 7. Audit events

- `linkedin.oauth_started`
- `linkedin.connected`
- `linkedin.reconnected`
- `linkedin.connect_failed`
- `linkedin.connect_conflict`
- `linkedin.callback_rejected`
- `linkedin.oauth_declined`
- `linkedin.profile_fetched`
- `linkedin.profile_fetch_failed`
- `linkedin.disconnected`

Metadata is limited to normalized error codes, scopes, consent version,
nonce-echo flag, expiry and whether remote revocation occurred. Tests assert
that access/refresh tokens, ID tokens, codes, raw state, nonce values, profile
values, picture URLs, emails and client secrets never appear.

## 8. Checks run

### Backend

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Result: **332 passed** in 147.63s.

### Browser

```powershell
$env:BD_E2E_PYTHON='C:\Users\LOQ\Downloads\LinkedInTool\BD_Copilot\.venv\Scripts\python.exe'
node e2e\node_modules\@playwright\test\cli.js test
```

Result: **72 passed** in 4.4 minutes.

### JavaScript syntax

```powershell
node --check frontend/js/pages/settings.js
node --check frontend/js/api.js
```

Result: both passed.

### Migrations

`tests/test_migrations.py` proves:

- fresh database head is `0014`;
- both LinkedIn tables exist with the expected columns;
- no profile/name/email/picture columns exist in `linkedin_connections`;
- legacy upgrade preserves existing CRM IDs and rows;
- foreign-key checks are clean.

## 9. Enabling live verification

1. In the LinkedIn Developer Portal, create/select the application and request
   **Sign In with LinkedIn using OpenID Connect**. Do not add products that this
   phase does not use.
2. Register the exact callback URL:
   `https://<host>/api/integrations/linkedin/callback`.
3. Put the client id, client secret and redirect URI in the deployment secret
   store or local `.env`; never commit them.
4. Keep `LINKEDIN_PKCE_ENABLED=false` unless LinkedIn confirms PKCE support for
   the app.
5. Keep `LINKEDIN_REQUIRE_ID_TOKEN_NONCE=false` for LinkedIn's current tokens.
   A nonce that is present is still validated.
6. Ensure `AI_CREDENTIAL_ENCRYPTION_KEYS` is configured and backed up.
7. Apply Alembic `0014` to a **backed-up copy** first.
8. Sign in to BD_Copilot, select the workspace, open Settings > Integrations,
   review the disclosure, consent and complete the LinkedIn flow.
9. Verify the status shows the provider-returned expiry and scopes, fetch the
   own profile on demand, then disconnect and confirm the local row is gone.
10. Confirm audit events contain no secret or profile values.

Until those steps are completed against real LinkedIn credentials, the
capability must be described as **implemented with mocked verification**, not
live or connected.

## 10. Known limitations and follow-up

- Live OIDC product activation, token exchange, JWKS signature verification and
  userinfo remain unverified against real LinkedIn.
- LinkedIn omits the nonce; strict nonce enforcement would currently break the
  flow. The default accepts absence only for the server-to-server token
  response path while retaining state, PKCE-if-enabled and client secret.
- LinkedIn does not advertise PKCE for the current web flow; the S256 path is
  implemented but disabled by default.
- No background refresh flow is implemented. Refresh grants are stored if
  returned, but expiry requires reauthorization.
- No remote revocation call is made. Local deletion is explicit and audited;
  users must also revoke access in LinkedIn settings if desired.
- Membership suspension/removal does not yet delete dormant LinkedIn
  connections. Access is already blocked by active-membership checks, but a
  lifecycle cleanup should be added in a later phase.
- The application stores a pairwise `sub` but never displays it, matches users
  by it across workspaces or treats it as a real-world identity.
- No prospect lookup, CRM enrichment, profile cache, Lead/Company creation,
  messaging, posting, Sales Navigator, Marketing, Community Management, Lead
  Sync or extension capability exists.

## 11. Environment and migration steps for the operator

```powershell
# Back up the existing database first. Do not migrate the original in place
# without a verified copy.
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

Then set the three LinkedIn values and the existing encryption key ring in the
deployment environment and restart the server. The application intentionally
refuses to start with a partially configured LinkedIn trio.

## 12. Commit

Phase 4B implementation commit: **8323ce9** (`feat: add phase 4b linkedin oidc
connection`). The additional protocol-parser tests and deterministic browser
test harness were added in a follow-up test commit. Documentation commits
contain this file.
