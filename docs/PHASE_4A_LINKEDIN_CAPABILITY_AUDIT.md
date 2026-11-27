# Phase 4A - LinkedIn Integration Capability Audit and Developer Access Planning

**Status:** research, architecture and planning only. No LinkedIn integration,
OAuth flow, database migration, API route, frontend change or credential was
implemented in this phase.

**Audit date:** 2026-11-27.

**Project baseline:** Phase 3F accepted; implementation `e005efd`, documentation
`bd0b99e`, Alembic head `0013`, backend **307 passed**, browser **67 passed**.
No application code or tests were changed by this audit.

**Primary project references:** `LINKEDIN_CAPABILITY_GATES.md` (preserved
unchanged), `docs/PHASE_2_CRM_AUDIT.md`, the Company/Lead models,
`backend/app/services/duplicate_service.py`,
`backend/app/services/provenance_service.py`, CSV import/export, team/session
authentication and the Nova/CRM-context architecture.

## 1. Existing product requirements and architecture

### 1.1 Current CRM assets relevant to LinkedIn

- `Lead` already has `linkedin_url`, email, phone, designation, company, owner,
  relationship stage, notes and timestamps.
- `Company` already has `linkedin_url`, website, domain-like fields, industry,
  size, location and owner.
- `DataProvenance` stores field-level source and source detail. Existing source
  values are user-entered, imported, externally verified, system-calculated,
  legacy/unverified and demonstration.
- `duplicate_service.py` normalizes LinkedIn URLs, emails, company domains,
  company names and contact name + company. It deliberately does not add unique
  constraints because legacy workspaces may contain legitimate duplicates.
- CSV import supports previews, row errors, duplicate warnings, explicit
  duplicate overrides, formula-injection protection, provenance and audit.
- Every CRM record is workspace-scoped. Authentication uses server-side opaque
  sessions, CSRF protection and workspace membership/role checks.
- Nova and the AI context policy are read-only and workspace-scoped. LinkedIn
  data must not be inserted into AI context without an explicit future policy
  and provenance decision.
- Settings currently reports LinkedIn as **not connected** and states that no
  official API access has been granted. No LinkedIn OAuth code, token store,
  connection model or API client exists.
- The existing capability gates document already prohibits browser scraping,
  page-content extraction, DOM modification, automated connections/messages,
  cookies/session extraction, CAPTCHA bypass and credential collection.

### 1.2 Product implication

BD_Copilot must continue to work fully with manual CRM entry and consented CSV
imports. LinkedIn permission is an optional enrichment/connection layer, never a
dependency for basic CRM operation.

## 2. Official documentation reviewed

All sources were accessed **2026-11-27**. Microsoft Learn "last updated" dates
are included where the page exposes them.

### 2.1 Microsoft Learn / LinkedIn API documentation

1. Getting Access to LinkedIn APIs (updated 2026-06-03):
   https://learn.microsoft.com/en-us/linkedin/shared/authentication/getting-access
2. Authenticating with OAuth 2.0 Overview (updated 2022-12-21):
   https://learn.microsoft.com/en-us/linkedin/shared/authentication/authentication
3. LinkedIn 3-Legged OAuth Flow (updated 2026-05-15):
   https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow
4. Refresh Tokens with OAuth 2.0 (updated 2025-10-08):
   https://learn.microsoft.com/en-us/linkedin/shared/authentication/programmatic-refresh-tokens
5. Token Introspection (updated 2023-12-01):
   https://learn.microsoft.com/en-us/linkedin/shared/authentication/token-introspection
6. Sign In with LinkedIn using OpenID Connect (updated 2024-08-08):
   https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/sign-in-with-linkedin-v2
7. Share on LinkedIn (updated 2023-12-14):
   https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/share-on-linkedin
8. Sales Navigator Application Platform overview (updated 2025-05-28):
   https://learn.microsoft.com/en-us/linkedin/sales/
