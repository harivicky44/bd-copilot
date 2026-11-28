# Phase 4E - LinkedIn Integration Hardening and Readiness

**Status:** engineering hardening complete. All LinkedIn provider responses in
the automated tests are mocked. **No live LinkedIn connection, account, token,
profile request or publication was used or verified.**

**Date:** 2026-11-28.

**Baseline:** Phase 4D implementation `27285c0`, documentation `0cd333c`,
Alembic head `0016`, backend **386 passed**, browser **83 passed**.

**Phase 4E result:** Alembic head remains `0016` (no schema change), backend
**400 passed**, browser **87 passed**, selected LinkedIn/migration suites **98
passed**. The original development database hash remains unchanged.

## 1. Scope and audit method

Phase 4E reviewed the actual implementation rather than relying on earlier
summaries:

- Phase 4A capability audit and policy boundaries.
- Phase 4B OIDC connection, callback, encryption and session code.
- Phase 4C user-supplied CRM URL and provenance behavior.
- Phase 4D scope expansion, publishing service, publication history and UI.
- Authentication, session, CSRF, workspace membership, role permission, audit,
  invitation and credential-encryption services.
- Existing Phase 4B/4C/4D backend tests, migration tests and Playwright tests.
- `.env.example`, README and operational instructions.

No additional LinkedIn capability was added. No live LinkedIn operation,
developer application, credential or account was created or requested.

## 2. Final architecture

### Deployment

- One deployment-level LinkedIn developer application.
- `LINKEDIN_CLIENT_ID` and `LINKEDIN_CLIENT_SECRET` remain server-side
  environment values and are never stored in the workspace database or returned
  to the browser.
- One exact OIDC redirect URI is registered in `.env` and in the LinkedIn
  application.
- LinkedIn OIDC configuration remains optional. When it is absent or
  incomplete, the UI reports an unavailable state and no authorization starts.

### Persistence

`linkedin_oauth_transactions`

- Short-lived single-use authorization transaction.
- Bound to the workspace, BD_Copilot user, BD_Copilot session and purpose
  (`connect` or `publishing_scope`).
- Stores only the SHA-256 hash of the browser-visible state, plus the nonce and
  optional encrypted PKCE verifier.
- Frozen client ID, redirect URI, requested scopes and consent version.
- Ten-minute expiry and consumed timestamp.

`linkedin_connections`

- One optional connection per workspace user.
- At most one connection for the same pairwise LinkedIn subject within one
  workspace.
- Encrypted access grant and optional encrypted refresh grant.
- AES-256-GCM AAD binds each grant to the exact workspace, user, connection and
  grant field.
- Stores scopes, expiry, consent timestamps, last on-demand verification and
  local publishing permission state. It does not store ID tokens or profile
  claims.

`linkedin_post_publications`

- Metadata-only record of each explicitly confirmed publishing attempt.
- Stores workspace/user/connection IDs, idempotency key, content SHA-256,
  content length, article presence, article host, article-URL SHA-256,
  visibility, state, provider status/post identifier and error code.
- Does not store post text, the full article URL, access tokens, authorization
  codes, request headers or full provider responses.

No Phase 4E migration was required.

## 3. OIDC connection flow

`POST /api/integrations/linkedin/connect`

1. Requires an authenticated session, active selected workspace, active
   membership, CSRF protection and `integrations.connect_self`.
2. Requires the current LinkedIn disclosure version and explicit consent.
3. Confirms deployment OIDC configuration and server credential encryption.
4. Fetches and validates the official discovery document.
5. Creates a `connect` transaction bound to the workspace, user, session, state
   hash, nonce and optional PKCE verifier.
6. Redirects to the official LinkedIn authorization endpoint with only
   `openid profile email`.

`GET /api/integrations/linkedin/callback`

1. Looks up the transaction by state hash.
2. Rejects unknown, expired, consumed, replayed, foreign-workspace,
   foreign-user or foreign-session states.
3. Atomically claims `pending -> processing`.
4. Exchanges the code, validates the ID token signature/issuer/audience/time and
   verifies the provider subject.
5. Encrypts and stores the grants, or rolls the transaction back on failure.
6. Redirects to a fixed settings result code. No token, code or provider error
   body is placed in the redirect.

