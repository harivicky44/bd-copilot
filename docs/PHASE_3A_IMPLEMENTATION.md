# Phase 3A — Provider-Neutral Architecture and Secure Workspace Credentials

**Status:** implemented and verified locally; awaiting owner review before Phase 3B.

**Later phases:** Gemini generation/verification was added in Phase 3B, OpenAI in Phase 3C, and Anthropic Claude in Phase 3D. Statements below describe the Phase 3A state; see `docs/PHASE_3D_ANTHROPIC_IMPLEMENTATION.md` for current provider behavior.

**Scope:** provider-neutral AI architecture, encrypted workspace credentials, provider policy/allowlists, safe provider administration UI, and usage/spending architecture. No external AI provider is called, connected or marked verified in this phase.

**Primary references:** `docs/PHASE_2F_IMPLEMENTATION.md`, `docs/PHASE_2_ACCEPTANCE_MATRIX.md`, `AGENTS.md`.

## 1. Architecture

### 1.1 Supported cloud providers only

The registry in `backend/app/ai/registry.py` contains exactly:

| Provider key | Display name | Adapter |
|---|---|---|
| `gemini` | Google Gemini | `GeminiAdapter` |
| `openai` | OpenAI | `OpenAIAdapter` |
| `anthropic` | Anthropic Claude | `AnthropicAdapter` |

LM Studio, Ollama, local inference, browser-based inference and any other local runtime are deliberately absent. An unknown provider returns `422 unsupported_provider`.

### 1.2 Common contract

`backend/app/ai/types.py` defines the provider-neutral request/response contract:

- `AIRequest` — model, messages, temperature, max output tokens, response format, JSON schema, tools, metadata and stream flag. It has no credential field.
- `AIResponse` — provider, model, content, finish reason, usage, request ID, timestamp and provider metadata.
- `AIStreamEvent` — start/delta/usage/done/error events.
- `AIUsage` — input, output, cached and total tokens plus provider-specific usage.
- `AIModelCapabilities` — streaming, tools, JSON schema, vision, context limit and output limit.
- `AIModelDescriptor` — provider, model ID, display name, description, preview flag and capabilities.
- `ProviderErrorInfo` — normalized serializable error metadata.

`backend/app/ai/errors.py` defines normalized provider errors: authentication, rate limit, timeout, invalid request, context length, content policy, unavailable, adapter-not-implemented, verification-unavailable and unsupported-provider.

`backend/app/ai/adapters.py` defines the adapter interface and the three cloud adapters. In Phase 3A every adapter deliberately raises:

- `AIProviderAdapterNotImplementedError` for generation and streaming.
- `AIVerificationUnavailableError` for connection verification.

No provider SDK, HTTP client or vendor endpoint is used by the AI package. No CRM data is assembled or transmitted.

### 1.3 Model catalog and allowlists

The static Phase 3A catalog contains current published model IDs with capability metadata:

- Gemini: `gemini-3.5-flash`, `gemini-3.1-pro-preview`, `gemini-3.1-flash-lite`
- OpenAI: `gpt-6.2-astra`, `gpt-6.2-sol`, `gpt-6.1-terra`, `gpt-6-luna`
- Anthropic: `claude-fable-5-2`, `claude-opus-5-5`, `claude-sonnet-5-5`, `claude-haiku-5-5`

Preview models are explicitly flagged. The catalog was captured from provider documentation current on 2026-11-27 and is intentionally static in Phase 3A; it must be revalidated against the live provider APIs when Phase 3B is implemented.

Workspace admins enable a subset of each provider's catalog. The selection validator rejects:

- an unknown provider;
- an unknown model;
- a provider with no stored credential;
- a disabled provider;
- a model outside the workspace allowlist.

There is no default provider, automatic fallback or model substitution. A failed selection returns an explicit error instead of trying another provider or model.

## 2. Credential security

### 2.1 Encryption

Credentials are encrypted with AES-256-GCM using the `cryptography` package.

- **Key ring:** supplied only through the environment variables
  - `AI_CREDENTIAL_ENCRYPTION_KEYS`
  - `AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION`
- **Format:** comma/newline-separated `version:base64-32-byte-key` entries.
- **No fallback:** an empty, malformed or missing key ring raises `CredentialEncryptionUnavailable`. There is no hardcoded or generated fallback key.
- **Authenticated encryption:** a random 12-byte nonce is used per credential, and AES-GCM associated data binds the ciphertext to:
  - workspace ID;
  - provider key;
  - encryption key version.
- **Storage:** only the base64 nonce+ciphertext envelope and the key version are stored in `ai_provider_credentials`. The plaintext API key is never stored.
- **Rotation-ready:** multiple key versions can coexist. Existing ciphertext decrypts with its recorded version; new/replaced credentials use the active version. There is no automated re-encryption job yet.
- **Failure behavior:** missing-key credential writes return `503 credential_encryption_unavailable`. The UI disables credential entry and explains that the server key ring is not configured.

