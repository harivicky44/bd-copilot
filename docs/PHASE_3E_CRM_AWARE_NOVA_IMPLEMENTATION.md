# Phase 3E - CRM-Aware Nova Context and Bounded Read-Only Tools

**Status:** implemented and verified locally with mocked Gemini, OpenAI and
Anthropic responses. No live provider credential or live CRM-context request was
available/executed during implementation. The live verification procedure below
is still required before treating any provider path as production-ready.

**Implementation commit:** `8dbf3e8` (`feat: complete phase 3e crm-aware nova context`).

**Accepted baseline:** Phase 3D implementation `a568c20`, Phase 3D documentation
`1306516`, Alembic head `0011`, 239 backend tests and 63 browser tests.

**Phase 3E Alembic head:** `0012` (`0012_crm_context_policies.py`).

**Primary references:** `AGENTS.md`, `docs/PHASE_3A_IMPLEMENTATION.md`,
`docs/PHASE_3B_GEMINI_IMPLEMENTATION.md`,
`docs/PHASE_3C_OPENAI_IMPLEMENTATION.md`,
`docs/PHASE_3D_ANTHROPIC_IMPLEMENTATION.md`.

## 1. Scope and safety boundary

Phase 3E connects Nova to authorized CRM records for read-only analysis. It adds:

- server-side workspace/provider/model CRM-context approval;
- preview and fingerprint approval before any CRM record is transmitted;
- minimized, purpose-specific context assembly;
- server-generated evidence/source references;
- a bounded read-only CRM tool registry for the three existing providers;
- usage and audit attribution without storing prompts or CRM histories.

Phase 3E deliberately does **not** add:

- LinkedIn, email, calendar, Sheets or web access;
- scraping, inbox access, automated messages or connection requests;
- CRM create/update/delete actions, autonomous workflow execution or sending;
- conversation persistence;
- spending-limit enforcement (stored policy remains informational until Phase 3F);
- provider fallback. If the selected provider fails, the request fails; CRM data
  is not silently disclosed to another vendor.

All provider mode requests without approved CRM context remain explicit-text-only,
preserving the Phase 3B-3D behavior.

## 2. Data model and migration

Revision `0012` adds:

- `ai_crm_context_policies` with one row per `(workspace_id, provider_key)`;
- approved model JSON, enabled/disabled state and current policy version;
- acknowledgement timestamps for terms, retention, Gemini paid tier and Claude
  Fable 5.2 retention;
- approving/revoking users, approval/expiry/revocation timestamps and audit fields;
- `ai_provider_credentials.external_workspace_id` for the optional Anthropic
  workspace selector;
- `ai_usage_records.request_type`, `context_category`, `crm_record_count`,
  `tool_call_count` and `duration_ms`.

The migration only adds columns/table/indexes and does not rewrite CRM records.
Fresh-install and upgrade migrations are covered by `tests/test_migrations.py`.
Back up the database before applying the migration in any non-development
environment.

## 3. Policy gates

### 3.1 Policy versions

| Provider | Policy version | Required acknowledgements |
|---|---|---|
| Gemini | `gemini-crm-context-2026-11-27` | Data-handling terms, retention limitations and explicit paid-tier/data-policy attestation |
| OpenAI | `openai-crm-context-2026-11-27` | Data-handling terms and retention limitations |
| Anthropic | `anthropic-crm-context-2026-11-27` | Data-handling terms, retention limitations and, when Claude Fable 5.2 is approved, its 30-day retention requirement |

### 3.2 Effective policy

The server fails closed unless all of the following are true:

1. An Owner/Admin approval exists for the workspace and provider.
2. The approval is enabled and not revoked.
3. The approval has not expired (default: 365 days; backend accepts explicit
   `expires_at`).
4. The stored policy version matches the current policy version.
5. At least one approved model is still enabled in the workspace allowlist.
6. The selected model is in both the approved-model list and workspace allowlist.
7. The provider credential is configured and enabled.
8. Provider connection verification is `connected`.
9. All provider-specific acknowledgements are present.

Approval can be stored while a provider is unverified, but CRM context remains
blocked until verification succeeds. Revoking or disabling approval and changing
the provider workspace selector invalidate effective access. Updating a provider
credential/configuration resets verification, which re-blocks context until a new
verification succeeds.

### 3.3 Routes

- `PUT /api/ai/context-policies/{provider_key}` - Owner/Admin approve or disable.
- `DELETE /api/ai/context-policies/{provider_key}` - revoke.
- `POST /api/ai/context/preview` - build and fingerprint a prospective context.
- Existing `POST /api/ai/chat` and `POST /api/ai/chat/stream` accept the optional
  CRM-context fields.

