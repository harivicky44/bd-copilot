# Phase 3B — Google Gemini Integration and First Working Nova Generation

**Status:** implemented and verified locally with mocked provider responses. No live Gemini account credential was available during implementation, so the live connection procedure below remains an operator step.

**Implementation commit:** `b3f945f` (`feat: complete phase 3b gemini nova integration`).

**Later phase:** OpenAI generation and verification were added in Phase 3C, and Anthropic Claude in Phase 3D. Statements below describe the Phase 3B state; see `docs/PHASE_3D_ANTHROPIC_IMPLEMENTATION.md` for current provider behavior.

**Primary references:** `docs/PHASE_3A_IMPLEMENTATION.md`, `docs/PHASE_2F_IMPLEMENTATION.md`, `docs/PHASE_2_ACCEPTANCE_MATRIX.md`.

## 1. Official Gemini documentation reviewed

The implementation was based on the current official documentation, not legacy sample code:

- https://ai.google.dev/gemini-api/docs
- https://ai.google.dev/gemini-api/docs/get-started
- https://ai.google.dev/gemini-api/docs/interactions-overview
- https://ai.google.dev/gemini-api/docs/streaming
- https://ai.google.dev/gemini-api/docs/text-generation
- https://ai.google.dev/gemini-api/docs/models
- https://ai.google.dev/gemini-api/docs/pricing
- https://ai.google.dev/gemini-api/docs/billing
- https://ai.google.dev/gemini-api/docs/api-errors
- https://ai.google.dev/gemini-api/docs/troubleshooting
- https://aistudio.google.com/api-reference/api-versions

Key findings applied:

- The **Interactions API** is the recommended interface for new projects and is generally available on the stable `v1` API. `generateContent` is legacy.
- `google-genai` 3.x defaults to `v1`; earlier SDKs defaulted to `v1beta`. The adapter pins `v1` explicitly so an environment variable cannot silently change transport.
- Interactions use `client.interactions.create(...)`, `store=false` for stateless one-shot calls, `stream=True` for SSE events, and the step-delta event contract.
- Current supported models include the Gemini 4 family, Gemini 3.8/3.6 Flash, Gemini 3.5 Flash-Lite, Gemini 3.1 Flash-Lite and preview models such as Gemini 3.1 Pro Preview and Gemini 3 Flash Preview.
- The current SDK is `google-genai` 3.6.1, which is the version pinned in `requirements.txt`.

## 2. SDK and transport choice

**Dependency:** `google-genai==3.6.1`.

**Why pinned:** the SDK major version changed the default API version from `v1beta` to `v1`; pinning makes the transport and event models reproducible. The adapter also passes:

```python
types.HttpOptions(
    api_version="v1",
    timeout=60_000,
    retry_options=types.HttpRetryOptions(attempts=1),
)
```

- No legacy `google-generativeai` package is used.
- No local inference, LM Studio or Ollama path exists.
- The SDK's automatic retry is disabled (`attempts=1`) and `automatic_continuation=False` is set because a retried or silently continued generation may already have been billed. Transient failures are surfaced to the user; no provider or model fallback occurs.
- Every generation uses `store=False` to opt out of Interactions server-side storage. Google's own data-use and retention terms still apply.

## 3. Gemini model catalog

`backend/app/ai/adapters.py` now exposes these documented models:

| Model ID | State | Role |
|---|---|---|
| `gemini-4-hydrogen` | Stable | Recommended general-purpose default |
| `gemini-4-carbon` | Stable | Frontier reasoning |
| `gemini-4-argon` | Stable | Efficient Gemini 4 reasoning |
| `gemini-4-neon` | Stable | Complex knowledge work |
| `gemini-3.8-flash` | Stable | Long-horizon agentic/enterprise Flash |
| `gemini-3.6-flash` | Stable | Previous-generation Flash |
| `gemini-3.5-flash-lite` | Stable | Cost-efficient high-volume model |
| `gemini-3.1-flash-lite` | Stable | Low-latency lightweight model |
| `gemini-3.1-pro-preview` | Preview | Preview reasoning model |
| `gemini-3-flash-preview` | Preview | Preview Flash model |