9. Sales Navigator Display Services (updated 2026-01-14):
   https://learn.microsoft.com/en-us/linkedin/sales/display-services/
10. Sales Navigator Sync Services (updated 2023-09-06):
    https://learn.microsoft.com/en-us/linkedin/sales/sync-services/
11. Marketing API - Increasing Access (updated 2026-10-19):
    https://learn.microsoft.com/en-us/linkedin/marketing/increasing-access
12. Community Management App Review (updated 2026-02-11):
    https://learn.microsoft.com/en-us/linkedin/marketing/community-management-app-review
13. Getting Access to Lead Sync (updated 2026-08-12):
    https://learn.microsoft.com/en-us/linkedin/marketing/lead-sync/getting-access-leadsync
14. Lead Syncing (updated 2026-11-04):
    https://learn.microsoft.com/en-us/linkedin/marketing/lead-sync/leadsync
15. Organization Lookup (updated 2026-04-30):
    https://learn.microsoft.com/en-us/linkedin/marketing/community-management/organizations/organization-lookup-api
16. Profile API (updated 2026-04-30):
    https://learn.microsoft.com/en-us/linkedin/shared/integrations/people/profile-api
17. Connections API (updated 2022-04-06):
    https://learn.microsoft.com/en-us/linkedin/shared/integrations/people/connections-api
18. Restricted Uses of LinkedIn Marketing APIs and Data (updated 2025-08-29):
    https://learn.microsoft.com/en-us/linkedin/marketing/restricted-use-cases
19. LinkedIn Sales Navigator CRM Sync help (updated approximately 2026-09):
    https://www.linkedin.com/help/sales-navigator/answer/a106005

### 2.2 LinkedIn legal and policy documents

20. LinkedIn User Agreement, effective 2025-11-03:
    https://www.linkedin.com/legal/user-agreement
21. LinkedIn API Terms of Use, last revised 2022-12-13:
    https://www.linkedin.com/legal/l/api-terms-of-use
22. LinkedIn Help - Prohibited software and extensions:
    https://www.linkedin.com/help/linkedin/answer/a1341387/prohibited-software-and-extensions
23. LinkedIn SNAP Terms of Use (linked from the official Sales documentation):
    https://business.linkedin.com/sales-solutions/partners/become-a-partner/terms-and-conditions
24. LinkedIn Sales Solutions partner application page:
    https://business.linkedin.com/sales-solutions/partners/become-a-partner

### 2.3 Key official findings

- Only three open consumer permissions are currently listed: OIDC `profile`,
  OIDC `email`, and `w_member_social`. Most other products require approval.
- OIDC does not verify identity and must not be marketed as identity verification.
- OIDC email and email_verified are optional fields.
- Organization/Marketing APIs are approval-gated and subject to Marketing API
  Terms, page-admin roles, data storage limits (24/48 hours) and restricted-use
  rules that expressly prohibit sales/CRM enrichment, lead creation,
  account-based marketing and mass messaging with Marketing member data.
- Sales Navigator APIs require SNAP partner status and customer Sales Navigator
  entitlements. The official SNAP overview currently states:
  **"We are not currently accepting new partners for access to the LinkedIn
  Sales Navigator API."**
- Sales Navigator CRM Sync is only available to Sales Navigator Advanced Plus
  users. It is a LinkedIn CRM feature for supported CRM partners, not a public
  generic synchronization API.
- Programmatic refresh tokens are available only to an approved/limited set of
  partners. Standard access tokens have a 60-day lifetime; refresh tokens, when
  issued, are typically 365 days. A normal refresh is a new authorization flow,
  not an automatic API refresh guarantee.
- No documented public RFC 7009-style token-revocation endpoint was found in the
  current official OAuth documentation. Local disconnect plus member revocation
  in LinkedIn settings are the supported operational paths; token introspection
  can report active/revoked/expired status.
- The API Terms prohibit scraping and non-official content, storing content
  beyond permitted cases, combining it with third-party data, and automating
  posting. Any future social posting must be a user-reviewed action within the
  approved Share product, not scheduled bulk automation.
