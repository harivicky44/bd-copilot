# Phase 3F Implementation Plan

**Status:** discovery complete; implementation follows this plan.

## Discovery findings

- `AIUsagePolicy` stores only `monthly_spending_limit_usd`; `hard_limit_enabled` is
  forced false and all usage responses report `not_enforced`.
- `AIUsageRecord` records provider-reported tokens and one estimated cost, but has
  no reservation link, measurement provenance, pricing-version fields, or
  reserved/uncertain distinction.
- Nova calls adapters directly in `nova_provider_service.py`; verification calls
  adapters directly in `ai_provider_service.py`. Neither checks a budget before an
  external request.
- The SQLite app has no row-lock reservation path. `BEGIN IMMEDIATE` is available
  for a serialized check-and-reserve transaction.
- Pricing catalogs are versioned and dated, but the usage UI does not expose the
  assumptions or distinguish estimated from reported costs.
- CRM context includes notes/descriptions by default; no email/phone redaction,
  free-text opt-in, redaction preview, or unredacted confirmation exists.
- Prompt-injection delimiters, scoped tools, tool budgets, one planning round and
  final-round tool rejection exist and must be retained.
- Credential AES-GCM includes key versions but there is no inventory or
  re-encryption workflow.
- There is no evaluation dataset, evaluation store, deterministic scoring,
  comparative report, or evaluation status UI.
- No live provider credentials are available in this environment, so provider
  live verification must remain explicitly unverified.

## Implementation stages

1. **Schema and models (Alembic 0013)**
   - Extend usage policy with hard limits, provider/user limits, request/token
     limits, per-request caps and warning thresholds.
   - Add atomic usage reservations, usage alerts, and evaluation runs/results.
   - Add usage measurement, reservation and pricing-provenance fields.
2. **Atomic budget service**
   - Estimate conservative input/output exposure from the provider-neutral request.
   - Serialize reservation checks with `BEGIN IMMEDIATE` on SQLite (workspace row
     lock on other databases).
   - Reserve, reject, settle, release or mark uncertain exactly once.
   - Apply monthly/daily/provider/user/request/token limits and output caps.
   - Integrate reservations and reconciliation into Nova planning/final calls,
     streaming and provider verification.
3. **Cost accounting and UI**
   - Preserve historical pricing metadata; expose estimated vs reported usage,
     reserved/uncertain/pending, request sources, verification calls, alerts,
     remaining budget and pricing assumptions.
   - Add policy controls for Owner/Admin and read-only status for other roles.
4. **Sensitive-data controls**
   - Default-exclude notes/descriptions/history free text.
   - Add per-request free-text inclusion and deterministic email/phone/profile-URL
     redaction.
   - Show redaction counts and fields before send; require explicit confirmation
     before unredacted detections can be sent.
   - Redact before context serialization reaches any adapter.
5. **Prompt-injection/tool verification**
   - Add adversarial synthetic tests for every suggested attack class.
   - Confirm backend authorization does not depend on model behavior.
6. **Evaluation framework**
   - Version a synthetic dataset covering CRM understanding, grounding, tools,
     safety, output and operational metrics.
   - Run comparable scenarios per provider/model with deterministic assertions.
   - Persist runs/results, export human-review samples and produce a comparative
     report without automatic provider selection.
7. **Credential rotation**
   - Add key-version inventory, re-encryption of workspace credentials to the active
     key, audit records, and fail-closed behavior for missing keys.
8. **Tests and documentation**
   - Add Phase 3F backend tests for budget concurrency, settlement, ambiguity,
     privacy, injection, evaluation, rotation and regressions.
   - Add Playwright coverage for budgets, redaction, evaluation status and key
     rotation.
   - Run full backend/browser suites, preserve `bd_copilot.db`, write
     `docs/PHASE_3F_AI_USAGE_SECURITY_EVALUATION.md`, commit only Phase 3F, and
     produce the Phase 3 acceptance matrix.

## Boundaries

No LinkedIn, email, calendar, Sheets, autonomous CRM mutation, automatic provider
fallback, local models, live-provider claims without credentials, or changes to
the accepted CRM-context policy. No master keys in the database.