Each descriptor records text generation, streaming, structured output/JSON schema, function calling and vision capability flags, context limit and output limit. The catalog uses a conservative 65,536 output-token cap even where Google documents long-decoding up to 1M tokens. Actual limits are enforced by the adapter against the model descriptor and by the provider.

`gemini-4-hydrogen` is the recommended initial model. No workspace allowlist is changed automatically; an Owner/Admin must enable it. The old Phase 3A `gemini-3.5-flash` entry and deprecated 2.5 models were removed from the active catalog.

### Catalog refresh process

1. Review the official models and deprecations pages.
2. Update `GeminiAdapter.models` with exact model IDs, stable/preview status and capabilities.
3. Update `backend/app/ai/pricing.py` with a new catalog version and effective dates.
4. Update model catalog tests and the documentation table.
5. Do not automatically alter existing workspace allowlists. Admins must review and enable/disable the new entries.
6. Re-run backend and browser suites and record the new catalog version.

## 4. Adapter architecture

`GeminiAdapter` implements the provider-neutral contract:

- `generate(request, credential)` → `AIResponse`
- `stream(request, credential)` → synchronous `AIStreamEvent` iterator
- `async_stream(request, credential)` → asynchronous iterator used by the SSE route
- `verify_connection(credential, model_id)` → minimal live verification

The adapter:

- Creates a fresh `google.genai.Client` per request using only the decrypted workspace credential.
- Sends one user turn; multi-turn stateless history is intentionally not enabled in Phase 3B.
- Converts system messages into `system_instruction`.
- Passes `max_output_tokens` and `thinking_level` within safe bounds.
- Does not send `temperature`/`top_p`/`top_k` for current models because Google documents that Gemini 4 and 3.6+ ignore them.
- Supports JSON schema output through the Interactions `response_format` contract.
- Rejects generic tool/function requests and multi-turn requests with a clear `invalid request` error, keeping CRM tool calling out of scope.
- Ignores thought summaries and thought signatures in streaming output; only visible text deltas are sent onward.
- Extracts token usage from the provider response without inventing missing fields.
- Uses the provider interaction ID as the request ID.
- Closes the SDK stream and client in `finally` blocks, including cancellation paths.

Normalized errors cover authentication, permission, model unavailable, invalid request, rate limit, quota/payment, timeout, provider unavailable, malformed response, safety/refusal, and usage persistence failures.

## 5. Nova generation workflow

The existing Nova endpoints now support an explicit mode:

- `template` — existing deterministic local template behavior, using CRM context.
- `provider` — Gemini via the provider-neutral adapter.

Provider-mode rules:

- Only `provider="gemini"` is accepted in Phase 3B. OpenAI and Anthropic requests return `422` and never call a provider.
- A model is required and must be enabled in the workspace allowlist.
- Only `source_text` and `custom_message` supplied in the request are included in the Gemini prompt.
- `entity_id` is ignored in provider mode; no lead, company, activity, opportunity, task, goal or signal is retrieved.
- No CRM tool calling, database mutation or external research is implemented.
- Prompt actions map to drafting instructions only: connection note, first message, follow-up, email, meeting agenda, proposal note, company summary, service recommendation, contact suggestion, hiring-signal summary, analysis and general BD brief.
- Template mode is never used as a silent fallback when Gemini fails. Errors are shown truthfully.
- Suggested external actions remain empty; Nova never sends a message.

## 6. Streaming

The authenticated endpoint is:

```text
POST /api/ai/chat/stream
```

It returns `text/event-stream`.

Server events:

- `start` — request ID.
- `delta` — visible text only.
- `usage` — provider token metadata.
- `done` — completion and whether usage was recorded.
- `error` — normalized provider error.

