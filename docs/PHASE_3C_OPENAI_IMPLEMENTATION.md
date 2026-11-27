# Phase 3C - OpenAI Integration and Nova Provider Expansion

**Status:** implemented and verified locally with mocked OpenAI Responses API
responses. No live OpenAI credential was available during implementation, so the
operator live-verification procedure below has not been executed.

**Implementation commit:** the Phase 3C commit
(`feat: complete phase 3c openai nova integration`).

**Later phase:** Anthropic Claude generation and verification were added in Phase 3D. Statements below describe the Phase 3C state; see `docs/PHASE_3D_ANTHROPIC_IMPLEMENTATION.md` for current provider behavior.

**Primary references:** `docs/PHASE_3A_IMPLEMENTATION.md`,
`docs/PHASE_3B_GEMINI_IMPLEMENTATION.md`,
`OPENCODE_IMPLEMENTATION_ROADMAP.md`.

## 1. Official documentation reviewed

The implementation was based on current official OpenAI documentation, not
legacy Chat Completions samples:

- https://developers.openai.com/api/docs
- https://developers.openai.com/api/reference/responses/overview
- https://developers.openai.com/api/docs/guides/streaming-responses
- https://developers.openai.com/api/docs/guides/structured-outputs
- https://developers.openai.com/api/docs/guides/reasoning
- https://developers.openai.com/api/docs/guides/function-calling
- https://developers.openai.com/api/docs/guides/error-codes
- https://developers.openai.com/api/docs/guides/your-data
- https://developers.openai.com/api/docs/models
- https://developers.openai.com/api/docs/pricing
- https://developers.openai.com/api/docs/libraries

Key findings applied:

- The **Responses API** is the current recommended interface for new OpenAI
  integrations. Nova does not use legacy Chat Completions.
- `client.responses.create(...)` returns a `Response`; `stream=True` returns a
  `ResponseStreamEvent` sequence. Visible text arrives as
  `response.output_text.delta`. Reasoning events are separate and are not
  displayed.
- Structured output uses `text.format` with a JSON schema (`type`,
  `name`, `strict`, `schema`). There is no parsing of an untrusted model string
  into CRM actions.
- `store=false` disables Responses application-state storage. It does **not**
  disable OpenAI abuse-monitoring logs and is not a zero-retention guarantee.
- OpenAI documents that API content is not used for training by default, while
  abuse-monitoring logs may be retained for up to 30 days under default project
  controls.
- Reasoning tokens are billed as output tokens and count toward
  `max_output_tokens`. A too-small output cap can end with `status=incomplete`
  before visible text is produced.
- The official Python SDK default is `max_retries=2`. Nova sets
  `max_retries=0` because an automatically retried billable generation is not
  demonstrably safe here.
- Current model IDs and standard prices were captured on **2026-11-27**.
  Long-context pricing applies above **272K input tokens**.

## 2. SDK and transport choice

**Dependency:** `openai==3.60.0`, pinned in `requirements.txt`.

The SDK requires `httpx2>=2.12.0`, which is compatible with the already pinned
`google-genai==3.6.1` environment. A separate `httpx` import remains used by the
application and tests; `httpx2` is the OpenAI transport dependency.

Client construction:

```python
openai.OpenAI(
    api_key=credential,
    timeout=60.0,
    max_retries=0,
)
```

The asynchronous path uses the same timeout and retry policy through
`AsyncOpenAI`. Every client and stream is closed in a `finally` block.

The adapter deliberately does not use:

- Chat Completions;
- `previous_response_id` or conversation state;
- background responses;
- automatic continuation;
- automatic provider or model fallback;
- tools/function calling;
- web search or external research.

## 3. OpenAI model catalog

`backend/app/ai/openai_adapter.py` exposes these stable models. No preview model
is enabled by this phase.

