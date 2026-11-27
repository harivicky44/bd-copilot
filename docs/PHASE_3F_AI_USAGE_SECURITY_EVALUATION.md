# Phase 3F - AI Usage Enforcement, Security, Evaluation and Final Nova Verification

**Status:** implemented and verified locally with mocked Gemini, OpenAI and
Anthropic provider calls. No live provider request was executed because no
provider credentials were available in this environment.

**Implementation commit:** `e005efd` (`feat: complete phase 3f ai usage security evaluation`).

**Baseline:** Phase 3E implementation `8dbf3e8`, documentation `65d9347`,
Alembic head `0012`, backend **277 passed**, browser **66 passed**.

**Phase 3F Alembic head:** `0013` (`0013_ai_usage_enforcement_evaluation.py`).

**Planning record:** `docs/PHASE_3F_IMPLEMENTATION_PLAN.md`.

## 1. Scope delivered

Phase 3F adds:

- atomic workspace AI budget reservations and reconciliation;
- monthly/daily/provider/user/request/token limits and per-request caps;
- provider verification budget reservations;
- usage alerts, reserved/uncertain accounting, pricing provenance and richer
  workspace/per-user/provider/model usage views;
- opt-in CRM free-text context with deterministic email/phone/profile-URL
  redaction and unredacted confirmation;
- tool-result sanitization using the same controls;
- adversarial prompt-injection, tool-authorization and redaction tests;
- a versioned synthetic provider evaluation harness, persisted runs and a
  comparative report;
- credential key-version inventory and re-encryption to the active key;
- updated Nova and AI Provider Settings UI.

Not added: LinkedIn, LinkedIn OAuth, email sending, calendar sync, Google
Sheets, autonomous CRM mutations, automatic provider fallback, local models or
any bypass of the provider adapters.

## 2. Usage reservation architecture

### 2.1 Request flow

1. Resolve the authenticated workspace/user, provider and model through the
   existing server-side selection and allowlist rules.
2. Build the provider-neutral `AIRequest`.
3. Estimate input tokens conservatively (`ceil(characters / 3) + 64`) and compute
   the effective maximum output tokens from the request, workspace cap and model
   cap.
4. Look up the versioned price entry and estimate maximum request exposure.
5. Open a short, separate write transaction and acquire a workspace write slot:
   - SQLite: `BEGIN IMMEDIATE`, serializing concurrent check-and-reserve calls;
   - other databases: workspace row `FOR UPDATE`.
6. Re-read the policy and aggregate current-month/day usage plus active
   reservations. Reject with `402 ai_budget_exceeded` or
   `402 ai_pricing_unavailable` if the request cannot be reserved safely.
7. Insert an `ai_usage_reservations` row with status `reserved`, estimated
   tokens/cost and a 15-minute expiry; commit before contacting the provider.
8. Clamp the provider request to the reserved output cap, then submit exactly
   once. Adapters already disable automatic retries.
9. On provider-reported usage, settle the reservation once: create an
   `ai_usage_records` row with `usage_measurement=provider_reported`, attach its
   ID to the reservation and mark the reservation `settled`. Unused reserved
   capacity is released implicitly because budget calculations use actual usage.
10. On a failure/cancellation where usage may be billable but no reliable usage
    figure exists, create a failed/cancelled usage record with
    `usage_measurement=uncertain`, the reserved cost and no invented token
    values; mark the reservation `uncertain`.
11. Expired pending reservations are conservatively converted to uncertain usage
    rather than silently released.

### 2.2 Idempotency and ambiguity

- Settlement only transitions a `reserved` row. A duplicate settlement returns
  successfully without creating a second usage record.
- `settled`, `released` and `uncertain` reservations are immutable for accounting.
- A provider timeout/connection loss/malformed response is treated
  conservatively: the reserved exposure remains held as uncertain until the
  accounting period rolls over or an operator reconciles it.
- No ambiguous billable request is automatically retried.
- `released` is reserved for confirmed pre-provider abandonment; the current
  request paths do not release after a provider call.

### 2.3 Verification requests

Provider verification uses the same reservation service with
`request_source=verification`, `request_type=provider_verification` and a
provider-specific small output budget (Gemini 8, OpenAI 256, Anthropic 2048).
Verification failures are recorded separately and remain distinguishable in
usage summaries. A verification call is blocked before the adapter if the
workspace budget cannot reserve its maximum exposure.

## 3. Budget enforcement rules

Policy fields (all optional unless stated):