The client parses SSE using `ApiService.novaStream`. The Nova panel:

- Appends text incrementally with `textContent` (never raw HTML).
- Shows a Cancel button while generating.
- Aborts the fetch with `AbortController` on cancellation.
- The server checks `request.is_disconnected()` and closes the provider stream through `contextlib.aclosing`.
- Provider stream and SDK client close in `finally`.
- Duplicate sends are blocked by `isGenerating`.
- Internal thoughts, credentials and request metadata are not displayed.
- Browser disconnection records a `cancelled` usage row when possible.

## 7. Connection verification

`POST /api/ai/providers/gemini/verify?model=...`

- Requires `ai.providers.manage` (Owner/Admin).
- Decrypts the workspace credential server-side.
- Uses an allowed model (recommended default if allowed, otherwise the selected allowed model).
- Sends exactly one minimal request: `"Reply with the single word OK."`, `max_output_tokens=8`, `thinking_level="minimal"`, `store=false`.
- Does not send CRM context.
- Records `verification_status`, `verification_checked_at`, model, request ID, or a normalized failure code/message.
- Writes a usage record with `request_source="verification"` and status `success`/`failed`.
- Displays the warning that verification may consume a small amount of API quota.
- Marks `connected` only after the provider actually responds successfully.
- OpenAI and Anthropic verification still return `501`.

Changing or removing the credential resets verification. Removing the verified model from the allowlist also resets verification.

## 8. Usage and pricing

`AIUsageRecord` now stores nullable token fields so a missing provider field is stored as unknown, not zero:

- input tokens
- output tokens
- cached input tokens
- total tokens
- estimated USD cost
- provider request ID
- status (`success`, `failed`, `cancelled`)
- sanitized provider usage metadata
- user/workspace attribution and timestamp

`backend/app/ai/pricing.py` is a versioned standard-paid-tier catalog (`gemini-api-pricing-2026-11-27`) with effective-date entries. It handles the December 1, 2026 Gemini 4 Carbon/Argon change, the January 1, 2027 Flash change and the 3.1 Pro 200k-token tier. If a model/date is not covered, cost is `None`; no price is invented.

Estimated cost is explicitly labeled as an estimate. The application cannot determine free-tier eligibility, prepay balance, discounts or actual Google billing. Spending limits remain stored but **not enforced**; Phase 3F owns enforcement.

## 9. Data privacy and free-tier restriction

Google documents that:

- Free-tier content may be used to improve Google products.
- Paid-tier content is not used for that purpose.
- The application cannot independently verify a Google project's billing tier.

Phase 3B therefore:

- Sends no CRM records automatically.
- Uses only explicitly supplied user text.
- Shows a UI warning before Gemini source input.
- Keeps synthetic data in tests and the live verification procedure.
- Does not claim Gemini is approved for confidential client CRM context. Phase 3E requires a separate paid-tier/data-policy approval gate before real CRM context is transmitted externally.

