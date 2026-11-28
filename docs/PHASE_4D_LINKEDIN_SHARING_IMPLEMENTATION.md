# Phase 4D - Explicitly User-Reviewed LinkedIn Member Publishing

**Status:** implemented with mocked LinkedIn API tests. **Live LinkedIn
publishing is not verified and remains disabled by default.**

**Date:** 2026-11-28.

**Baseline:** Phase 4C accepted at `0917915`, Alembic head `0015`, backend **359
passed**, browser **75 passed**. Phase 4D results are Alembic head `0016`,
backend **386 passed** and browser **83 passed**.

## 1. Official documentation reviewed

Checked on 2026-11-28:

1. Share on LinkedIn:
   https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/share-on-linkedin
2. LinkedIn 3-Legged OAuth Flow:
   https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow
3. Sign In with LinkedIn using OpenID Connect:
   https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/sign-in-with-linkedin-v2
4. LinkedIn API URNs and IDs:
   https://learn.microsoft.com/en-us/linkedin/shared/api-guide/concepts/urns
5. Common URNs & Namespaces:
   https://learn.microsoft.com/en-us/linkedin/shared/references/v2/urn-namespace
6. UGC Post API:
   https://learn.microsoft.com/en-us/linkedin/compliance/integrations/shares/ugc-post-api
7. Current Posts API:
   https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api
8. Profile API:
   https://learn.microsoft.com/en-us/linkedin/shared/integrations/people/profile-api
9. Token Introspection:
   https://learn.microsoft.com/en-us/linkedin/shared/authentication/token-introspection

### Endpoint and versioning conclusion

The self-service Share on LinkedIn page still documents:

```http
POST https://api.linkedin.com/v2/ugcPosts
X-Restli-Protocol-Version: 2.0.0
```

Its request schema uses an `author` Person URN, `lifecycleState=PUBLISHED`, a
`com.linkedin.ugc.ShareContent` object and
`com.linkedin.ugc.MemberNetworkVisibility`. A successful response is `201` and
the created post identifier is in the `x-restli-id` response header.

The current Marketing **Posts API** documents `POST /rest/posts` as the
replacement for UGC and requires a `LinkedIn-Version` header. The Share page
does not require that header for UGC. This phase follows the task's documented
UGC endpoint and sends **no invented LinkedIn-Version header**. The operator
should review whether to migrate to `/rest/posts` in a later phase; no
undocumented header is added now.

## 2. Share product availability

The application cannot query the LinkedIn Developer Portal for product
activation. Availability is therefore a layered, truthful state:

- `LINKEDIN_SHARE_PRODUCT_ENABLED` must be explicitly set by the operator after
  the Share on LinkedIn product and `w_member_social` are actually provisioned.
- The existing connection must exist and include `w_member_social` in the
  actual token-response scopes.
- If LinkedIn returns `invalid_scope`/`unauthorized_scope`, the connection is
  marked `scope_not_provisioned` and the UI reports **Product not enabled**.
- OIDC scopes never imply publishing permission.
- The access token must not be expired and the local permission must not be
  revoked.
- A server-side Person URN must be available.

### Person URN critical gate

Official Share documentation says the author must be a Person URN and points to
the OIDC page to retrieve it. The OIDC page calls `sub` a "User identifier" and
uses pairwise subject identifiers, but does **not explicitly state that the
pairwise `sub` is the Person ID**. The Profile API says Person IDs are unique to
each application, which aligns with pairwise subjects, but the public docs do
not give an unambiguous `sub -> urn:li:person:{sub}` mapping.

Therefore:

- The application never accepts a Person URN from the frontend.
- The application never uses another member's identifier.
- Publishing is disabled by default with
  `LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=false`.
- When the operator explicitly enables that setting after live verification, the
  server derives the URN only from the stored authenticated connection's
  validated `sub` and validates the `urn:li:person:` shape.
- If the setting is false, the status is **Publishing unavailable** and the
  publish endpoint returns `409 publishing_unavailable`.
- This is a documented blocker, not an invented identity mapping.

## 3. OAuth scope expansion design

Ordinary connection continues to request only:

`openid profile email`

Publishing authorization is a separate, explicit user action requesting:

`openid profile email w_member_social`

Implementation:

- New transaction purpose `publishing_scope`, bound to the existing connection
  ID, BD_Copilot user, workspace and session.
- Same state hashing, nonce, optional PKCE, ten-minute single-use transaction,
  discovery/JWKS validation and exact redirect URI as Phase 4B.
- The user must accept a separate disclosure and consent version.
- The new token response's actual `scope` must contain all four requested
  scopes. If not, tokens are not replaced.
- On success, the old encrypted access/refresh grants are replaced only after a
  successful code exchange and ID-token validation. The old access token may
  have been invalidated by LinkedIn because the scope set changed; replacement
  is the intended outcome.