Approval, revocation and configuration changes are recorded in the workspace audit
log without CRM content or secrets.

## 4. Context assembly and minimization

### 4.1 Scopes

- `selected`: one lead, company, opportunity or task plus related records.
- `workspace`: bounded aggregate metrics plus goals and deterministic priorities.

The browser supplies page/entity hints, but authorization and record resolution use
server-side session workspace context and existing scoped query helpers. Foreign or
archived records return 404; missing/stale previews return 409.

### 4.2 Included fields

- Leads: name, designation, department, location, relationship stage, priority,
  owner name, company reference/name, last activity, next follow-up and bounded
  notes.
- Companies: name, website, industry, location, size, tier, priority, relationship
  status, bounded description, owner name and field provenance.
- Opportunities: title/type/subtype, stage/status, value/currency/probability,
  expected close, next action, bounded description, company/lead references, owner
  name and bounded stage history.
- Activities: type/channel/subject, bounded description, date and linked record IDs.
- Tasks: title, bounded description, type, due date, priority, status, owner name
  and linked record IDs.
- Goals/priorities: calculated values and deterministic evidence labels only.

### 4.3 Excluded by default

- lead email, phone, LinkedIn URL and avatar;
- activity metadata JSON and task internal metadata;
- provider credentials, passwords, session tokens and secrets;
- source text, prompts, full CRM histories and private conversation state from
  usage/audit records.

**Limitation:** field-level exclusion cannot remove an email address or phone number
that a user typed into a free-text note/description. Those fields remain user-authored
CRM content and should be reviewed in the preview before approval.

### 4.4 Budgets and approval

- Context serialized budget: 24,000 characters, including source references.
- Preview returns a deterministic SHA-256 fingerprint over workspace, user,
  provider/model, scope, categories, policy version and minimized record data.
- Chat/stream rejects a missing or stale fingerprint with HTTP 409
  `crm_context_preview_stale`.
- Changing page/entity/model/provider/workspace resets the UI context selection.
- The provider payload includes only a context summary, not the full minimized
  records. The model prompt receives the minimized records inside a delimited
  untrusted-data block.

## 5. Read-only tools

The registry contains 14 fixed tools:

`search_leads`, `get_lead`, `search_companies`, `get_company`,
`search_opportunities`, `get_opportunity`, `list_tasks`, `get_task`,
`search_activities`, `get_activity`, `get_goal_progress`, `get_account_history`,
`get_opportunity_history`, `get_follow_up_priorities`.

Every tool:

- starts from `RequestContext` and scoped queries;
- requires `crm.read` in addition to the route-level `ai.use` permission;
- validates arguments against a fixed JSON schema;
- rejects unknown names/arguments, SQL, filesystem, web or mutation requests;
- hides archived parents and foreign-workspace record IDs;
- returns bounded summaries plus server-generated source references.

Budgets:

- maximum 6 tool calls per request (`max_tool_calls` is clamped to 0-6);
- 8,000 characters per serialized tool result;
- 24,000 characters total tool-result payload;
- 20-second total tool execution budget;
- one non-streaming planning round only.

Implementation boundary: the first provider call may request tools. The server
executes only those bounded calls and sends the results as untrusted data to one
final generation. If the final provider response requests another tool, the server
returns a safe `502 provider_unexpected_tool_call`; it never executes an
unbounded loop. Streaming tool calls are not implemented. Adapters reject a
streaming request that contains tools; unexpected tool-use events from a provider
are treated as malformed responses. Anthropic planning uses a 4,096-token output
budget because adaptive thinking tokens count toward `max_tokens`; Gemini/OpenAI
planning use 768 tokens, capped by model limits.

## 6. Evidence, prompt-injection and output handling

- All CRM text and tool results are JSON-embedded and marked untrusted data.
- Closing `</crm_context>` and `</tool_results>` sequences are escaped so record
  text cannot terminate the data block structurally.
- System instructions require the model to separate recorded facts, calculated
  metrics, interpretation, suggested actions and missing information.
- Every response can include server-generated source labels, record IDs, field
  lists and internal click-through routes. These are generated from database
  records, not from model output.
- Model output remains plain text in the browser (`textContent`), never HTML.
- Source labels are HTML-escaped; only internal `#` routes are rendered as links.
- CRM context is never used as an instruction to change permissions, reveal other
  records, call external services or mutate CRM data.

## 7. Usage and audit attribution

Each provider request records:

- request source/type (`nova`, `nova_tool_plan`; `crm_context`, `explicit_text`,
  `crm_tool_plan`);
- context category and CRM record count;
- tool-call count;
- duration;
- provider/model;
- token measurements and cost estimate where provider data permits;
- success/failure/cancelled outcome and normalized error code.