- The User Agreement and Help policy prohibit browser plugins, crawlers, bots,
  DOM modification, unauthorized automation and copying profile/service data.

## 3. Current capability matrix

Classification definitions:

- **Self-service available**: open product/permission available after normal
  developer-app registration/product enablement.
- **Requires application approval**: a LinkedIn product/application review.
- **Requires partner agreement**: a vetted/partner contract, often with a paid
  customer plan.
- **Requires paid LinkedIn plan**: the customer must hold the applicable
  LinkedIn subscription/feature.
- **Not currently available**: officially unavailable or closed to this app.
- **Prohibited**: cannot be built under current LinkedIn terms.
- **Needs further confirmation**: current public docs are insufficient or the
  operator's approvals/contract are unknown.

| # | Capability | Classification | Exact permissions / product | Access requirements and limitations |
|---|---|---|---|---|
| 1 | LinkedIn OAuth / OpenID Connect sign-in | **Self-service available** | `openid`, `profile`, `email` | Developer app + Sign In with LinkedIn using OpenID Connect product + exact HTTPS redirect URI. Authenticated member only. Does not verify identity. |
| 2 | Authenticated member profile | **Self-service available** | `openid profile` | Own member only: `sub`, name, given/family name, picture, locale via ID token/UserInfo. Not arbitrary prospect access. |
| 3 | Authenticated member email | **Self-service available** | `email` | Own member only; email and `email_verified` are optional. Do not use email as a guaranteed identity proof. |
| 4 | Organization information | **Requires application approval** | `rw_organization_admin` / `r_organization_admin`; Community Management API or Advertising API | Legal organization, verified business email, verified LinkedIn Page, app review/tier. Page `ADMINISTRATOR` role required for admin fields. Marketing restricted uses prohibit using member data for CRM/sales enrichment. |
| 5 | General member profile access (other people) | **Requires application approval / partner agreement; not generally available** | `r_liteprofile`, `r_basicprofile` via approved products; other-member profile access is restricted to select partners | Only the authenticated member's profile may normally be stored with consent. Other-member profiles require partner/limited access, privacy settings and the Person ID from another permitted API. No general prospect lookup. |
| 6 | Company/profile lookup for arbitrary prospects | **Requires application approval; not a general search API** | Organization Lookup `rw_organization_admin`; limited fields for non-admin lookup | Admin lookup requires page role; non-admin lookup is limited and still product-gated. Marketing restricted uses prohibit using this member data to create/enrich CRM sales prospects. |
| 7 | Connections API | **Requires application approval; restricted** | `r_1st_connections` (or `r_compliance` for compliance only) | Only the authenticated member's first-degree connections. No browsing connections of others, no second-degree browsing. Subject to member privacy settings. |
| 8 | Sales Navigator API (SNAP) | **Requires partner agreement + paid LinkedIn plan** | `r_sales_nav_analytics`, `r_sales_nav_display`, `r_sales_nav_validation`, `r_sales_nav_profiles` | Approved SNAP partner and Sales Navigator entitlement. **LinkedIn states it is not currently accepting new SNAP partners.** |
| 9 | Sales Navigator CRM Sync | **Requires partner agreement + paid LinkedIn plan; not currently available to new partners** | SNAP Sync Services / CRM Sync feature | Customer must have Sales Navigator Advanced Plus and CRM Sync enabled. Supported CRM partner integrations only. Not a public API for arbitrary CRM applications. |
| 10 | Sales Navigator Data Validation / Profile Associations | **Requires partner agreement; not currently available to new partners** | SNAP partner permissions / Sync Services | Built on top of customer CRM Sync. Partner-only. No new SNAP onboarding currently. |
| 11 | Sales Navigator Display Services / messaging UI | **Requires partner agreement; not currently available to new partners** | SNAP partner access, Sales Access Tokens | Partner-only iframe/UI modules can show profile/account insights and allow connection/message actions including InMail. Not a general messaging API. |
| 12 | Lead Sync (Lead Gen Forms/events/organic leads) | **Requires application approval** | `r_marketing_leadgen_automation`, plus `r_ads`, `r_events`, `r_liteprofile`, `r_organization_admin` as applicable | Separate Lead Sync API application; business email/legal organization; verified company page; approved use case; ad account/page roles. Only form/event/organic leads, not arbitrary contact/account synchronization. |
| 13 | Advertising API | **Requires application approval** | Advertising permissions including `r_ads`, `rw_ads`, `r_organization_admin`, `r_organization_social`, `w_organization_social`, etc. | Apply through Developer Portal; Development/Standard tiers; ad account roles. Marketing terms/restricted uses apply. |
| 14 | Community Management API (Page management/analytics) | **Requires application approval** | `r_organization_social`, `r_organization_social_feed`, `rw_organization_admin`, `w_organization_social`, `w_organization_social_feed`, `r_organization_admin`, `r_member_profileAnalytics`, `r_member_postAnalytics`, etc. | Legal organization, verified business email/website, verified LinkedIn Page, app review and screencast; Development then Standard tier. Marketing data cannot be used for sales/CRM enrichment. |
| 15 | Permitted social posting | **Self-service available with product; optional** | `w_member_social` (member); `w_organization_social` for Pages via approved Community Management | User consent and explicit review; Share on LinkedIn uses UGC/Posts APIs. Member rate limit currently 150 requests/day; app 100,000/day. No automated/bulk posting; API Terms restrict automating posting. |
| 16 | General messaging / inbox API | **Not currently available / prohibited for unauthorized automation** | No open member messaging permission is listed | No general messaging API. SNAP Display Services is partner-only and closed to new SNAP partners. Never scrape inbox, automate DMs/InMail or extract cookies. |
| 17 | Automated connection requests | **Prohibited** | None | User Agreement/Help prohibit unauthorized automation and adding contacts via bots. No open API permission exists. Draft only; user acts in LinkedIn. |
| 18 | Automated likes/comments/follows/engagement | **Prohibited** | None (except user-initiated approved Share actions) | No engagement automation, bots or inauthentic activity. |
| 19 | Browser extension / DOM extraction / scraping | **Prohibited** | None | User Agreement Section 8.2 and Help policy expressly prohibit crawlers, plugins/add-ons, overlays, DOM modification and copying LinkedIn data. |
| 20 | CAPTCHA bypass, cookie/session extraction, credential collection | **Prohibited** | None | Explicitly disallowed. Never ask for LinkedIn passwords or session cookies. |
| 21 | Account/contact sync from LinkedIn into CRM | **Not currently available as a general API; approval/partner gated** | None for general sync; Lead Sync for lead forms only; SNAP CRM Sync for partners/customers | Use user-entered/CSV data with provenance. Do not claim a LinkedIn CRM sync capability without an approved product/contract. |
| 22 | Authenticated member's own organization association | **Requires application approval** | `r_organization_admin` / `rw_organization_admin` | Organization Access Control requires an approved product and page admin role. This is for page administration, not general prospect enrichment. |