| Model ID | Role | Context | Max output | Input / cached / output (short) | Long input / cached / output |
|---|---|---:|---:|---|---|
| `gpt-6.2-astra` | Flagship reasoning | 1,050,000 | 128,000 | $8 / $0.40 / $40 | $16 / $0.80 / $60 |
| `gpt-6.2-sol` | Recommended everyday default | 1,050,000 | 128,000 | $2 / $0.10 / $10 | $4 / $0.20 / $15 |
| `gpt-6.1-terra` | Efficient writing/visual reasoning | 1,050,000 | 128,000 | $1 / $0.05 / $5 | $2 / $0.10 / $7.50 |
| `gpt-6-luna` | Cost-efficient high-volume work | 1,050,000 | 128,000 | $0.10 / $0.01 / $0.50 | $0.20 / $0.02 / $0.75 |

All four declare streaming, JSON schema/structured output, vision and reasoning
capabilities. The phase does not automatically alter any workspace model
allowlist; an Owner or Admin must explicitly enable models.

### Catalog refresh process

1. Review the official models, deprecations and pricing pages.
2. Update the adapter model IDs, capability metadata and prices.
3. Add a new versioned pricing entry with an effective date; never overwrite
   historical prices.
4. Update model and pricing tests plus this document.
5. Do not automatically change existing workspace allowlists.

## 4. Adapter architecture

`OpenAIAdapter` implements the provider-neutral contract:

- `generate(request, credential)` returns `AIResponse`.
- `stream(request, credential)` returns a synchronous `AIStreamEvent` iterator.
- `async_stream(request, credential)` is used by the authenticated SSE route.
- `verify_connection(credential, model_id)` performs a minimal verification.

Request construction:

- Exactly one user turn is supported in Phase 3C.
- System messages become the Responses `instructions` field.
- The user turn is the explicit Nova source text and/or custom message.
- `store` is always `False`.
- `max_output_tokens` is clamped to the selected model's catalog limit.
- Nova uses 4,096 maximum output tokens for OpenAI reasoning models so reasoning
  plus visible text has room to complete. Gemini's accepted 900-token default is
  unchanged.
- Reasoning effort maps from Nova's `thinking_level`: Nova uses `low`; OpenAI
  verification uses `minimal`.
- Temperature and top-p are not sent, matching the safe-parameter approach used
  for current Gemini models.
- `tools` is rejected with a normalized invalid-request error.
- JSON schema output uses strict `text.format`; malformed JSON is rejected.
- Usage mapping reads only provider-reported fields:
  - `input_tokens`
  - `output_tokens`
  - `input_tokens_details.cached_tokens`
  - `output_tokens_details.reasoning_tokens`
  - `total_tokens`
  - raw safe provider usage metadata
- The response ID is used as the provider request ID; the SDK API request header
  ID is retained in provider metadata when present.
- Incomplete, failed, cancelled, refused and empty responses become normalized
  errors rather than fabricated text.

## 5. Nova workflow

The existing Nova endpoints now support:

- `template` - unchanged deterministic local drafts using workspace CRM context.
- `provider` - explicit `gemini` or `openai` selection.

Provider-mode rules:

- `provider` and `model` are required.
- The model must be in the selected provider's static catalog and enabled in
  the workspace allowlist.
- OpenAI and Gemini are generation-capable. Anthropic returns
  `provider_generation_unavailable` and is never called.
- Only `source_text` and `custom_message` from the request are sent.
- `entity_id` is ignored in provider mode; no lead, company, activity,
  opportunity, task, goal or signal is retrieved.
- No CRM tool calling, database mutation, external research or message sending
  is implemented.
- Template mode is never used as a silent fallback when a provider fails.
- The response includes provider/model metadata, usage, request ID and whether
  usage attribution was recorded.

## 6. Streaming

The existing authenticated endpoint remains:

```text
POST /api/ai/chat/stream
```

The server-side SSE contract remains:

- `start` - provider response ID.
- `delta` - visible text only.
- `usage` - provider token metadata.
- `done` - completion and usage-recording state.
- `error` - normalized safe provider error.

OpenAI behavior:

- `response.output_text.delta` is forwarded.
- Reasoning summary/text events are ignored and never shown.
- `response.refusal.done` becomes a content-policy error.
- `response.failed`, `response.incomplete` and `error` events are normalized.
- A stream that ends without `response.completed` is a malformed response.
- The SDK stream and async client are closed in `finally`, including browser
  cancellation/disconnect paths.
- `stream_nova` records `cancelled` usage when the request is aborted.
- The browser appends text with `textContent`, never `innerHTML`.

## 7. Connection verification

`POST /api/ai/providers/openai/verify?model=...`

- Requires `ai.providers.manage` (Owner/Admin).
- Uses the encrypted workspace credential, decrypted only server-side.
- Uses the selected allowed model; if omitted, the recommended model when
  allowed, otherwise the first allowed model.
- Sends exactly one static prompt: `"Reply with the single word OK."`.
- Sends `max_output_tokens=256`, `reasoning.effort="minimal"`,
  `store=false`, no tools and no CRM context.
- Records verification status, checked timestamp, model and provider request ID.
- Writes a usage record with `request_source="verification"` and
  `success`/`failed`.
- Returns a normalized error without the credential.
- Marks `connected` only after OpenAI returns a valid response.
- Displays the warning that verification may incur API charges and that
  `store=false` is not a zero-retention guarantee.

Changing or removing a credential resets verification. Removing the verified
model from the allowlist also resets verification.

## 8. Data privacy and retention

Nova sends no CRM records in Phase 3C. Provider mode sends only text explicitly
pasted by the user, and the UI warns that it must not contain confidential client
content unless workspace policy allows it.

OpenAI-specific statements:

- API content is not used to train OpenAI models by default.
- Abuse-monitoring logs may be retained for up to 30 days by default.
- `store=false` avoids application-state storage but does not guarantee zero
  retention.
- The application cannot independently verify a project's OpenAI retention or
  Zero Data Retention configuration.
- Credentials stay encrypted at rest under the Phase 3A AES-256-GCM key ring and
  are never returned to the browser, audit metadata or logs.

## 9. Usage and pricing

Migration `0010` adds nullable `reasoning_tokens` to `ai_usage_records`.

Usage behavior:

- Provider-reported token values are stored as reported.
- Missing values stay `NULL`, not zero.
- Cached input tokens must not exceed input tokens.
- Reasoning tokens are stored separately and included in usage totals.
- Provider usage metadata is sanitized before persistence.
- `backend/app/ai/openai_pricing.py` is versioned as
  `openai-pricing-2026-11-27` with effective dates.
- The catalog uses the documented 272K input-token short/long-context boundary.
- Batch, Flex, Fast/Ultrafast, background-window discounts, data-residency
  uplift, free credits, taxes and negotiated rates are outside the estimate.
- If a model/date/token field is not covered, cost stays `None`; no price is
  invented.
- Spending limits remain stored but **not enforced**. Phase 3F owns enforcement.

