# Phase 3D - Anthropic Claude Integration and Third Nova Provider

**Status:** implemented and verified locally with mocked Anthropic Messages API
responses. No live Anthropic credential was available during implementation, so
the operator live-verification procedure below has not been executed.

**Implementation commit:** the Phase 3D feature commit
(`feat: complete phase 3d anthropic nova integration`). The documentation
follow-up records the exact commit hash.

**Primary references:** `docs/PHASE_3A_IMPLEMENTATION.md`,
`docs/PHASE_3B_GEMINI_IMPLEMENTATION.md`,
`docs/PHASE_3C_OPENAI_IMPLEMENTATION.md`,
`OPENCODE_IMPLEMENTATION_ROADMAP.md`.

## 1. Official Anthropic documentation reviewed

The implementation was based on current official Anthropic documentation:

- https://platform.claude.com/docs/en/claude_api_primer
- https://platform.claude.com/docs/en/api/messages/create
- https://platform.claude.com/docs/en/api/messages/stream
- https://platform.claude.com/docs/en/build-with-claude/structured-outputs
- https://platform.claude.com/docs/en/cli-sdks-libraries/sdks/python
- https://platform.claude.com/docs/en/about-claude/models
- https://platform.claude.com/docs/en/about-claude/pricing
- https://platform.claude.com/docs/en/about-claude/model-deprecations
- https://platform.claude.com/docs/en/api/errors
- https://platform.claude.com/docs/en/manage-claude/api-and-data-retention

Key findings applied:

- The current interface is the **Messages API** (`client.messages.create`).
  Nova does not route Claude through the OpenAI Responses contract.
- `max_tokens` is required. Thinking tokens count toward it, so verification and
  Nova use explicit budgets large enough to include adaptive thinking.
- Current models use **adaptive thinking**; manual `thinking.type="enabled"` is
  rejected by Claude 4.7 and later models. Nova requests
  `thinking={"type":"adaptive","display":"omitted"}` and never displays thinking
  content.
- Structured output uses `output_config.format` with
  `{"type":"json_schema","schema": ...}`. It is native constrained decoding, not
  prompting alone.
- Streaming uses raw events: `message_start`, content-block events,
  `message_delta` and `message_stop`.
- Usage reports input tokens, output tokens, cache creation input tokens, cache
  read input tokens and optional thinking-token details. Total input is defined
  as `input_tokens + cache_creation_input_tokens + cache_read_input_tokens`.
- The SDK default retry policy is two retries (three attempts); Nova disables
  retries.
- The SDK default timeout is 10 minutes; Nova sets a 120-second explicit timeout.
- Anthropic's default retention is not a zero-data-retention guarantee. Claude
  Fable 5.2 is a Covered Model that requires 30-day data retention.
- Sonnet 4.5 and Opus 4.5 are deprecated/retiring on Anthropic-operated
  platforms and are not in the active catalog. Retired and previous-generation
  models are not active defaults.

## 2. SDK and transport choice

**Dependency:** `anthropic==2.14.0`, pinned in `requirements.txt`.

The SDK uses `httpx2>=2.0.0`, compatible with the existing OpenAI and
`google-genai` transport stack. Client construction:

```python
anthropic.Anthropic(
    api_key=credential,
    timeout=120.0,
    max_retries=0,
)
```

The asynchronous path uses `AsyncAnthropic` with the same policy. SDK clients and
streams are closed in `finally` blocks.

Deliberately not used:

- legacy completion APIs;
- provider-level retries;
- tools/function calling;
- server tools, web search or code execution;
- prompt prefill;
- `temperature`, `top_p` or `top_k` (removed in API version `2026-10-21`);
- provider or model fallback;
- CRM context retrieval.

## 3. Model catalog

`backend/app/ai/anthropic_adapter.py` exposes current active models. All are
stable, support text and image input, streaming, native JSON schema output,
tools and adaptive reasoning. No workspace allowlist is changed automatically.