## 4. Publishing authorization flow

Publishing permission is never requested by ordinary OIDC connection.

`POST /api/integrations/linkedin/publishing/authorize`

1. Requires the same authenticated/member/CSRF/role controls.
2. Requires separate publishing disclosure consent and consent version.
3. Requires both deployment gates:
   - `LINKEDIN_SHARE_PRODUCT_ENABLED=true`
   - `LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=true`
4. Requires an existing connection owned by the authenticated user in the
   active workspace.
5. Creates a separate `publishing_scope` transaction bound to that connection.
6. Requests `openid profile email w_member_social`.

The callback accepts the expansion only when:

- the state/session/workspace/user matches;
- the connection still belongs to that same user and workspace;
- the ID-token subject exactly matches the connection subject;
- the token response actually grants all four requested scopes;
- credential encryption succeeds.

The new grants replace the old grants only after all checks pass. Encryption is
performed before any row mutation, so an encryption failure cannot persist a new
scope set over an old access token.

On denial, missing code, invalid scope, provider failure, subject mismatch or
encryption failure, the old connection is not replaced. The server checks the
old access token on demand and reports whether the existing connection is
usable, needs reconnection or could not be verified.

Reauthorization is permitted even when publishing is already available. This is
the supported path when ordinary OIDC reconnect is blocked because an active
`w_member_social` scope must not be downgraded.

## 5. Publishing request lifecycle

`POST /api/integrations/linkedin/publishing/posts`

1. Requires `integrations.connect_self`, so a Viewer is denied.
2. Requires `confirm_publish=true` and a fresh idempotency key.
3. Resolves the connection only from the authenticated user and active
   workspace.
4. Recomputes capability server-side. The request is refused unless:
   - OIDC is configured and encryption is ready;
   - Share publishing is enabled by the operator;
   - the Person-ID mapping is explicitly trusted;
   - the connection is not expired or locally revoked;
   - the stored token scopes include `w_member_social`;
   - the server-side Person URN passes strict validation.
5. Validates commentary (non-blank, maximum 3000 characters, no unsupported
   control characters), article URL and visibility.
6. Resolves the author URN only from the stored authenticated connection. The
   request schema rejects extra `author`, `person_urn`, `connection_id`,
   `user_id` or `workspace_id` fields.
7. Creates one `pending` publication row inside a unique
   `(workspace, user, idempotency_key)` constraint.
8. Decrypts only the connection's own access token.
9. Sends one documented request:

```http
POST https://api.linkedin.com/v2/ugcPosts
Authorization: Bearer <member token>
X-Restli-Protocol-Version: 2.0.0
Content-Type: application/json
```

No `LinkedIn-Version` header is invented for this legacy documented endpoint.
The request is not retried.

10. Marks the publication `published` only for a confirmed `201` response.
    A missing/unsafe post identifier produces an honest success message without
    inventing an identifier.
11. Records safe audit metadata and returns the real state.

A repeated idempotency key is accepted only when the content digest, article
presence, article-URL digest and visibility all match the original request.
Otherwise the API returns `409 idempotency_key_conflict`.

## 6. Identity resolution - strict fail-closed gate

Publishing remains disabled unless **all** of the following are true:

1. `LINKEDIN_SHARE_PRODUCT_ENABLED=true` is explicitly set by an operator.
2. `LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=true` is explicitly set by an operator.
3. The member has a stored encrypted connection in this workspace.
4. The stored subject is a non-empty, documented-format Person ID.
5. The connection carries `w_member_social` from a verified token response.
6. The access token is not expired and local publishing permission is not
   revoked.

The server never accepts a Person URN from the browser. The URN is constructed
server-side as `urn:li:person:{stored_subject}` only after explicit operator
confirmation. A successful OIDC login alone does not enable publishing.

If either gate is false, the status is unavailable/product-not-enabled and the
publish endpoint fails before any LinkedIn call. Both flags default to `false`.

### External verification required before enabling the identity gate

The official public documentation reviewed in Phase 4D does not explicitly state
that the pairwise OIDC `sub` is a Person ID. Before setting
`LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=true`, the operator must obtain
authoritative confirmation from LinkedIn for this application, or perform a
controlled live verification that proves:

- the authenticated member's OIDC `sub` is accepted by LinkedIn as
  `urn:li:person:{sub}` for the Share API;
- the URN identifies that same authenticated member;
- the URN is not another member, organization or application-scoped value.

If this cannot be established, keep the flag false. Publishing must remain
unavailable.

## 7. Permission and tenancy model

### Role permissions relevant to LinkedIn

| Role | Read own LinkedIn status | Connect own account | Authorize own publishing | Publish own post | Read own publication history |
|---|---|---|---|---|---|
| Owner | Yes | Yes | Yes | Yes | Yes |
| Admin | Yes | Yes | Yes | Yes | Yes |
| Manager | Yes | Yes | Yes | Yes | Yes |
| Member | Yes | Yes | Yes | Yes | Yes |
| Viewer | Yes (read-only) | No | No | No | No |

A Viewer's publishing status explicitly reports `read_only`; `can_authorize`
and `can_publish` are false, and every mutation/history endpoint returns 403.

### Ownership rules

- A connection belongs to exactly one BD_Copilot user in one workspace.
- Owners, Admins and Managers have no special right to another member's
  LinkedIn connection, token, status or publishing history.
- There is no connection-sharing capability in this phase.
- Publishing always uses the authenticated member's own connection.
- Publication history is filtered by both active workspace and authenticated
  user.
- A Viewer can read their own status only; no mutation is permitted.
- Suspended or removed members fail workspace-context authorization and their
  local LinkedIn connection and pending authorizations are cleaned up for that
  workspace. Other workspaces and their data are untouched.
- Ownership transfer does not transfer or expose another user's LinkedIn
  connection. Connections remain user-owned.
- Workspace switching changes the active workspace server-side; a connection
  from Workspace A is not returned or used in Workspace B.

## 8. Security findings and Phase 4E fixes

### 8.1 Viewer status was misleading

Previously the backend zeroed `can_publish` for a Viewer but left the state and
message saying publishing was available. The status now reports a truthful
`read_only` state and an explicit role-denial message, with matching UI badge.

### 8.2 Untrusted identity fields were silently ignored

The publish request previously ignored extra fields. It now uses
`extra="forbid"`, so an attempt to supply an `author`/`person_urn`/connection ID
is rejected with 422 before any publishing step. The outbound author still comes
only from the stored connection.

### 8.3 Article URL host-validation bypasses

Trailing-dot hosts (`localhost.`, `127.0.0.1.`), `.localhost` subdomains,
unspecified addresses and backslash host-confusion forms could bypass the prior
public-host checks. The validator now normalizes trailing dots, rejects
localhost/local forms, unspecified addresses and backslashes.

### 8.4 Unexpected success responses were treated as definitive failure

A provider `200`, `202`, `204`, `3xx`, `408` or `425` was not a confirmed
publication but was previously normalized as a deterministic failure. Those
responses are now classified as **unknown outcome**, so the user is instructed
to check LinkedIn instead of being encouraged to retry.

### 8.5 Publishing endpoint trusted any injected client result

The endpoint now requires the publishing client to report status `201` before
marking a publication successful. Any other result is recorded as
`unknown_outcome` and never as published.

### 8.6 AI draft response could be cached

`POST /publishing/draft` now returns `Cache-Control: no-store` and related
no-cache headers, like the LinkedIn status/profile/publish endpoints.

### 8.7 Existing publishing authorization had no reauthorization path

Ordinary reconnect is correctly blocked while `w_member_social` is active, but
the publishing status previously returned `can_authorize=false` even when
permission was already present. The user was told to reauthorize without a
working control. `can_authorize` now remains true for an eligible connection,
and the UI presents a clearly labelled **Reauthorize LinkedIn Publishing**
consent block.

### 8.8 Uncertain-outcome warning and drafts persisted across unsafe boundaries

- The uncertain-outcome lock is now retained when the publishing drawer is
  reopened in the same page session. It is cleared only by the explicit
  "I checked LinkedIn" action or a successful publish.
- The workspace switcher clears the in-memory LinkedIn draft, status, history
  and uncertain-outcome state, so a draft from one workspace cannot appear in
  another.