## 10. APIs added or changed

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/ai/chat` | Template, Gemini or explicit OpenAI generation |
| `POST` | `/api/ai/chat/stream` | Authenticated Gemini/OpenAI SSE stream |
| `POST` | `/api/ai/providers/openai/verify` | Real minimal OpenAI verification |
| `GET` | `/api/ai/providers` | Includes OpenAI catalog, generation availability, verification request ID and safe errors |
| `POST` | `/api/ai/selection/validate` | Rejects Anthropic and unapproved/unknown models |

Existing Gemini, template, credential and usage routes remain compatible.
Additive response fields are `generation_available`, `verification_request_id`,
`supports_reasoning`, `reasoning_tokens` and OpenAI model catalog entries.

## 11. Tests and exact results

Run from the project root:

```powershell
.\.venv\Scripts\python.exe -m compileall -q backend
.\.venv\Scripts\python.exe -m pytest -q
$env:BD_E2E_PYTHON=(Resolve-Path .\.venv\Scripts\python.exe).Path
& $node e2e\node_modules\playwright\cli.js test --config e2e\playwright.config.js
```

Observed results on 2026-11-27:

- **Backend: 198 passed.**
- **Phase 3C OpenAI suite: 32 passed** in `tests/test_phase_3c_openai.py`.
- **Migration tests: 5 passed**; Alembic head is `0010`.
- **Browser: 60 passed** across 15 specs, including 3 new Phase 3C workflows.
- Frontend JavaScript syntax checks passed (20 files).
- Original `bd_copilot.db` SHA-256 remains
  `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`.

Phase 3C coverage includes:

- SDK retry/timeout configuration;
- Responses API request shape and `store=false`;
- model catalog and reasoning capabilities;
- text generation and usage extraction;
- structured JSON output and malformed JSON rejection;
- streaming, hidden reasoning, usage and stream/client cleanup;
- interruption, refusal, failed events, rate limit, quota, billing, timeout,
  outage, malformed response and validation errors;
- connection verification success/failure, request ID, timestamp and usage;
- Nova explicit-text-only context, `entity_id` exclusion, model allowlists,
  no automatic substitution, member permissions and cross-workspace isolation;
- usage persistence failure reporting;
- versioned pricing, long-context tier, unknown prices and null tokens;
- Gemini regression coverage.

All OpenAI calls in automated tests are mocked. **No live OpenAI request was
executed in this environment.**

## 12. Live verification procedure

Do not commit real API keys, place them in source control, or send real CRM data
during verification.

1. Configure the Phase 3A key ring in the server environment.
2. Start the application with a migrated database (`alembic upgrade head`).
3. Sign in as a workspace Owner or Admin.
4. Open **Settings -> AI Providers -> OpenAI**.
5. Confirm the card shows the OpenAI data-retention note.
6. Paste an OpenAI API key from a secret manager or temporary test project.
7. Enable `gpt-6.2-sol` (or another approved model) and save.
8. Select the verification model and click **Verify connection**.
9. Confirm the status changes to **Connected**, a timestamp and provider request
   ID appear, and usage appears in the usage panel.
10. In Nova, select **OpenAI**, choose the approved model and paste synthetic
    text only, for example:
    `Synthetic: Jordan is a producer at Example Studio. Draft a short follow-up.`
11. Confirm the streamed draft appears, cancellation works, usage is attributed,
    and no CRM record text appears in the provider request.
12. Remove the test credential or disable the provider when finished.

If verification fails, use the normalized error shown in the UI. Do not claim
the connection is live until OpenAI returns a successful response.

## 13. Known limitations

- No live OpenAI credential was available during implementation; automated tests
  use mocked SDK responses. The live procedure above remains an operator step.
- Model IDs, capabilities and prices require periodic review against OpenAI's
  documentation.
- No automatic retries, provider fallback or model substitution.
- No Anthropic implementation.
- No CRM context retrieval, tool calling, record mutation, web search or external
  research in Phase 3C.
- `store=false` is not a zero-retention guarantee; workspace policy must approve
  any confidential content sent to a provider.
- Usage costs are standard paid-tier estimates; actual billing, credits,
  processing tier, residency and negotiated rates may differ.
- Spending limits are stored but not enforced.
- There is no persisted per-user provider/model preference.
- SSE requires browser `ReadableStream` support; current target browsers support
  it.

## 14. Migration and environment steps

1. Back up the database before applying migration `0010`.
2. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

   This adds `openai==3.60.0` alongside `google-genai==3.6.1` and the Phase 3A
   `cryptography` key-ring support.
3. Keep the credential-encryption key ring outside the database:

   ```text
   AI_CREDENTIAL_ENCRYPTION_KEYS="1:<generated-key>"
   AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION=1
   ```

4. Run `alembic upgrade head` against the intended `DATABASE_URL`.
5. Verify `alembic_version` is `0010`.
6. Restart the API process.
7. Do not run the development seeder against an existing user database.
8. The original `bd_copilot.db` was not migrated or modified; the SHA-256 hash
   above proves it is unchanged.

To roll back `0010`, downgrade to `0009`. This drops only the nullable
`reasoning_tokens` column; no CRM rows are rewritten. Back up first.