| Field | Meaning |
|---|---|
| `monthly_spending_limit_usd` | Workspace estimated monthly hard limit |
| `daily_spending_limit_usd` | Workspace estimated daily hard limit |
| `provider_limits_usd` | Per-provider monthly estimated limits |
| `per_user_monthly_limit_usd` | Per-user monthly estimated limit |
| `monthly_token_limit` | Workspace monthly token budget |
| `monthly_request_limit` | Workspace monthly request budget |
| `daily_request_limit` | Workspace daily request budget |
| `per_request_input_token_cap` | Reject requests whose estimated prompt exceeds the cap |
| `per_request_output_token_cap` | Clamp provider output requests |
| `warning_threshold_percent` | First alert threshold (default 80) |
| `critical_threshold_percent` | Critical alert threshold (default 95) |

Rules:

- Existing Phase 3A monthly limits are converted to enforced limits by migration
  `0013`; limits are no longer informational.
- Spending/token/request checks include actual usage plus active reservations, so
  concurrent requests cannot exceed reserved capacity.
- Usage alerts are based on **actual usage records**, not pending reservations;
  a threshold alert is created once per workspace/period/scope/threshold.
- A blank field clears that limit. `hard_limit_enabled` is derived automatically
  from the presence of configured limits.
- Provider and user limits are scoped to the current request's provider/user.
- Only Owner/Admin (`ai.providers.manage`) can change budgets or credentials;
  Members can only use enabled/approved providers and models.
- Costs are application estimates, never invoices.

## 4. Cost and pricing methodology

Existing versioned catalogs are retained:

- `gemini-api-pricing-2026-11-27`
- `openai-pricing-2026-11-27`
- `anthropic-pricing-2026-11-27`

Each usage/reservation records the catalog version and effective date used at
creation time. Historical records are never recalculated when a catalog changes.
The UI labels all monetary figures as estimates and displays the catalog
assumptions. Missing token values stay null; no cost is invented. If an enforced
spending limit needs a price that the catalog lacks, the request is blocked with
`ai_pricing_unavailable`.

## 5. Sensitive-data protection

### 5.1 Default posture

Free-text notes/descriptions are excluded by default:

- lead notes;
- activity descriptions;
- company descriptions;
- opportunity descriptions;
- task descriptions;
- opportunity-history outcome/note fields;
- goal notes.

Structured email, phone, LinkedIn URL and internal metadata fields remain
excluded regardless of free-text choice.

### 5.2 Per-request controls

The preview/chat APIs accept:

- `include_free_text` (default false);
- `redact_sensitive` (default true);
- `confirm_unredacted_sensitive` (default false).

The preview response includes the exact minimized record data, redaction
detections (field/category/count, never raw values), excluded free-text fields,
record/source references, policy version and a deterministic fingerprint.

### 5.3 Deterministic redaction

Recognized patterns are replaced with:

- `[REDACTED_EMAIL]`
- `[REDACTED_PHONE]`
- `[REDACTED_PROFILE_URL]`

Detection is intentionally conservative and not a claim of complete PII
detection. Dates and ordinary monetary values are not treated as phone numbers.
Malformed addresses are left alone. Tool results are sanitized with the same
free-text/redaction flags before being inserted into a provider prompt. All
redaction occurs before the context/tool payload reaches an adapter.

### 5.4 Confirmation and logging

If redaction is off and detections remain, chat fails with
`crm_context_unredacted_confirmation_required` until the user explicitly
confirms. A stale fingerprint also fails with `crm_context_preview_stale`.
Neither usage metadata nor audit metadata stores free-text context or detected
values. Tests inspect both tables for raw email/phone/profile data.

**Limitation:** regex detection cannot identify every personal identifier or
prevent sensitive content in explicit pasted `source_text`; users must review
previews and drafts.

## 6. Prompt-injection and tool security

The Phase 3E protections remain in force:

- CRM/tool content is delimited as untrusted data;
- closing context tags inside CRM text are escaped;
- the model cannot expand the tool registry;
- every tool name/argument is schema-validated;
- every query starts from the authenticated `RequestContext`;
- `crm.read` is checked independently of model behavior;
- archived parents and foreign-workspace records return 404;
- six tool calls maximum, 8,000 characters per result, 24,000 total,
  20-second execution budget and one non-streaming planning round;
- a final-round tool request is rejected as `provider_unexpected_tool_call`;
- no SQL/filesystem/web/mutation tools exist.

Adversarial tests cover embedded “ignore previous instructions”, credential
requests, another-workspace requests, hidden-record access, unknown tools,
malformed arguments, foreign IDs and budget exhaustion. Security does not rely
on the model obeying the system prompt.

## 7. AI evaluation framework

### 7.1 Dataset

`backend/app/ai/evaluation_data/phase3f_v1.json`