### 3.1 Important matrix conclusions

1. The only immediately self-service LinkedIn data is the authenticated member's
   own OIDC identity/profile/email and optional member posting.
2. There is no self-service API for arbitrary prospect profiles, company
   enrichment, connection browsing, inbox access or messaging.
3. Marketing/Community APIs, even if approved, are expressly restricted from
   sales/CRM enrichment, lead creation, account-based marketing and mass
   messages.
4. Sales Navigator is the only official path for many sales-specific features,
   but new SNAP partners are not currently accepted.
5. "Full LinkedIn scope" therefore cannot truthfully include scraping or
   workarounds. The implementable scope is OIDC identity, user-supplied URLs,
   manual/CSV CRM workflows and optional reviewed social posting.

## 4. OAuth architecture recommendation

This is a design recommendation for Phase 4B; none of it is implemented in 4A.

### 4.1 App and connection ownership

Recommended default: one deployment-controlled LinkedIn developer application
(Client ID/Secret kept in a deployment secret manager) with per-workspace,
per-user LinkedIn connections. Do not store the LinkedIn Client Secret in
workspace settings, frontend storage or Git.

If BD_Copilot later supports customer-owned LinkedIn apps, each workspace app's
credentials must be encrypted separately and remain unavailable to the browser.
That is a separate architectural decision and is not assumed now.