- The preview and submitted text use the same trimmed content, so the final
  confirmation describes what is sent to the backend.

## 9. Failure handling

| Condition | Application behavior |
|---|---|
| Invalid/blank text, bad URL, invalid visibility | 422 before any provider call |
| Missing final confirmation | 422 before any provider call |
| Extra author/connection fields | 422 by strict request schema |
| No connection / another member's connection | 409, no token use |
| Viewer or missing permission | 403, no token use |
| Product or identity gate disabled | 409/truthful unavailable state, no call |
| Missing `w_member_social` | requires separate authorization |
| Expired access grant | requires reauthorization; no call |
| Locally revoked permission | blocked until explicit reauthorization |
| Duplicate idempotency replay | same-result replay only when payload matches |
| Same key with different payload | 409 conflict, no call |
| 400/404/409/422 provider rejection | failed, no automatic retry |
| 401/403 provider response | local publishing permission marked revoked |
| 429 rate limit | 429 with sanitized Retry-After; no automatic retry |
| Timeout / transport error / 408 / 425 / 5xx | unknown outcome, no retry |
| Unexpected 2xx or 3xx | unknown outcome, no retry |
| Non-201 client result | unknown outcome, not published |
| Response too large | unknown outcome, not published |
| Encryption/decryption failure | failed closed; no plaintext fallback |

An ambiguous outcome never triggers an automatic provider retry. The user sees a
warning to check LinkedIn; the same idempotency key cannot be replayed as a new
post.

## 10. Privacy and audit

Audit actions include:

- `linkedin.sharing_permission_requested`
- `linkedin.sharing_permission_granted`
- `linkedin.sharing_permission_denied`
- `linkedin.post_publish_requested`
- `linkedin.post_published`
- `linkedin.post_publish_failed`
- `linkedin.post_publish_unknown_outcome`
- `linkedin.sharing_permission_removed`
- connection/disconnect/cleanup and callback-rejection events

Audit metadata is limited to workspace, actor, connection/publication IDs,
scopes, consent version, outcome, safe provider status, post ID, content length,
article host and visibility. It contains no access token, refresh token,
authorization code, request header, post text, full article URL, full provider
body or profile payload.

A bounded provider error `message` may be displayed to the authenticated user
for a deterministic rejection. It is not written to audit or publication rows,
and the UI renders it as text, never HTML.

## 11. Nova safety

Nova's LinkedIn post drafting remains a separate capability:

- Requires the user's own connection with active publishing permission.
- Requires `ai.use` and `integrations.connect_self`.
- Sends only the user's explicit brief; no CRM records are attached.
- Uses the existing multi-provider Nova pipeline and workspace model policy.
- Returns an editable plain-text draft.
- Creates no publication row and cannot call the LinkedIn publishing client.
- Never bypasses preview, final confirmation or the explicit Publish action.
- Does not claim the draft was published or externally verified.

## 12. Environment configuration

Keep these defaults unchanged:

```dotenv
LINKEDIN_SHARE_PRODUCT_ENABLED=false
LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=false
LINKEDIN_PKCE_ENABLED=false
LINKEDIN_REQUIRE_ID_TOKEN_NONCE=false
```

Also required for a live deployment:

```dotenv
LINKEDIN_CLIENT_ID=""
LINKEDIN_CLIENT_SECRET=""
LINKEDIN_REDIRECT_URI="https://your-host/api/integrations/linkedin/callback"
AI_CREDENTIAL_ENCRYPTION_KEYS="<version>:<base64 key>"
AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION="<version>"
```

Do not enable either publishing flag merely to test the UI. The application has
truthful unavailable states for that purpose.

## 13. Test evidence

