# Phase 4C - User-Supplied LinkedIn URLs, CRM Association and Provenance

**Status:** implemented and verified with local/mocked tests.

**Date:** 2026-11-28.

**Live LinkedIn verification:** not applicable and not performed. This phase
stores, validates, normalizes and displays user-supplied URLs only. It never
fetches a LinkedIn profile or company page.

**Baseline:** Phase 4B accepted at `50493f5`, Alembic head `0014`, backend
**332 passed**, browser **72 passed**.

## 1. Existing fields and services reused

No duplicate LinkedIn storage fields were added.

| Need | Existing asset reused |
|---|---|
| Lead personal profile URL | `Lead.linkedin_url` (`String(500)`, existing workspace index) |
| Company page URL | `Company.linkedin_url` (`String(500)`) |
| Manual create/edit | Existing lead and company forms and APIs |
| Duplicate detection | `duplicate_service.py`, `LeadDuplicateIndex`, `CompanyDuplicateIndex` |
| Field provenance | `DataProvenance` and `provenance_service.py` |
| Audit history | Existing `AuditEvent` and CRM audit helpers |
| CSV import/export | Existing `import_service.py`, preview/commit workflow and `linkedin_url` columns |
| OIDC connection | Existing `LinkedInConnection` and encrypted-token lifecycle |
| Team/workpace security | Existing session, workspace membership, role and query-scope helpers |

The model has no separate manual LinkedIn identifier column. The profile or
company identifier is preserved as the meaningful path segment of the existing
`linkedin_url` value; no duplicate identifier field was introduced.

The only schema change is a nullable `DataProvenance.updated_by_user_id` column
(Alembic `0015`) so a field-level value can identify the user who supplied or
last updated it. Existing provenance rows are unchanged and keep a null actor.

## 2. Shared URL validation and normalization

`backend/app/services/linkedin_url_service.py` is the single validator used by
manual lead/company writes, duplicate comparison and CSV import.

### Accepted shape

- Absolute HTTP(S) URLs on an explicit LinkedIn allowlist:
  - `linkedin.com`
  - `www.linkedin.com`
  - two-letter country hosts such as `uk.linkedin.com`
- HTTP URLs on an allowed host are upgraded to HTTPS for storage. HTTPS is the
  canonical form.
- `linkedin.com` and country hosts are canonicalized to
  `https://www.linkedin.com`.
- Known patterns:
  - personal profile: `/in/{identifier}`
  - company page: `/company/{identifier}`
- Meaningful subpaths after the identifier are preserved (for example
  `/in/name/recent-activity/...` or `/company/name/posts`), while the duplicate
  identity key uses the profile/company identifier.
- Host casing, trailing dots, duplicate slashes and trailing slashes are
  normalized consistently.
- Known tracking parameters (`trk`, `trkInfo`, `original_referer`, `lipi`,
  `utm_*`, `refId`, `trackingId`, `midToken`, `midSig`, `eid`, and similar) are
  removed. Unknown query parameters are preserved for storage but ignored by
  duplicate comparison.
- Percent escapes in the path are checked and normalized to uppercase.

### Rejected values

- deceptive hosts such as `linkedin.com.attacker.example`,
  `www.linkedin.com.attacker.example`, `evil.linkedin.com` or
  `api.linkedin.com`;
- `javascript:`, `data:`, `ftp:` and other unsafe schemes;
- username/password URL components;
- non-standard ports;
- `#` fragments;
- malformed URLs, invalid IPv6 forms, whitespace, control characters,
  backslashes, invalid percent escapes and oversized values;
- a company URL in a personal-profile field or a personal profile in a company
  field;
- LinkedIn paths that are neither `/in/...` nor `/company/...` when the field
  expects one of those kinds.

Validation is structural only. It does **not** establish that a page exists, is
genuine, belongs to the named contact/company or was verified by LinkedIn.
No HTTP request is made to the supplied URL.

## 3. Duplicate detection behavior