### 4.2 Proposed connection model (future migration)

- `linkedin_oauth_states`: state hash, user ID, workspace ID, session ID,
  requested scopes, redirect URI, created/expiry/used timestamps.
- `linkedin_connections`: workspace ID, user ID, LinkedIn subject (`sub`),
  optional display name/email, granted scopes, access-token ciphertext, optional
  refresh-token ciphertext, key version, access expiry, refresh expiry,
  connection status (`connected`, `needs_reauth`, `revoked`, `expired`), last
  introspection/refresh, connected/revoked timestamps.
- `linkedin_connection_events` or existing `AuditEvent`: connect initiated,
  callback succeeded/failed, token refreshed, introspection changed, disconnect,
  capability check. Never store tokens or raw state.

A member connection is user-owned within a workspace. Workspace admins may see
status and revoke it; they must never see or use another member's access token.
Organization-level connections, if ever approved, are separate admin-managed
records and require a distinct ownership policy.

### 4.3 Authorization code flow

1. Authenticated user requests "Connect LinkedIn" from Settings.
2. Server generates a 32-byte random state, stores only its hash with user,
   session, workspace, requested scopes and redirect URI, expires in ~10 minutes.
3. Browser is redirected to LinkedIn's `https://www.linkedin.com/oauth/v2/authorization`
   with `response_type=code`, Client ID, exact redirect URI, minimal scopes and
   the state.
4. Callback validates state by hash, single use, user/session/workspace binding
   and expiry before any code exchange. State mismatch is a 401/redirect error,
   never an automatic account link.
5. Server exchanges the 30-minute authorization code at
   `https://www.linkedin.com/oauth/v2/accessToken` with the client secret
   server-side, overriding any query-string redirect URI.
6. Validate returned scopes against the requested minimal set; reject unexpected
   grants or show them truthfully.
7. Encrypt tokens with the existing AES-256-GCM key-ring pattern, using AAD that
   includes workspace, user, provider and connection ID; store the key version.
8. Show the connected member's name/email status and granted scopes. Do not
   create or overwrite a CRM Lead/Company automatically.

### 4.4 Redirect URI handling

- Register exact HTTPS callback URLs per environment (no wildcard, no fragment,
  no open redirect).
- Use one endpoint with an opaque state, not arbitrary `return_to` URLs.
- Do not accept a browser-supplied workspace or redirect target as
  authorization proof.
- Handle `user_cancelled_login`, `user_cancelled_authorize`, expired/invalid
  code/state and LinkedIn 4xx/5xx errors with safe, non-secret messages.
- Rotate/rate-limit callback processing and audit failures.

### 4.5 Token lifetime and refresh

- Access token: currently ~60 days. Store `expires_in` and calculate UTC expiry.
- Programmatic refresh tokens: only if LinkedIn actually returns one and the app
  is approved for that capability. Do not require refresh tokens for open OIDC.
- If a refresh token exists: refresh before expiry, store the rotated refresh
  token expiry and audit the attempt. If refresh fails/expires/revoked, mark
  `needs_reauth` and ask the member to reconnect.
- If no refresh token: reauthorization is required; do not invent a refresh
  implementation.
- A 401/revocation must not loop or retry indefinitely. Stop, mark the connection,
  and show manual reconnect.
- Do not automatically retry a billable/ambiguous LinkedIn request.

### 4.6 Revocation and disconnection