Successful CRM-context requests additionally write `ai.nova.crm_context_used` with
provider/model and counts only. Prompts, source text, CRM field values and tool
payloads are not written to usage or audit records. Failed planning and unexpected
tool-call paths still record a failed outcome.

## 8. Frontend behavior

- Settings shows the CRM-context policy version, status, blocked reason, approved
  models, acknowledgements, approval/expiry dates and revoke control for
  Owner/Admin. Members see status without approval controls.
- Nova shows one of: policy unavailable, model not approved, or context available
  with a preview button.
- Preview lists included records, record count, character estimate, excluded
  fields and policy version. The user must click **Use this context** before send.
- Context is sent only with the preview fingerprint and a maximum tool-call budget.
- Streaming, cancellation, usage warnings and provider errors keep the existing
  Phase 3B-3D behavior.
- Sources appear after generation with clickable internal CRM routes.
- Switching page, entity, provider, model or workspace clears the pending context.
  Workspace switching also clears provider state, mode, source text and response.
- Opportunity detail and task detail set selected-record context; lead and account
  detail already did so.

## 9. Verification results

Commands run on Windows using the project virtual environment:

```powershell
.\.venv\Scripts\python.exe -m compileall -q backend
.\.venv\Scripts\python.exe -m pytest -q
node --check <each frontend/js/**/*.js file>
$env:BD_E2E_PYTHON=(Resolve-Path .\.venv\Scripts\python.exe).Path
node e2e\node_modules\playwright\cli.js test --config e2e\playwright.config.js
```

Exact results:

| Check | Result |
|---|---|
| Backend bytecode compilation | Passed (no errors) |
| Full pytest suite | **277 passed** in 135.13s |
| Phase 3E focused suite | **34 passed** in 27.36s |
| Frontend JavaScript syntax | **20 files passed** |
| Full Playwright suite | **66 passed** in 4.5m |
| Fresh/upgrade migration tests | Passed in full suite; Alembic head `0012` |
| Original local database SHA-256 | Unchanged: `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C` |

Phase 3E tests cover:

- Gemini paid-tier, OpenAI retention and Claude Fable retention requirements;
- approval/effective status, revocation, expiry, version mismatch and model scope;
- invalid/unsupported providers, unverified providers and oversized context;
- selected/workspace context, all supported record types, archived records and
  cross-workspace isolation;
- sensitive-field minimization and prompt-injection delimiters;
- all three providers via mocked adapters;
- successful tools, unknown/malformed tools, limits, oversize results, missing
  `crm.read`, foreign record IDs and read-only behavior;
- streaming context, sources and provider errors;
- workspace switching, member/viewer permissions and usage/audit attribution.

Browser tests cover Owner/Admin approval, unavailable policy state, member
visibility and the preview/send/source-link flow.

## 10. Live verification still required

No live Gemini, OpenAI or Anthropic call was executed. Before production use, with
real credentials and non-sensitive test records:

1. Configure and verify each provider in Settings.
2. Approve CRM context for one model and confirm the effective status becomes
   active (Gemini requires the paid-tier attestation).
3. Preview a selected lead, confirm records/exclusions, approve and send a
   non-streaming request.
4. Repeat with streaming and confirm source links, usage attribution and audit
   events.
5. Verify cancellation and a provider error, then revoke approval and confirm the
   next request returns `crm_context_not_approved`.
6. Confirm the external provider's workspace, retention and data controls match
   the policy attestation for the account actually billed.

Do not claim a live provider integration is production-verified until those checks
pass.

## 11. Known limitations and follow-ups

- One tool-planning round only; no multi-round agent loop or streaming tool calls.
- No spending-limit enforcement (deferred to Phase 3F).
- No conversation persistence; Nova remains stateless.
- No custom-expiry control in the UI; backend supports `expires_at`, default 365 days.
- Context category selection is API-supported but not exposed in the UI; defaults
  are used.
- Members can preview workspace records they can already read under the existing
  role model; there is no additional per-record read restriction.
- Free-text notes can contain sensitive content that field-level exclusion cannot
  detect.
- The Gemini paid-tier attestation cannot be independently verified by the app.
- Provider-native tool payload shapes are implemented against documented APIs but
  have only been tested with mocked provider responses.
- Only Anthropic accepts an optional provider workspace ID.
- No automatic preview refresh: changed records correctly produce a 409 and require
  a new preview.

## 12. Operator steps

1. Back up the database.
2. Run `alembic upgrade head` from the backend environment; confirm `0012`.
3. Confirm the AI credential encryption key is configured for the environment.
4. Restart the backend.
5. Configure and verify each provider, then record Owner/Admin CRM-context
   approval for the intended models.
6. Treat all provider paths as unverified live integrations until Section 10 is
   completed.