The existing Phase 2C service remains the single duplicate engine:

- Manual lead creation and update use `find_lead_duplicates`.
- Manual company creation and update use `find_company_duplicates`.
- CSV preview and commit use `LeadDuplicateIndex` / `CompanyDuplicateIndex`.
- Duplicate checks remain workspace-scoped. A URL in Workspace A is invisible
  to Workspace B.
- Exact matches report `confidence="exact"`, a reason and the matched fields.
  A normalized `linkedin_url` match is reported as `linkedin_url`.
- Possible matches are still limited to review-oriented rules such as the same
  normalized contact name at the same company or a company name with a legal
  suffix difference. Similar names alone do not block creation.
- The existing `allow_duplicate` confirmation still permits an explicit
  duplicate. No automatic merge is performed.
- CSV preview detects duplicates already in the workspace and duplicate URLs
  within the same preview batch because accepted rows are added to the
  in-memory duplicate index.

The duplicate key for a valid LinkedIn URL is based on the canonical host and
the first profile/company identifier, ignoring scheme, tracking/query values,
subpages and trailing slashes. Legacy values that predate the stricter rules
keep a conservative host/path fallback so historical duplicates can still be
reviewed without rewriting them.

## 4. Provenance and audit

For a manually supplied LinkedIn URL:

- `DataProvenance` has a field row for `entity_type="lead"` or
  `"company"` and `field_name="linkedin_url"`.
- The source is `user_entered` for manual lead/company create and update.
- CSV imports use `imported`.
- `DataProvenance.updated_by_user_id` records the authenticated user who
  supplied or updated the value. `created_at`/`updated_at` retain the
  provenance timestamps.
- `lead.created`/`lead.updated` and `company.created`/`company.updated` audit
  events include the `linkedin_url` change. Replacement records the previous
  and new URL; removal records a change to `null`.
- No event marks a pasted URL `externally_verified`. No LinkedIn page fetch,
  metadata extraction or identity check occurs.
- Audit metadata contains the URL being changed but no tokens, secrets,
  unnecessary contact details or LinkedIn profile payloads.

The UI displays the field source from the existing `provenance` response
(`User entered`, `Imported`, `Externally verified` only when that source truly
exists, or `Source not recorded` for legacy rows).

## 5. Lead and Company UI changes

### Lead detail

The overview now includes a `LinkedIn Profile Reference` card with:

- the stored URL;
- an `Open LinkedIn profile` action in a new tab;
- `rel="noopener noreferrer"`;
- an explicit external-site/new-tab notice;
- a `Copy URL` action;
- the provenance label;
- a clear statement that BD_Copilot did not fetch or verify the page;
- an edit action for permitted users, including when no URL is recorded.

### Company detail

The account overview includes a matching `LinkedIn Company Page Reference`
card with the same external, copy, source and no-verification behavior.

### Forms

- Lead create and edit forms label the field as a personal profile and show
  the `/in/...` format. Clearing the field removes the reference.
- Company create and edit forms label the field as a company page and show the
  `/company/...` format. Clearing the field removes the reference.
- The new-account form now accepts a LinkedIn company URL and includes it in
  the duplicate check.
- No LinkedIn page is embedded, previewed or used to generate profile cards.

## 6. CSV workflow

Company and lead CSV import now:

- validates `linkedin_url` through the shared service before duplicate checks;
- normalizes accepted URLs before storage and comparison;
- rejects deceptive domains, unsafe schemes, userinfo, malformed values and
  wrong-kind URLs with row-level errors;
- detects exact duplicates against existing workspace records;
- detects duplicate URLs within the same preview/import batch;
- preserves the existing possible-duplicate warnings and explicit
  `allow_duplicates` behavior;
- records provenance as `imported` with the importing user;
- preserves workspace ownership from the authenticated context (no CSV
  workspace column is trusted);
- preserves existing formula-injection protection on CSV export.

## 7. OIDC connection lifecycle follow-up