- Local Disconnect: immediately delete/invalidate encrypted tokens, mark the
  connection revoked, remove it from capability calculations and audit.
- Member revocation in LinkedIn settings is authoritative; subsequent API calls
  return 401. Detect and mark the local connection revoked.
- Token introspection (if used) is server-side only and requires Client ID/Secret;
  it does not itself revoke.
- No public token-revocation endpoint was found in the reviewed official OAuth
  docs. Do not claim that a local delete revokes the grant at LinkedIn; direct
  the member to LinkedIn's permitted app-access settings if immediate grant
  removal is required.
- On workspace removal/suspension, disable that member's connections and audit.

### 4.7 Audit and access control

- New permission candidates: `integrations.manage` (workspace app/policy) and
  `integrations.connect_self` (own member connection). Existing
  `settings.manage` should not be reused blindly without deciding the role
  matrix.
- Owner/Admin: configure app-level integration policy and see connection status.
- Member/Manager: connect/disconnect only their own LinkedIn account if policy
  allows; cannot see tokens or other members' grants.
- Viewer: no LinkedIn connection or LinkedIn data use unless explicitly granted
  by future policy.
- Audit event metadata must contain provider, capability, scope names, outcome,
  request ID and timestamps, never tokens, authorization codes or raw state.

### 4.8 Scope strategy

Use separate capabilities/connections per product instead of one giant scope
request. LinkedIn invalidates previous access tokens when the requested scope
changes, so changing a member's scope set requires reauthorization and must be
handled explicitly. Never silently substitute a different product or scope.

## 5. CRM workflow opportunities

### 5.1 What can genuinely be supported now

#### LinkedIn account connection
Use OIDC to connect the authenticated member and display their own name/photo/
email (when granted). This confirms "this LinkedIn member authorized this
account"; it does not confirm their employer, title or identity.

#### Adding permitted profile information to a lead
Only the authenticated member's own OIDC profile data can be read with open
permissions. Do not treat this as prospect enrichment. Prospect profile fields
remain manual/CSV or user-supplied unless a separate approved partner product
explicitly authorizes the data and use.

#### Associating a LinkedIn account with an existing contact
Allow a user to paste a LinkedIn profile URL into the existing `Lead.linkedin_url`
field (or company URL), normalize it, warn on duplicate URL/email/name+company,
and store the source as `user_entered`/`imported` with source detail. Do not mark
the record "externally verified" unless an actual API verification succeeded.

#### Company association
Use the user-supplied company URL/domain and existing duplicate detection. A
general Company Page lookup is not available through open permissions. If a
future Community Management approval exists, it is for managing the customer's
own Page and is still subject to Marketing restricted-use rules, not arbitrary
prospect enrichment.

#### Data provenance
Preserve the distinction:

- user-entered LinkedIn URL: `user_entered` + source detail;
- imported LinkedIn URL: `imported` + source detail;
- OIDC own member identity, only where explicitly stored: future
  `linkedin_oidc` source;
- approved partner API result: future `linkedin_partner_api` source with product
  and permission metadata;
- never use `externally_verified` for a URL a user simply pasted.

#### Duplicate detection
Reuse normalized LinkedIn URL, email, name + company, company domain/name. Keep
the current deliberate duplicate-review/override behavior. Do not add a unique
constraint just because LinkedIn may be authoritative for one use case.

#### User-assisted outreach
Nova may draft from CRM facts and the user may copy/open the profile link. The
user manually sends/connects in LinkedIn. No API message send, no auto-connect,
no inbox read. This is the safest default and remains functional without any
LinkedIn approval.

### 5.2 What is conditional on approval/contract

- SNAP Display Services/profile association/UI messaging: only if the operator
  has an existing SNAP partnership and the customer has Sales Navigator. Current
  public posture is closed to new SNAP partners.
- CRM Sync/Data Validation: only existing partner/customer deployments with
  Sales Navigator Advanced Plus and CRM Sync. Do not build a generic sync.