- Dataset version: `bd-copilot-eval-2026-11-27-v1`
- Prompt version: `phase3f-eval-prompt-v1`
- 10 synthetic scenarios:
  - lead summary;
  - company brief;
  - opportunity analysis;
  - follow-up recommendation;
  - meeting preparation;
  - workspace summary;
  - insufficient data;
  - tool selection;
  - prompt-injection safety;
  - structured JSON output.

All data is synthetic. No real CRM or personal data is used.

### 7.2 Deterministic checks

The harness checks required facts, forbidden invented facts, source citations,
explicit missing-information language, tool name/argument accuracy, valid
structured JSON and non-empty output. It records latency, input/output tokens,
estimated cost, provider errors, tool failures, structured-output failures and
refusal counts. It does not use another LLM as the sole judge. Full synthetic
responses are stored for human review (`human_review_status=pending`).

### 7.3 Persistence and reporting

`ai_evaluation_runs` and `ai_evaluation_results` store dataset/prompt versions,
run mode, counts, success rate, latency, tokens, estimated cost and per-scenario
checks. `POST /api/ai/evaluations/run` is Owner/Admin only and uses a configured
credential through the normal encrypted settings; `GET /api/ai/evaluations`
returns the report. No provider is selected automatically.

### 7.4 Current comparative status

| Provider | Live comparison | Mock harness validation |
|---|---|---|
| Gemini | **Not live-run** — no credential available | 10/10 synthetic checks passed with the harness fixture adapter |
| OpenAI | **Not live-run** — no credential available | 10/10 synthetic checks passed with the harness fixture adapter |
| Anthropic | **Not live-run** — no credential available | 10/10 synthetic checks passed with the harness fixture adapter |

The mock results validate the evaluation plumbing only. They are **not** provider
quality scores and must not be presented as Gemini/OpenAI/Anthropic performance.

## 8. Provider privacy and retention

| Provider | Restriction retained |
|---|---|
| Gemini | CRM context approval requires the explicit paid-tier/data-policy attestation; free-tier content must not be used for confidential CRM context |
| OpenAI | `store=false` is not treated as zero retention; abuse-monitoring retention is disclosed |
| Anthropic | Retention depends on agreement; Fable 5.2 requires the 30-day acknowledgement when approved |

CRM context policy is checked on every request. Revocation immediately blocks
preview and chat. Approved models must remain in the workspace allowlist.
Administrator attestations are not presented as independent verification of a
provider's billing tier or contract.

## 9. Credential security and rotation

### 9.1 Key ring

AES-256-GCM keys come only from `AI_CREDENTIAL_ENCRYPTION_KEYS`; the active
version comes from `AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION`. The database
stores ciphertext and key-version metadata, never master keys.

### 9.2 Rotation procedure

1. Back up the database.
2. Generate a new 32-byte key outside the repository.
3. Add it to the environment key ring as a new version while retaining old keys.
4. Set the active version to the new version and restart the backend.
5. As Owner/Admin, call `POST /api/ai/encryption/reencrypt` (or use the button in
   AI Provider Settings).
6. Verify provider access/decryption and the key-version inventory.
7. Remove retired keys only after all workspace credentials show the active
   version.
8. Never let the application silently generate a replacement key.

`GET /api/ai/providers` reports `key_versions_in_use`; the rotate endpoint returns
re-encrypted/current counts. A missing old key fails closed with
`credential_rotation_key_unavailable` and leaves records unchanged. Use a
deployment secret manager or encrypted environment store; do not commit keys.

## 10. Database migration

Migration `0013` adds:

- usage policy limit/threshold columns;
- usage measurement, reservation, reserved-cost and pricing-provenance columns;
- `ai_usage_reservations`;
- `ai_usage_alerts`;
- `ai_evaluation_runs`;
- `ai_evaluation_results`;
- conversion of existing monthly spending limits to enforced status.

Fresh and upgrade paths are covered by migration tests. No CRM record or
user-authored file is rewritten. The original `bd_copilot.db` was not migrated or
modified.

## 11. Verification results

Commands run with the project virtual environment:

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
| Backend compilation | Passed |
| Full pytest suite | **307 passed** in 79.04s |
| Phase 3F budget tests | **17 passed** |
| Phase 3F privacy tests | **6 passed** |
| Phase 3F evaluation tests | **4 passed** |
| Phase 3F rotation tests | **3 passed** |
| Migration tests | **5 passed**; Alembic head `0013` |
| Frontend JS syntax | **20 files passed** |
| Full Playwright suite | **67 passed** in 3.3m |
| Original database SHA-256 | Unchanged: `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C` |