- On denial, invalid scope or other failure, the old connection is **not**
  replaced. The application checks the old access token with an on-demand
  `/v2/userinfo` request:
  - usable: existing profile connection remains usable;
  - 401/403: the connection is marked expired and must be reconnected;
  - network/provider uncertainty: status is explicitly unverified, not guessed.
- Ordinary reconnect is blocked while an active `w_member_social` scope is
  stored, because requesting the narrower OIDC set could invalidate the
  publishing token. The user must use publishing reauthorization or remove
  local publishing permission first.
- A callback race guard also refuses to replace an active publishing token with
  a narrower token set.

## 4. Publishing API implementation

`backend/app/services/linkedin_publishing_service.py`:

- Uses only the connection's decrypted access token.
- Uses a server-side Person URN derived from the authenticated connection.
- Supports:
  1. text-only posts (`shareMediaCategory=NONE`);
  2. article URL posts (`shareMediaCategory=ARTICLE`, one media entry with
     `status=READY` and `originalUrl`).
- Validates:
  - commentary is non-blank, max 3000 characters and free of unsupported
    control characters;
  - article URL is absolute HTTP(S), max 2000 characters, without credentials,
    whitespace or control characters; rejects localhost/private/reserved IP
    hosts;
  - visibility is exactly `PUBLIC` or `CONNECTIONS`;
  - author is a valid `urn:li:person:` URN.
- Sends:
  - `Authorization: Bearer ...`
  - `X-Restli-Protocol-Version: 2.0.0`
  - `Content-Type: application/json`
  - no `LinkedIn-Version` for UGC.
- Treats `201` as the source of truth. Stores `x-restli-id` only if it matches a
  safe LinkedIn post URN shape.
- Treats 401/403 as permission revoked, 429 as rate limited, 400/404/409/422 as
  deterministic rejection, and timeouts/transport errors/5xx as **unknown
  outcome** with no automatic retry.
- Does not fetch prospect profiles, company content, article metadata or page
  previews.

## 5. User-review and confirmation workflow

Every post goes through:

1. Draft creation (manual or Nova-generated).
2. Exact-text and article-URL preview.
3. User editing.
4. Visibility selection.
5. Final confirmation checkbox naming the connected member account.
6. One explicit `Publish to LinkedIn` action.
7. LinkedIn result display or uncertain-outcome warning.

Additional protections:

- No background, scheduled or automatic posting.
- No Nova or AI tool can call the publishing endpoint.
- Button is disabled until text is valid and final confirmation is checked.
- The frontend generates one idempotency key per explicit attempt.
- A successful or unknown request cannot be silently retried.
- On timeout/network/5xx uncertainty, the UI says the post may or may not exist
  and instructs the user to check LinkedIn before a new attempt.
- The history shows safe metadata and the real returned post identifier; it
  does not fabricate a LinkedIn URL or preview card.

## 6. Nova integration

`POST /api/integrations/linkedin/publishing/draft`:

- Requires the user's own connection with `w_member_social`.
- Requires `ai.use` and the existing `integrations.connect_self` permission.
- Uses the existing multi-provider Nova pipeline (Gemini, OpenAI or Claude).
- Sends only the user's explicit brief; no CRM records are included.
- Returns an editable draft only. It creates no publication row and never calls
  the LinkedIn publishing client.
- The user must still review, confirm and use the separate publish endpoint.

## 7. Permissions, ownership and lifecycle

- Publishing is member-owned: every query filters the active workspace and the
  authenticated BD_Copilot user.
- Managers, Owners and Admins cannot publish using another member's connection.
- Cross-user and cross-workspace attempts return no connection/access.
- Viewer role cannot authorize or publish.
- Membership suspension/removal continues to delete that workspace's local
  LinkedIn connection and pending authorizations. Publishing then requires a
  new connection.
- Expired tokens, revoked permission, product unavailability and unresolved
  Person URN all fail closed.
- Local permission removal keeps the profile connection and does not claim
  remote LinkedIn revocation.

## 8. Audit and publishing history

Audit actions:

- `linkedin.sharing_permission_requested`
- `linkedin.sharing_permission_granted`
- `linkedin.sharing_permission_denied`
- `linkedin.post_publish_requested`
- `linkedin.post_published`
- `linkedin.post_publish_failed`
- `linkedin.post_publish_unknown_outcome`
- `linkedin.sharing_permission_removed`

Metadata contains workspace, authenticated actor, connection ID, scopes,
consent version, outcome, safe provider status/post ID and timestamps. It never
contains access tokens, authorization codes, request headers, post text or full
LinkedIn response bodies.

`linkedin_post_publications` stores a content SHA-256, length, has-article flag,
article host and article-URL SHA-256 (not the full URL), visibility, state, post
ID/status code and error code. It does not store post text or full provider
responses. A repeated idempotency key is accepted only when the text digest,
article presence, article-URL digest and visibility all match the original
request.

## 9. Tests and exact results

### Backend

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Result: **386 passed** in 158.03s.

Phase 4D tests cover:

- share product disabled and publishing authorization blocked;
- scope expansion, explicit consent, actual granted-scope verification and token
  replacement;
- scope denial with old-token usability verification;
- `invalid_scope`/product-not-enabled handling;
- old-token invalidation/reconnect reporting;
- ordinary reconnect guard when publishing scope is active;
- text and article payloads, invalid content/URL/visibility, missing
  confirmation;
- idempotent replay and duplicate submission prevention;
- API rejection, rate limit, permission revocation and local removal;
- timeout/unknown outcome and no automatic retry;
- Person URN default blocker, authorization blocked until the identity mapping
  is explicitly confirmed, invalid identifier/URN and expired token;
- callback missing-code handling that preserves the old grant;
- atomic token replacement: an encryption failure cannot persist a new scope set
  over the old token;
- cross-user, cross-workspace and other-member denial;
- membership suspension/removal cleanup;
- safe publication history and audit redaction;
- Nova draft generation without a publication or LinkedIn call;
- real publishing HTTP client with mocked 201/403/422/429/500/timeout responses,
  header/schema checks and no `LinkedIn-Version` on UGC.

### Browser

```powershell
$env:BD_E2E_PYTHON='C:\Users\LOQ\Downloads\LinkedInTool\BD_Copilot\.venv\Scripts\python.exe'
node e2e\node_modules\@playwright\test\cli.js test
```

Result: **83 passed** in 5.3 minutes.

Verification note: one intermediate full browser run had a single unrelated
pipeline toast-timing failure (`expectToast` for "marked Won"). The pipeline spec
passed when rerun alone (3 passed), and the subsequent full run passed all 83.
No Phase 4D browser test failed.

Publishing browser tests cover product-disabled setup, separate disclosure and
official LinkedIn navigation, composer preview and final confirmation, actual
publish result, uncertain timeout outcome, Nova draft separation, unconfirmed
Person identity, revoked permission and expired authorization.

### JavaScript syntax

`node --check` passed for modified frontend modules and the new publishing
browser spec.

### Migrations

- Fresh and legacy databases reach Alembic head **0016**.
- `linkedin_oauth_transactions` has purpose/connection binding.
- `linkedin_connections` has sharing authorization/revocation/error fields.
- `linkedin_post_publications` exists with safe metadata columns and no post
  text/token columns.
- Foreign-key checks are clean.

### Original database

`bd_copilot.db` was not migrated or modified. SHA-256 remains:

`C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`

## 10. Live verification status and operator procedure

**No live LinkedIn publishing has been verified.** All API responses in tests
are mocked. Do not describe publishing as connected, available or live until
the following operator procedure succeeds.

1. Confirm the LinkedIn developer app has **Share on LinkedIn** enabled and
   `w_member_social` provisioned.
2. Set `LINKEDIN_SHARE_PRODUCT_ENABLED=true` without committing secrets.
3. Independently confirm with LinkedIn or a controlled live test that the
   application's OIDC `sub` value is usable as `urn:li:person:{sub}`. Do not
   enable `LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID` without that confirmation.
4. Apply Alembic `0016` to a backed-up copy.
5. Connect LinkedIn OIDC and enable publishing through the separate disclosure.
6. Verify status shows `w_member_social` granted and Person URN available.
7. Create a clearly identified personal test post, preview it, confirm the
   member account and publish **one** time.
8. Verify on LinkedIn that the post was created and record the returned post
   identifier.
9. Test rejection/timeout behavior without repeating live posts automatically.
10. Confirm audit metadata contains no tokens, codes, headers, post text or full
    provider response.

If step 3 cannot be confirmed, keep `LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=false`;
the UI must remain **Publishing unavailable** and no post may be sent.

## 11. Remaining API restrictions and limitations

- Person URN mapping is the blocking issue described above; publishing defaults
  off.
- Share product activation and `w_member_social` provisioning are external
  LinkedIn Developer Portal actions; the application can only detect failures.
- The self-service Share page documents the legacy UGC endpoint; the newer
  `/rest/posts` API is documented as its replacement and requires a
  `LinkedIn-Version` header. Migration is deferred to a later approved phase.
- No organization Page publishing.
- No images, videos, documents, polls or carousels.
- No scheduled, bulk or automatic posting; no automatic retry after ambiguous
  outcomes.
- No messaging, InMail, inbox, connection requests, Sales Navigator, CRM Sync,
  Lead Sync, Community Management or scraping.
- No token refresh beyond reauthorization; existing Phase 4B behavior remains.
- No live LinkedIn account, credential or test post is used by automated tests.

## 12. Migration/environment steps

Back up the database first:

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

New optional deployment settings:

```dotenv
LINKEDIN_SHARE_PRODUCT_ENABLED=false
LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=false
```

Keep the existing LinkedIn OIDC client ID/secret/redirect URI and encryption
key ring. Never commit credentials. Leave both new flags false until the
external product and identity mapping are actually verified.

## 13. Commit

Phase 4D implementation commit: **recorded after the verified commit**.