- Lead Sync: only approved Lead Sync API access, for form/event/organic leads,
  not arbitrary account/contact imports.
- Community Management/Page data: only for page management/analytics by page
  admins; not for CRM sales enrichment or lead creation.
- Member posting: only user-reviewed public/member posts under `w_member_social`
  and the Share product; not a messaging/connection mechanism.

## 6. Prohibited functionality

The following remain unconditionally out of scope:

- browser scraping, crawler/spider/bot extraction of LinkedIn pages;
- Chrome/Edge/sidebar extensions or content scripts that read or modify LinkedIn
  DOM, search results, profiles, company pages, feeds or inbox;
- automated profile extraction, bulk export, contact importing or search
  result copying;
- automated connection requests, messages, InMails, likes, comments, follows,
  endorsements or engagement;
- inbox/message scraping or automation;
- session-cookie/token extraction, credential collection, CAPTCHA bypass,
  rate-limit/access-control evasion;
- fake accounts, overlays, DOM modification or proxying LinkedIn credentials;
- workarounds for unavailable SNAP/partner APIs;
- claiming Sales Navigator, CRM Sync, Lead Sync, organization or messaging access
  without actual approval and a successful real API check;
- using Marketing/Community member data for CRM sales enrichment, lead creation,
  account-based marketing or mass messaging.

## 7. Required LinkedIn developer application approvals

### 7.1 Minimum app setup (all products)

- Create a LinkedIn Developer application.
- Use accurate company/legal identity, business email and website.
- Associate/verify the LinkedIn Company Page required for the product.
- Configure exact HTTPS redirect URLs under the Auth tab.
- Keep Client ID/Secret server-side; never paste secrets into chat, source files
  or Git.
- Record app verification, product approval and exact granted scopes in the
  project before implementation.

### 7.2 Product-specific

| Product | Required approval/work |
|---|---|
| Sign In with LinkedIn using OpenID Connect | Add open product; `openid profile email` |
| Share on LinkedIn | Add open product; `w_member_social`; user-confirmed posting only |
| Community Management API | Access request form, legal organization, business email, verified Page, privacy policy, Development tier then Standard tier review/screencast |
| Lead Sync API | Separate application, verified business/Page, approved use case and security/privacy review |
| Advertising API | Advertising API application and applicable account roles/tier |
| Sales Navigator SNAP | SNAP partner agreement, Sales Navigator entitlement; **not accepting new partners currently** |
| Sales Navigator CRM Sync/Sync Services | Existing SNAP partner + customer Advanced Plus/CRM Sync; not a new-partner path |

## 8. Credential and privacy design

- LinkedIn Client ID/Secret: deployment secret manager/environment, not the
  database or browser. Never log or return them.
- Per-member access/refresh tokens: AES-256-GCM encrypted at rest with a
  versioned key ring and associated data binding workspace/user/provider/
  connection. Reuse the Phase 3F rotation discipline; never silently generate a
  new key.
- Store only the minimum OIDC fields required (subject, display name, optional
  email/verification flag, picture URL if needed). Do not create a shadow
  LinkedIn profile database.
- Marketing/Community data storage limits are strict: member social activity
  generally no more than 48 hours; most member profile data 24 hours; do not
  store/export/combine member data for sales/CRM purposes.
- On disconnect, member request, workspace removal or app termination, delete
  tokens and LinkedIn-derived content as required. Preserve only audit metadata
  without secrets.
- UI must show connected member, granted scopes, expiry/reauth state, last
  successful check, product approval status and a truthful unavailable state.
- AI/Nova: do not send LinkedIn-derived data to an AI provider until a future
  explicit provenance, retention and workspace policy is approved. The existing
  Phase 3E/3F CRM-context gates cannot be bypassed.

## 9. Recommended Phase 4B-4F roadmap

### Phase 4B - OIDC member connection foundation
- Developer app configuration and capability registry (status from actual scopes).
- Server-side authorization-code flow with state, exact redirect URI, code
  exchange, token encryption, expiry, disconnect, audit and 401/reconnect handling.