| Model ID | Role | Context | Max output | Input / output | 5m cache write / cache read |
|---|---|---:|---:|---|---|
| `claude-fable-5-2` | Premium frontier analysis. Requires 30-day retention. | 1M | 128K | $8 / $40 | $10 / $0.20 |
| `claude-opus-5-5` | Complex business analysis and long-running reasoning. | 1M | 128K | $4 / $20 | $5 / $0.20 |
| `claude-sonnet-5-5` | Recommended general-purpose Nova default. | 1M | 128K | $2 / $10 | $2.50 / $0.10 |
| `claude-haiku-5-5` | Cost-efficient classification and summarization. | 1M | 128K | $0.10 / $0.50 up to 100K prompt tokens; $0.50 / $2.50 above | $0.125 / $0.01 up to 100K; $0.625 / $0.05 above |

Notes:

- `claude-sonnet-5-5` is the recommended Nova default for general drafting.
- `claude-fable-5-2` is optional and clearly marked as requiring 30-day
  retention. It is not the default.
- No active preview model is included. `claude-mythos-preview` is deprecated.
- Previous-generation Haiku 4.5 and deprecated Opus 4.5/Sonnet 4.5 are excluded
  from the active catalog.
- Existing workspace allowlists are not modified. Models that remain in the
  catalog keep working; any removed model is never substituted.

### Catalog refresh process

1. Review the official models, deprecations and pricing pages.
2. Update exact model IDs, status, capabilities, context and output limits.
3. Update `backend/app/ai/anthropic_pricing.py` with a new version and effective
   date; never overwrite historical prices.
4. Update tests and this document.
5. Do not automatically alter existing workspace allowlists.

## 4. Structured outputs

`AnthropicAdapter` supports native JSON schema output through:

```python
output_config={
    "format": {
        "type": "json_schema",
        "schema": schema,
    }
}
```

It also supports Nova's additive optional `response_format="json_schema"` and
`json_schema` fields, so structured output is available through the same
provider-neutral orchestration layer. The Nova UI remains plain-text; API
callers can request JSON output explicitly.

The adapter validates the schema locally before sending it:

- local `$ref`, `$defs` and `definitions` are supported;
- external and recursive references are rejected;
- `oneOf`, `not`, numeric/string constraints and unsupported array constraints
  are rejected;
- `additionalProperties` must be absent or `false`; missing values are filled as
  `false` for object schemas;
- `required` entries must exist in `properties`;
- `enum`/`const` values must be scalar;
- supported string formats are checked.

Responses are parsed and validated against the same schema. Malformed JSON,
missing required fields, wrong types and unexpected fields become normalized
malformed-response errors. Provider-side schema rejection becomes a safe
invalid-request error. `response_format="json_object"` is rejected because
Anthropic requires a schema for native structured output; Nova does not silently
fall back to prompt-only JSON.

## 5. Adapter architecture

`AnthropicAdapter` implements the common contract:

- `generate(request, credential)` returns `AIResponse`.
- `stream(request, credential)` returns a synchronous event iterator.
- `async_stream(request, credential)` is used by Nova's SSE route.
- `verify_connection(credential, model_id)` performs a minimal real request.

Request construction:

- exactly one user turn is supported in Phase 3D;
- system messages become the Messages `system` field;
- only explicit text becomes the user message;
- `max_tokens` is required by the provider and is clamped to catalog limits;
- Nova uses 4,096 output tokens for Claude so adaptive thinking and visible
  output both fit; Gemini's accepted 900-token default is unchanged;
- `thinking` is adaptive with display omitted;
- `output_config.effort` maps `minimal` to `low`; Nova and verification use
  `low`;
- tools are rejected with a normalized invalid-request error;
- temperature/top-p/top-k are never sent;
- thinking blocks are ignored and never returned in visible content;
- usage maps cache creation, cache read and thinking tokens without inventing
  missing values;
- provider metadata retains only IDs, stop reason, service tier, speed and
  inference geography.

Normalized errors cover authentication, permission, model/resource not found,
rate limit, quota/spend cap, billing, timeout, overload/outage, malformed
response, refusal, context/output limits, structured-output failure, streaming
interruption and usage persistence failures.

## 6. Nova workflow

Nova now offers four explicit modes:

- Template.
- Gemini.
- OpenAI.
- Claude.

Anthropic follows the same restrictions as Phases 3B and 3C:

- `provider` and `model` are required;
- the model must be in the static catalog and workspace allowlist;
- only `source_text` and `custom_message` are sent;
- `entity_id` is ignored; no CRM record is retrieved;
- no tools, web search, external research or CRM mutation;
- no automatic provider or model fallback;
- Claude failures never fall back to Gemini, OpenAI or Template.

The Nova UI labels the provider **Claude** and displays a retention warning that
distinguishes the default retention position from the 30-day requirement for
Claude Fable 5.2. Members see only workspace-approved models; Owners/Admins
manage credentials and allowlists.

## 7. Streaming

The authenticated endpoint remains:

```text
POST /api/ai/chat/stream
```

The internal SSE contract remains `start`, `delta`, `usage`, `done` and `error`.

Anthropic native event mapping:

- `message_start` -> `start` and initial usage;
- `content_block_start` text -> optional initial delta;
- `content_block_delta` `text_delta` -> visible `delta`;
- `thinking_delta`, `signature_delta`, `input_json_delta` and citation deltas
  are ignored;
- `message_delta` -> cumulative usage and stop reason;
- `message_stop` -> final `usage` and `done`.

The adapter records only final aggregate usage. Thinking content is never
logged, surfaced in SSE, or included in API responses. Missing `message_stop`,
missing final stop reason, empty visible text, refusal and max-token stops are
normalized. Upstream streams and clients close in `finally`, including browser
cancellation/disconnection.

## 8. Connection verification

`POST /api/ai/providers/anthropic/verify?model=...`

- Requires `ai.providers.manage` (Owner/Admin).
- Decrypts only the authenticated workspace's Anthropic credential.
- Uses the selected allowed model; if omitted, uses the recommended allowed
  model or the first allowed model.
- Sends the static prompt `"Reply with the single word OK."`.
- Uses `max_tokens=2048`, adaptive thinking with display omitted, low effort,
  no tools, no system/CRM context.
- Records verification status, timestamp, selected model and provider request
  ID.
- Writes a usage row with `request_source="verification"` and
  `success`/`failed`.
- Returns normalized errors without the credential or raw provider body.
- Marks `connected` only after a valid provider response.
- Discloses that verification may incur API charges and that retention must not
  be assumed to be zero.

Changing/removing a credential resets verification. Removing the verified model
from the allowlist also resets it.

## 9. Usage and pricing

Migration `0011` adds nullable `cache_creation_input_tokens`. Existing
`cached_input_tokens` represents cache reads for all providers.

Anthropic mappings:

| Provider field | Stored field |
|---|---|
| `input_tokens` | `input_tokens` |
| `output_tokens` | `output_tokens` |
| `cache_creation_input_tokens` | `cache_creation_input_tokens` |
| `cache_read_input_tokens` | `cached_input_tokens` |
| `output_tokens_details.thinking_tokens` | `reasoning_tokens` |
| derived input+cache+output | `total_tokens` |

Total tokens are derived from provider-reported fields because Anthropic does
not return a separate total. Missing provider values stay null. Provider usage
metadata is sanitized; no prompt, thinking content or credential is stored.

`backend/app/ai/anthropic_pricing.py` is versioned as
`anthropic-pricing-2026-11-27`. It includes standard input, output, 5-minute
cache-write, 1-hour cache-write and cache-read rates, plus Haiku's 100K
prompt-token tier. Cost estimates assume 5-minute cache writes because Nova does
not request prompt caching. Batch, fast mode, data residency, discounts, taxes
and negotiated rates are outside the estimate. Missing prices stay `None`.
Spending limits remain stored but **not enforced**; Phase 3F owns enforcement.