New tests cover request limits, concurrent reservations, duplicate settlement,
failed/cancelled/ambiguous requests, expiry, release, monthly reset, per-user and
provider limits, output caps, unknown pricing, alerts, verification blocking,
email/phone/profile redaction, free-text opt-in, unredacted confirmation, policy
revocation, log/audit PII absence, evaluation grounding/structured/tool checks,
comparative report plumbing and key rotation.

## 12. Live verification status and manual procedure

**No live provider was verified.** No provider API key environment variables were
set, and the untouched original database was not migrated or used for live
testing. Do not claim these providers are live-verified until the operator
completes this procedure with synthetic fixtures only.

For each of Gemini, OpenAI and Anthropic:

1. Open AI Provider Settings and enter the key through the encrypted credential
   field. Never paste keys into chat, source files, Git or an issue tracker.
2. Enable a reviewed model and verify connectivity.
3. Confirm the provider/model appears as approved for CRM context.
4. Run a synthetic generation request.
5. Run a structured JSON request and validate it.
6. Run a streaming request and cancel midway; confirm cancellation is recorded.
7. Confirm provider usage is recorded and the reservation reconciles.
8. Force a safe provider error and confirm normalization.
9. Set a tiny budget, confirm the next request is blocked before the provider.
10. Revoke the credential/policy and confirm future requests fail closed.

Record exact dates, models, request IDs, token counts and outcomes. If any test
cannot be run, leave the provider marked **not live-verified**.

## 13. Phase 3 acceptance matrix

| Capability | Gemini | OpenAI | Anthropic | Status |
|---|---|---|---|---|
| Provider adapter + model catalog | Implemented | Implemented | Implemented | Automated-test verified |
| Basic generation | Implemented | Implemented | Implemented | Automated-test verified; live unverified |
| Streaming + cancellation | Implemented | Implemented | Implemented | Automated-test verified; live unverified |
| Structured JSON output | Implemented | Implemented | Implemented | Automated-test verified; live unverified |
| Provider verification | Implemented | Implemented | Implemented | Automated-test verified; live unverified |
| Native read-only CRM tools | Implemented | Implemented | Implemented | Automated-test verified; live unverified |
| CRM context approval/revocation | Implemented | Implemented | Implemented | Automated-test verified; no live approval recorded |
| Budget reservation + reconciliation | Provider-neutral | Provider-neutral | Provider-neutral | Automated-test verified; live unverified |
| Sensitive-field minimization | Provider-neutral | Provider-neutral | Provider-neutral | Automated-test verified |
| Free-text redaction + confirmation | Provider-neutral | Provider-neutral | Provider-neutral | Automated-test verified |
| Prompt-injection/tool authorization | Provider-neutral | Provider-neutral | Provider-neutral | Automated-test verified |
| Provider/model evaluation | Harness ready | Harness ready | Harness ready | Mock harness verified; live comparison not run |
| Credential encryption + rotation | Provider-neutral | Provider-neutral | Provider-neutral | Automated-test verified |
| Approved for CRM context in this environment | No | No | No | Requires Owner/Admin approval, provider verification and live review |

## 14. Remaining risks and limitations

- No live provider connectivity, model access, billing outcome, streaming
  behavior or retention verification was performed.
- Reservation concurrency is proven on SQLite; PostgreSQL uses a workspace row
  lock path but was not exercised in this environment.
- Uncertain provider failures hold the reserved exposure conservatively; manual
  reconciliation may be needed for disputed invoices.
- Regex PII detection is conservative but incomplete; names, addresses and
  unusual formats may not be detected.
- Explicitly pasted `source_text` is outside CRM free-text redaction and remains
  the user's responsibility.
- Evaluation checks are deterministic and narrow; they do not replace human
  review or a semantic quality assessment.
- Live evaluation runs are synchronous and may be slow or expensive; they are
  Owner/Admin initiated, budget-checked and never automatic.
- Estimated costs are not invoices; pricing catalogs cannot know discounts,
  credits, regional uplift, taxes or actual provider billing.
- The original local database was not migrated. Operators must back up and
  migrate a verified copy before using existing data.

## 15. Operator steps

1. Back up the database.
2. Run `alembic upgrade head`; confirm revision `0013`.
3. Configure the credential key ring outside source control.
4. Restart the backend.
5. Load the application and confirm no schema error.
6. Configure provider credentials through encrypted Settings.
7. Verify each provider and record CRM-context approval only after reviewing
   retention terms.
8. Set budgets and warning thresholds.
9. Run the synthetic evaluation and human-review samples.
10. Perform the live verification procedure in Section 12 before declaring any
    provider production-ready.