The test suite generates a fresh key ring per test run; the E2E server does the same. No test key is committed to source control.

### 2.2 Secret handling rules

- Request bodies use `SecretStr`; plaintext is read only inside the credential service.
- API responses have no field capable of carrying plaintext, ciphertext or key material.
- Audit events record provider key, enabled state, allowed-model count, credential-changed flag and key version—never the key, ciphertext, prefix or suffix.
- Usage metadata is filtered for secret-like keys and values are bounded.
- Error messages for invalid keys are generic and do not echo the submitted value.
- The legacy unused `GEMINI_API_KEY` environment setting was removed; provider credentials are workspace-managed only.

### 2.3 Replacement and removal

- `PUT /api/ai/providers/{provider_key}` with `api_key` replaces the stored credential, re-encrypts with the active key version and writes `ai.provider.credential_replaced`.
- First configuration writes `ai.provider.credential_configured`.
- `DELETE /api/ai/providers/{provider_key}/credential` clears the ciphertext/key version, disables the provider immediately and writes `ai.provider.credential_removed`.
- An audit trail remains after removal.

## 3. Workspace permissions and isolation

New permission: `ai.providers.manage`, assigned to **Owner and Admin only**. Existing `ai.use` remains available to Owner, Admin, Manager and Member; Viewer has no AI use.

| Action | Permission |
|---|---|
| View provider catalog/status and validate manual selection | `ai.use` |
| Add/replace/remove credentials, enable providers, choose allowlists | `ai.providers.manage` |
| View workspace usage summary | `ai.providers.manage` |
| Configure spending limit | `ai.providers.manage` |

Every query is scoped by the authenticated `ctx.workspace.id`, never by a client-supplied workspace ID. The database enforces one provider row per workspace/provider. Cross-workspace tests encrypt identical provider keys under different workspaces and prove that ciphertexts and decrypted values remain isolated.

Members can see configured/enabled state and allowed models, but cannot read credentials or manage provider policy. They can only validate a provider/model pair that the workspace admin enabled.

## 4. APIs

All routes are under `/api` and require the normal session + CSRF protections for mutations.

| Method | Path | Permission | Purpose |
|---|---|---|---|
| `GET` | `/api/ai/providers` | `ai.use` | Safe provider list, encryption status, allowlists, capabilities and verification state |
| `PUT` | `/api/ai/providers/{provider_key}` | `ai.providers.manage` | Add/replace credential, set enabled state, set model allowlist |
| `DELETE` | `/api/ai/providers/{provider_key}/credential` | `ai.providers.manage` | Remove credential and disable provider |
| `POST` | `/api/ai/providers/{provider_key}/verify` | `ai.providers.manage` | Explicit `501`; verification is unavailable until Phase 3B |
| `POST` | `/api/ai/selection/validate` | `ai.use` | Validate manual provider/model selection against workspace policy |
| `GET` | `/api/ai/usage` | `ai.providers.manage` | Current-month token/cost/request summary by provider, model and user |
| `PUT` | `/api/ai/usage-policy` | `ai.providers.manage` | Store a workspace monthly spending limit (not enforced yet) |

The existing Nova template endpoints (`/api/ai/chat`, `/api/ai/outreach`, `/api/ai/company`, `/api/ai/report-analysis`) are unchanged and still use deterministic local templates. They do not read provider credentials or call any provider.

## 5. Provider management UI

Settings has a new **AI Providers** card. The drawer shows, for each provider:

- provider name and description;
- configuration status (`not_configured`, `disabled`, `configured_unverified`; `connected` is reserved and never produced in Phase 3A);
- credential state without any secret;
- enabled/disabled state and the models enabled for the workspace;
- capability metadata for each catalog model;
- Owner/Admin management controls when authorized;
- a disabled **Verify connection** button with the Phase 3B explanation;
- credential replacement and deliberate removal confirmation;
- a workspace monthly spending-limit editor and current-month usage summary.

Members see the read-only provider/model view and are told that credentials are managed by the Owner or Admin. Viewers do not see the AI Providers card because they lack `ai.use`.

The Nova status drawer was updated to state that no provider is connected and that Phase 3A configures credentials only.

## 6. Usage and cost architecture

`backend/app/models/models.py` adds:

- `AIUsageRecord` — workspace, user, provider, model, request source, input/output/cached/total tokens, estimated USD cost, status, provider request ID, sanitized usage metadata, timestamp.
- `AIUsagePolicy` — workspace monthly spending limit, fixed USD currency, reserved hard-limit flag (always false in 3A).

`backend/app/services/ai_provider_service.py` provides:

- `record_usage(...)` for future provider calls;
- `usage_summary(...)` for current-month totals and provider/model/user breakdowns;
- `update_usage_policy(...)` for storage of a spending cap.

The service is deliberately not called by any provider route in Phase 3A because no provider request exists. The summary API returns zeroed totals and an explicit `not_enforced` status. Full billing enforcement, pricing tables and usage analytics remain Phase 3F.

## 7. Schema and migration

Migration: `backend/alembic/versions/0008_ai_provider_architecture.py`.

Upgrade creates:

- `ai_provider_credentials` with workspace/provider uniqueness, encrypted secret, key version, enabled flag, allowed models JSON, attribution and timestamps.
- `ai_usage_records` with workspace/date, provider/date and user/date indexes.
- `ai_usage_policies` with one row per workspace.

No existing CRM table is rewritten. The migration does not read or modify the original database. Downgrade drops the new tables and indexes.

## 8. Tests and verification

Run from the project root:

```powershell
.\.venv\Scripts\python.exe -m compileall -q backend
.\.venv\Scripts\python.exe -m pytest -q
$env:BD_E2E_PYTHON=(Resolve-Path .\.venv\Scripts\python.exe).Path
& $node e2e\node_modules\playwright\cli.js test --config e2e\playwright.config.js
```

Observed results at implementation time:

- **Backend: 141 passed**, one known Starlette/httpx `TestClient` deprecation warning.
- **Phase 3A backend regressions: 10 passed** in `tests/test_phase_3a_ai.py`.
- **Migration tests: 5 passed**; Alembic head is `0008`.
- **Browser: 54 passed** across 13 specs, including one new Phase 3A provider-management workflow.
- Frontend JavaScript syntax checks passed.
- Original `bd_copilot.db` SHA-256 remains `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C` (unchanged).

Phase 3A tests cover:

- AES-GCM round-trip, wrong workspace/provider binding, tamper rejection and redaction.
- Credential replacement, ciphertext change and deletion.
- Cross-workspace credential isolation and decryption.
- Owner/Admin management, Member read-only access, Manager/Viewer denial.
- Missing encryption key: `503`, no credential row, no secret in response.
- Secret-format errors not echoing the submitted key.
- Audit events without secret or ciphertext exposure.
- Provider registry excluding LM Studio/Ollama and adapter no-call behavior.
- Manual selection, disabled/not-configured states and allowlist rejection.
- Usage attribution, summary aggregation, workspace isolation and non-enforced spending policy.
- Verification returning `501` without a provider call.

## 9. Limitations and follow-ups

- **No provider generation exists.** Gemini, OpenAI and Anthropic adapters intentionally raise not-implemented errors. Phase 3B implements Gemini first.
- **No connection is verified or marked connected.** Verification returns `501` until the corresponding adapter is implemented and tested.
- **No provider/model selection is wired into Nova draft chat yet.** The safe selection-validation API and allowlists are ready; Phase 3B must call them before any provider request.
- **No CRM context is sent anywhere.** Phase 3B must assemble the minimum authorized context, apply workspace/role checks and add a review step.
- **Key rotation requires operator action.** The key ring supports multiple versions, but there is no UI/job to re-encrypt all credentials under the active version.
- **No dedicated secret-manager integration.** The environment key ring is the Phase 3A boundary; production should inject it from a managed secret store.
- **Static catalog.** Model IDs, context limits and capabilities must be revalidated against provider documentation in Phase 3B.
- **No spending enforcement or pricing engine.** Limits are stored and displayed as not enforced.
- **No usage analytics page.** A compact usage panel exists in the provider drawer; Phase 3F owns full analytics and billing controls.
- **Credential-management rate limiting** is limited to existing authentication/CSRF protections; add operation-level rate limits in Phase 3F.
- **No subscription or billing functionality** was introduced.

## 10. Migration/environment steps

1. Back up the target database.
2. Install the new dependency: `pip install -r requirements.txt` (adds `cryptography`).
3. Generate a 32-byte key outside the repository:

   ```powershell
   python -c "import base64,secrets; print('1:' + base64.b64encode(secrets.token_bytes(32)).decode())"
   ```

4. Set `AI_CREDENTIAL_ENCRYPTION_KEYS` and `AI_CREDENTIAL_ENCRYPTION_ACTIVE_KEY_VERSION` in the runtime environment. Do not commit the key.
5. Run `alembic upgrade head` against the intended database.
6. Verify `alembic_version` is `0008`.
7. Restart the API process.
8. Do not run the development seeder against an existing user database.
9. The original `bd_copilot.db` was not migrated or modified during verification; the hash above proves it is unchanged.

If the key ring is missing, the application still serves Phase 3A status safely, but credential writes fail closed with `503` until the key is configured.