### Backend

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_phase_4b_linkedin.py tests\test_phase_4c_linkedin_crm.py tests\test_phase_4d_linkedin_publishing.py tests\test_migrations.py -q
```

Result: **98 passed** in 48.08s.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Result: **400 passed** in 166.34s.

### Browser

```powershell
$env:BD_E2E_PYTHON='C:\Users\LOQ\Downloads\LinkedInTool\BD_Copilot\.venv\Scripts\python.exe'
node e2e\node_modules\@playwright\test\cli.js test
```

Result: **87 passed** in 5.5 minutes.

### Migration tests

- **5 passed**.
- Fresh and legacy databases reach Alembic head `0016`.
- No Phase 4E schema change.

### Syntax and compilation

- `node --check` passed for `frontend/js/api.js`, `frontend/js/app.js`,
  `frontend/js/pages/settings.js` and `e2e/tests/linkedin-publishing.spec.js`.
- Python `compileall` passed.
- `git diff --check` reported no whitespace errors.

### Original database

`bd_copilot.db` was not migrated, opened for mutation or replaced. SHA-256:

`C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`

## 14. Coverage added in Phase 4E

Backend coverage now includes:

- publishing CSRF denial;
- Viewer read-only status and denial of authorize/publish/history/remove/draft;
- cross-member token, author URN and history isolation;
- rejected injected author/connection fields;
- cross-workspace publication-history isolation;
- workspace switching cannot expose another workspace's connection;
- publishing OAuth session binding, replay and expiry;
- wrong publishing-transaction connection binding;
- subject mismatch during publishing authorization;
- encryption failure during callback token replacement;
- missing, empty, invalid and untrusted identity values;
- localhost/private URL bypass attempts and backslash host confusion;
- real HTTP client transport failure and unexpected 2xx/3xx/408/425 responses;
- endpoint refusal to mark a non-201 client result as published;
- provider messages not written to audit metadata;
- AI draft no-store behavior;
- disconnect removes the local grant while preserving metadata-only history;
- Nova drafting without any publishing call.

Browser coverage now includes:

- Viewer cannot enable, compose or publish;
- reauthorization of an existing publishing grant with explicit consent;
- honest publishing-denial callback message and drawer reopening;
- uncertain-outcome lock retained across drawer reopen;
- draft isolation across workspace switching;
- preview and submitted text trimming;
- existing product/identity/expiry/revocation/confirmation/timeout/Nova tests.

## 15. Readiness classification

### 1. Implemented and automatically tested

- OIDC own-member connection, callback validation, encryption and disconnect.
- Separate `w_member_social` authorization lifecycle.
- Publishing capability gating, request validation, idempotency and safe history.
- Member-only ownership, Viewer denial, workspace/user isolation.
- CSRF, session, role, membership, token-encryption and audit behavior.
- Mocked success, rejection, rate-limit, timeout, transport, unexpected-status
  and ambiguous-outcome handling.
- Frontend status, consent, preview, confirmation, error and history states.
- Nova draft separation.

### 2. Tested only with mocked provider responses

- Every LinkedIn OIDC, token-exchange, userinfo and UGC response.
- All success and failure states of the publishing client.
- No real LinkedIn HTTP request was made by the automated suites.

### 3. Requires LinkedIn Developer Portal configuration

- A LinkedIn developer application owned by the deploying organization.
- "Sign In with LinkedIn using OpenID Connect" product.
- "Share on LinkedIn" product.
- `w_member_social` provisioning.
- Exact redirect URI registration.
- Any LinkedIn-required app review or program acceptance.

### 4. Requires real LinkedIn account verification

- A member completing OIDC consent.
- A member completing the separate publishing consent.
- Confirmation of the actual granted scope string.
- Independent confirmation that the application's OIDC `sub` is a valid Person
  ID for this app and matches the authenticated member.

### 5. Requires live publishing verification

- One clearly identified personal test post through the real API.
- Confirmation on LinkedIn that the post exists.
- Confirmation that the returned post identifier is accurate.
- Confirmation that a timeout/unknown path is not automatically retried.
- Confirmation that audit and publication history remain metadata-only.

## 16. Eventual live-activation procedure

Do not perform these steps as part of Phase 4E.

1. Back up the production database and confirm a tested restore path.
2. Confirm the LinkedIn application, OIDC product, Share product and
   `w_member_social` are actually provisioned.
3. Configure the exact HTTPS redirect URI and server-side client credentials.
4. Configure a persistent credential-encryption key ring and active version.
5. Apply Alembic migrations through `0016` (already required by Phase 4D).
6. Keep both publishing flags false while completing OIDC connection tests.
7. Establish authoritative confirmation of the OIDC `sub` -> Person ID mapping.
8. Set `LINKEDIN_SHARE_PRODUCT_ENABLED=true` only after product confirmation.
9. Set `LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=true` only after identity-mapping
   confirmation.
10. Connect one controlled member account and inspect the status response.
11. Authorize publishing and confirm the returned scopes include
    `w_member_social`.
12. Publish one clearly marked personal test post after preview and explicit
    confirmation.
13. Verify the post on LinkedIn and record the returned identifier.
14. Verify audit/publication rows contain no content, URL, token or code.
15. Test one controlled rejection/rate-limit path without repeating a live post.
16. Decide whether to migrate from legacy UGC to `/rest/posts` with a documented
    `Linkedin-Version` before broader rollout.

If step 7 cannot be established, stop. Keep
`LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=false`; publishing must remain unavailable.

## 17. Manual live-verification checklist

- [ ] LinkedIn app and permitted products are confirmed in the Developer Portal.
- [ ] Redirect URI matches exactly.
- [ ] Client secret exists only server-side.
- [ ] Encryption key ring is persistent, backed up and not committed.
- [ ] Database backup and restore have been tested.
- [ ] Alembic head is `0016`.
- [ ] OIDC connection succeeds for the controlled member.
- [ ] Status shows only the expected OIDC scopes before publishing consent.
- [ ] Separate publishing consent is shown and recorded.
- [ ] Actual token response includes `openid profile email w_member_social`.
- [ ] OIDC `sub` -> Person ID mapping is independently confirmed.
- [ ] Server status shows `available` only after both flags are enabled.
- [ ] Viewer account cannot authorize or publish.
- [ ] Another workspace member cannot see or use the controlled member's
      connection or history.
- [ ] Preview text matches the submitted text and visibility.
- [ ] One test post is published only after final confirmation.
- [ ] LinkedIn shows the post and the returned ID is correct.
- [ ] Local permission removal does not claim remote revocation.
- [ ] Disconnect removes local encrypted grants.
- [ ] Audit and history contain no post text, full URL, token, code or header.
- [ ] A simulated timeout produces an uncertain warning and no automatic retry.

## 18. Known limitations and remaining risks

- **Live LinkedIn behavior is unverified.** All provider responses are mocked.
- The legacy UGC endpoint is still used because the official Share page
  documents it. The newer `/rest/posts` API requires a `Linkedin-Version` header
  and remains a future migration decision.
- No automatic token refresh; an expired grant requires reauthorization.
- No remote revocation endpoint is implemented; disconnect and local permission
  removal are local actions with explicit warnings.
- No organization Page publishing, media, image/video posts, documents, polls,
  scheduling, bulk publishing, messaging, InMail, connection requests, inbox
  access, scraping or CRM enrichment.
- No automatic retry after any ambiguous outcome.
- The server prevents idempotent replay of the same key. It does not provide a
  global account-wide publishing lock after an unknown outcome; a deliberate new
  attempt from a new page session is possible after the user reviews history and
  confirms again.
- A process failure between the `pending` publication insert and the provider
  call can leave a stale `pending` row. It is visible in history for manual
  review and is never automatically retried.
- Article URL validation is structural. It rejects localhost, private/reserved
  IP literals, trailing-dot and legacy numeric IPv4 forms, but it does not
  resolve DNS names that might later point at a private address. The URL is
  fetched by LinkedIn, not by the BD_Copilot server.
- Publication history has a bounded list limit and no pagination UI.
- Ambiguous-outcome UI lock is retained across publishing-drawer reopens in the
  same page session. It is intentionally cleared on a workspace switch, and it
  is not retained across a full page reload. History still shows the
  `unknown_outcome` row after reload.
- No background jobs, workers or scheduled reconciliation exist.
- The exact Person ID mapping remains an external dependency and the primary
  blocker for live publishing.
- No automated test uses a real LinkedIn account, credential or live post.

## 19. Migration and deployment notes

No new migration is required in Phase 4E. Head remains `0016`.

For a database that has not already applied Phase 4D:

```powershell
# Back up the database first.
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

Keep both publishing flags false until the external checks in section 16 are
complete. Never commit `.env`, client secrets, tokens or key-ring material.

## 20. Commit

Phase 4E implementation and documentation commit: **recorded after the verified
commit**.