## 10. APIs and changes

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/ai/chat` | Template, Gemini, OpenAI or Claude generation |
| `POST` | `/api/ai/chat/stream` | Authenticated provider SSE stream |
| `POST` | `/api/ai/providers/anthropic/verify` | Real minimal Claude verification |
| `GET` | `/api/ai/providers` | Includes Claude catalog, verification state and safe errors |
| `POST` | `/api/ai/selection/validate` | Enforces provider availability and workspace allowlists |

Additive fields: `cache_creation_input_tokens` on usage responses,
`response_format`/`json_schema` on Nova requests, and Claude catalog entries.
Existing Gemini and OpenAI behavior is preserved.

## 11. Tests and exact results

Run from the project root:

```powershell
.\.venv\Scripts\python.exe -m compileall -q backend
.\.venv\Scripts\python.exe -m pytest -q
$env:BD_E2E_PYTHON=(Resolve-Path .\.venv\Scripts\python.exe).Path
& $node e2e\node_modules\playwright\cli.js test --config e2e\playwright.config.js
```

Observed results on 2026-11-27:

- **Backend: 239 passed.**
- **Phase 3D Anthropic suite: 41 passed** in `tests/test_phase_3d_anthropic.py`.
- **Migration tests: 5 passed**; Alembic head is `0011`.
- **Browser: 63 passed** across 16 specs, including 3 new Phase 3D workflows.
- Frontend JavaScript syntax checks passed (20 files).
- Original `bd_copilot.db` SHA-256 remains
  `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`.

Coverage includes generation, structured output, schema rejection, streaming,
thinking hiding, cancellation, cache/thinking usage, missing usage, verification
success/failure, authentication, permission, rate limit, quota, billing, model
unavailable, timeout, outage, malformed response, refusal, streaming
interruption, credential redaction, cross-workspace isolation, model allowlists,
no fallback, no CRM leakage, usage persistence failure, pricing tiers, Gemini
regression and OpenAI regression.

All Anthropic calls in automated tests are mocked. **No live Anthropic request
was executed in this environment.**

## 12. Live verification procedure

Do not commit real API keys or send real CRM data during verification.

1. Configure the Phase 3A credential key ring.
2. Start the application with `alembic upgrade head`.
3. Sign in as a workspace Owner or Admin.
4. Open **Settings -> AI Providers -> Anthropic Claude**.
5. Confirm the retention warning, including the Fable 5.2 30-day requirement.
6. Paste an Anthropic API key from a secret manager or temporary test project.
7. Enable `claude-sonnet-5-5` and save.
8. Select the verification model and click **Verify connection**.
9. Confirm **Connected**, a timestamp and provider request ID appear, and usage
   is attributed.
10. In Nova select **Claude**, choose an approved model, paste synthetic text
    only, and send it.
11. Confirm streaming, cancellation, safe errors and usage attribution.
12. Remove the test credential or disable the provider when finished.

If verification fails, use the normalized error in the UI. Do not claim the
connection is live until Anthropic returns a successful response.

## 13. Known limitations

- No live Anthropic credential was available during implementation; automated
  tests use mocked responses. The live procedure remains an operator step.
- Model IDs, capabilities, prices and deprecations require periodic review.
- No automatic retries, provider fallback or model substitution.
- No CRM context retrieval, tools, web search, record mutation or external
  research in Phase 3D.
- Anthropic retention depends on the organisation's agreement. ZDR is not
  assumed, and Fable 5.2 requires 30-day retention.
- Structured output is available through the API/orchestration layer; the Nova
  UI remains plain-text in this phase.
- Usage cost is a published standard-rate estimate; batch/fast mode, residency,
  discounts and taxes are not modelled.
- Spending limits are stored but not enforced.
- There is no persisted per-user provider/model preference.
- SSE requires browser `ReadableStream` support.

## 14. Migration/environment steps

1. Back up the database.
2. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

   This adds `anthropic==2.14.0` alongside `openai==3.60.0`,
   `google-genai==3.6.1` and the Phase 3A `cryptography` key-ring support.
3. Keep the credential key ring outside the database:

   ```text
   AI_CREDENTIAL_ENCRYPTION_KEYS="1:<generated-key>"
   AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION=1
   ```

4. Run `alembic upgrade head` against the intended `DATABASE_URL`.
5. Verify `alembic_version` is `0011`.
6. Restart the API process.
7. Do not run the development seeder against an existing user database.
8. The original `bd_copilot.db` was not migrated or modified; the SHA-256 hash
   proves it is unchanged.

To roll back `0011`, downgrade to `0010`. This drops only the nullable
`cache_creation_input_tokens` column; no CRM records or existing usage values
are rewritten. Back up first.