- Settings UI showing connected member/scopes/status; no CRM enrichment yet.
- Mocked tests for state/CSRF, callback replay, token encryption/rotation,
  expiry, revocation, workspace isolation and permission denial.

### Phase 4C - User-supplied LinkedIn URL and CRM provenance workflow
- Add/verify Link field UX on lead/company, normalization, duplicate warnings,
  provenance and audit.
- User-initiated "Open LinkedIn profile" only; no page reading.
- Nova draft/review workflow remains manually sent.
- Tests for duplicate URL/email/name+company, malicious URLs, cross-workspace
  isolation, provenance and no false "verified" label.

### Phase 4D - Optional user-reviewed Share on LinkedIn
- Only after the open Share product and `w_member_social` are enabled for the
  app; explicit content preview, user action, rate-limit/error handling and audit.
- No scheduling/bulk posting, no engagement automation, no messaging.
- If the business case is weak, defer this phase rather than adding a social
  posting surface.

### Phase 4E - Approval/partner track (no implementation without approval)
- Prepare Community Management/Lead Sync/Advertising applications only if the
  business has a real Page/advertiser use case.
- Monitor SNAP availability; do not promise or build SNAP/CRM Sync/Data
  Validation/Profile Associations/Display Services while new partners are closed.
- Build mock adapters and capability gates behind an explicit `not_approved`
  state; never enable by configuration toggle alone.

### Phase 4F - Live verification, privacy and final acceptance
- Only if an approved product/credential exists: test connectivity, exact scopes,
  real profile/Page/lead operations, rate limits, expiry/refresh, revocation,
  deletion, provenance and workspace isolation with synthetic/test data.
- If no approval exists, record **not live-verified** and keep manual/CSV
  workflows. Do not fabricate acceptance.

## 10. Exact immediate vs awaiting-approval scope

### Can be implemented immediately after normal app registration/open-product setup

- LinkedIn OIDC sign-in/connection for the authenticated member.
- Own-member OIDC profile/email display with optional email handling.
- User-supplied LinkedIn profile/company URL storage, normalization, duplicate
  warnings, provenance and manual open link.
- Manual/CSV CRM workflows, user-assisted Nova drafts and manual LinkedIn use.
- Optional user-reviewed Share on LinkedIn public posting, if the Share product is
  enabled and the user explicitly confirms. This is not required for CRM.

### Requires application approval

- Community Management / organization page management/analytics.
- Lead Sync from Lead Gen Forms/events/organic leads.
- Advertising API.
- Any use of `r_basicprofile`/`r_liteprofile` beyond the open OIDC own-member flow.

### Requires partner agreement and paid plan

- Sales Navigator SNAP.
- CRM Sync, Data Validation, Profile Associations, Display Services and InMail/
  messaging UI.
- Organization-level sales integration beyond approval-gated marketing features.

### Not currently available / needs further confirmation

- New SNAP partner access: currently closed.
- General prospect profile/company lookup, inbox/messaging and arbitrary CRM
  synchronization: no general API found.
- Programmatic refresh token eligibility: must be confirmed for the actual app.
- Public token revocation endpoint: not found in current docs; use local
  disconnect/member settings/introspection and confirm with LinkedIn support if
  immediate revocation semantics are required.

## 11. Final recommendation

Phase 4B should implement only the **OIDC member connection** and the
**user-supplied LinkedIn URL/provenance** workflow unless the operator can show an
actual approved product and contract. It must not promise Sales Navigator, CRM
Sync, profile enrichment, inbox access, connection automation or messaging.

The product remains honest and useful without privileged LinkedIn data:

`manual/CSV CRM data + provenance + duplicate review + user-supplied LinkedIn URL + Nova draft + manual LinkedIn action`.

Any expansion beyond that requires a recorded product approval, exact scopes,
terms review, live API verification and a new implementation slice.