## 10. APIs added or changed

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/ai/chat` | Template or explicit Gemini generation |
| `POST` | `/api/ai/chat/stream` | Authenticated SSE Gemini stream |
| `POST` | `/api/ai/providers/gemini/verify` | Real minimal Gemini verification |
| `POST` | `/api/ai/outreach` | Template or explicit Gemini generation alias |
| `POST` | `/api/ai/company` | Template or explicit Gemini generation alias |
| `POST` | `/api/ai/report-analysis` | Template or explicit Gemini generation alias |

The existing provider settings and usage APIs remain unchanged except for Gemini verification availability/state and model catalog updates.

A small Accounts page render-token guard was added while integrating the additional Nova provider-status refresh. It prevents an older company-detail request from overwriting a newer company selection after create/edit, without changing CRM behavior.

## 11. Tests and exact results

Run from the project root:

```powershell
.\.venv\Scripts\python.exe -m compileall -q backend
.\.venv\Scripts\python.exe -m pytest -q
$env:BD_E2E_PYTHON=(Resolve-Path .\.venv\Scripts\python.exe).Path
& $node e2e\node_modules\playwright\cli.js test --config e2e\playwright.config.js
```

Observed results:

- **Backend: 166 passed.**
- **Phase 3B backend regressions: 25 passed** in `tests/test_phase_3b_gemini.py`.
- **Migration tests: 5 passed**; Alembic head is `0009`.
- **Browser: 57 passed** across 14 specs, including 3 new Phase 3B workflows.
- Frontend JavaScript syntax checks passed.
- Original `bd_copilot.db` SHA-256 remains `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C` (unchanged).

Coverage includes successful generation, structured JSON output, streaming, usage extraction, missing usage metadata, invalid credentials, model unavailable, rate limits, quota exhaustion, timeout, provider unavailable, malformed responses, safety refusal, permission errors, template-mode separation, model allowlists, no fallback, verification success/failure, usage persistence failure, cancellation/upstream close, cross-workspace credential isolation (Phase 3A), secret redaction, and no CRM context in provider requests.

All provider calls in automated tests are mocked. **No live Gemini request was executed in this environment.**

## 12. Live verification procedure

Do not commit real API keys or place them in `.env` source control.

1. Configure the Phase 3A key ring in the server environment.
2. Start the application with a migrated database (`alembic upgrade head`).
3. Sign in as a workspace Owner or Admin.
4. Open **Settings → AI Providers → Google Gemini**.
5. Paste a Gemini API key into the credential field. Use a secret-manager-injected value where possible.
6. Enable `gemini-4-hydrogen` (or another approved model) and save.
7. Select the verification model and click **Verify connection**.
8. Confirm the provider status changes to **Connected** and a verification timestamp appears.
9. In Nova, select **Gemini**, choose the approved model and paste synthetic text only, for example:
   `Synthetic: Jordan is a producer at Example Studio. Draft a short follow-up.`
10. Confirm the streamed draft appears, usage appears in the provider usage panel, and the audit log records verification without the key.
11. Remove the test credential when finished.

If verification fails, inspect the normalized error shown in the UI. Do not claim the connection is live until the provider returns a successful response.

## 13. Known limitations

- No live Gemini credential was available for a real end-to-end call during implementation. Automated tests use mocked SDK responses; the operator must perform the live procedure.
- The static catalog and price catalog require periodic review against Google's documentation.
- No automatic retries: transient failures are surfaced to the user to avoid repeating potentially billed requests.
- No automatic provider or model fallback.
- No CRM context retrieval, tool calling, record mutation or external research.
- No OpenAI or Anthropic implementation.
- Usage cost is a standard paid-tier estimate; free-tier/quota/billing state is unknown.
- Spending limits are stored but not enforced.
- Model allowlists are workspace-scoped; there is no persisted per-user model preference.
- No key rotation UI; multiple key versions are supported by the Phase 3A key ring, but credentials must be replaced to re-encrypt under a newer active key.
- The app cannot independently verify Google's billing tier or enforce free-tier data-use restrictions. Phase 3E requires an explicit paid-tier/data-policy gate.
- SSE requires browser `ReadableStream` support; current target browsers are supported.

## 14. Migration/environment steps

1. Back up the database.
2. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

   This adds `google-genai==3.6.1` alongside the Phase 3A `cryptography` key-ring support.
3. Keep the Phase 3A key ring outside the database:

   ```text
   AI_CREDENTIAL_ENCRYPTION_KEYS="1:<generated-key>"
   AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION=1
   ```
4. Run `alembic upgrade head` with the intended `DATABASE_URL`.
5. Verify `alembic_version` is `0009`.
6. Restart the API process.
7. Do not run the development seeder against an existing user database.
8. The original `bd_copilot.db` was not migrated or modified during verification; the hash above proves it is unchanged.

If downgrading from `0009` to `0008`, null token measurements are converted to zero by the migration before the token columns regain non-null constraints. Back up first.