Approved policy applied in this phase:

- **Membership removed:** delete the removed member's workspace-scoped
  `LinkedInConnection` row and encrypted local tokens, cancel pending OAuth
  authorizations, and write a safe audit event.
- **Membership suspended:** apply the same cleanup. Suspended members no longer
  have access; retaining dormant tokens would be unnecessary retention.
- **Reactivation:** does not restore deleted tokens. The member must authorize
  again if they want a connection.
- **Other workspaces:** connections belonging to the same user in unrelated
  workspaces are untouched.
- **Remote revocation:** no claim is made. The audit event records
  `remote_revocation: false`; users can also remove access in LinkedIn settings.

Audit action: `linkedin.connection_cleaned_up`, with reason
`membership_suspended` or `membership_removed`, connection id, scopes, consent
version and no token/profile material.

## 8. Permissions and workspace isolation

- Lead/company LinkedIn URL writes continue to use the existing
  `crm.create`/`crm.update` and record-level ownership/permission checks.
- Viewer remains read-only.
- Duplicate indexes and queries remain scoped to the active workspace.
- Cross-workspace tests confirm that the same URL can exist independently in
  two workspaces and that duplicate checks never reveal another workspace's
  records.
- OIDC cleanup is limited to the membership/workspace being changed.

## 9. Tests run

### Backend

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Result: **359 passed** in 158.54s.

Coverage includes URL normalization, deceptive domains, unsafe schemes,
userinfo, malformed values, host casing/trailing slash/tracking parameters,
kind mismatch, manual lead/company create-update-removal, provenance actor,
audit replacement/removal, exact duplicate matching and override, cross-workspace
isolation, CSV row errors, intra-batch duplicate URLs, import provenance,
suspension cleanup and unrelated-workspace preservation.

### Browser

```powershell
$env:BD_E2E_PYTHON='C:\Users\LOQ\Downloads\LinkedInTool\BD_Copilot\.venv\Scripts\python.exe'
node e2e\node_modules\@playwright\test\cli.js test
```

Result: **75 passed** in 4.7 minutes.

### JavaScript syntax

`node --check` passed for the modified frontend modules and the new browser
specification.

### Migrations

- Fresh database reaches Alembic head **0015**.
- Legacy upgrade preserves CRM rows, IDs and relationships.
- `data_provenance.updated_by_user_id` exists and is nullable.
- Foreign-key checks are clean.

### Original database

`bd_copilot.db` was not migrated or modified. Its SHA-256 remains:

`C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`

## 10. Remaining limitations

- URL validation cannot prove that a profile/company page exists, is authentic
  or belongs to the named CRM record. The UI states this explicitly.
- HTTP LinkedIn URLs on allowed hosts are normalized to HTTPS; this preserves
  legacy/manual input convenience. Other schemes are rejected.
- Unknown query parameters are preserved for storage but ignored for duplicate
  identity. Known tracking parameters are removed.
- Legacy rows are not rewritten by the migration. Duplicate comparison uses a
  conservative fallback for values that predate the strict validator.
- No LinkedIn page metadata, preview image, follower count, employee count or
  profile detail is fetched or displayed.
- No automatic Lead/Company creation, enrichment, merge, outreach, connection
  request, message, scrape, extension, Sales Navigator or Marketing capability
  was added.
- OIDC membership cleanup is local only; no public LinkedIn token-revocation
  endpoint is claimed.
- Other provenance call sites outside lead/company/CSV note flows do not yet
  populate `updated_by_user_id`; the column is available for later phases.

## 11. Migration/environment steps

Back up the database first, then apply Alembic to a verified copy:

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

No new environment variables are required for Phase 4C. Existing LinkedIn OIDC
configuration and encryption key-ring requirements remain unchanged.

## 12. Commit

Phase 4C implementation commit: **24a3680** (`feat: add phase 4c linkedin
crm url provenance`). Documentation commit: the follow-up commit containing
this file.
