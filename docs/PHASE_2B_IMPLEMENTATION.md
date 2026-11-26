# Phase 2B — Truthful CRM Data Foundation, Audit and Time Semantics

**Status:** implemented and verified (outside the final commit-hash line, which is recorded in the follow-up documentation commit).

**Implementation commit:** `PENDING_COMMIT`

**Scope:** Phase 2B only. Phase 2C lifecycle work, Phase 2D workflow work, Phase 2E calculated reporting and Phase 2F scale/audit UI were not started.

---

## 1. What changed

### Backend data contracts

- `backend/app/crm_constants.py` (new): shared vocabularies for lead stages, lead/company/opportunity/task priorities and statuses, opportunity stages, activity types/channels, task types, signal types and goal units/periods. CRM payloads now reject unsupported values with `422`.
- `backend/app/schemas/schemas.py`: removed fabricated CRM defaults; nullable unknown fields; added field validation for URLs, email addresses, dates, scores, ranges and vocabularies; added provenance fields to CRM response models; added source fields to report KPI responses.
- `backend/app/schemas/common.py` (new): shared Pydantic base that serializes datetimes as timezone-aware UTC strings ending in `Z`.
- `backend/app/auth/schemas.py`, `backend/app/schemas/team.py`: authentication and team response models now use the same UTC-aware serialization base.
- `backend/app/models/models.py`: removed fabricated model defaults; added the `DataProvenance` model; updated timestamp documentation. No existing column meanings changed.
- `backend/app/models/__init__.py`: exported `DataProvenance`.

### Truthful company assessment and intelligence

- `backend/app/services/company_assessment.py` (new): replaces the hardcoded fit matrix and top-opportunity claims with a rule-based assessment built only from configured services and recorded opportunities. With no matching CRM evidence it returns `assessment_status: "insufficient_data"`, an explanatory note and empty lists.
- `backend/app/routes/companies.py`: company detail now calls the evidence-based assessment; removed the hardcoded Demo Studio/Electric-style fit scores; returns signal provenance; audits create/update/delete and assignment changes.
- `backend/app/services/intelligence_engine.py`: removed hardcoded company-name search shortcuts and fabricated “General VFX”/score fallbacks. Radar scores are now nullable and only populated from stored score fields; services are nullable when no opportunity exists.
- `frontend/js/pages/accounts.js`: no hardcoded account-health value or fit stars. Null fields render as “Not recorded”/“Not assessed”; the fit panel renders recorded opportunity counts and rationale; “Top Recorded Opportunities” shows real values and statuses.
- `frontend/js/pages/intelligence.js`: nullable radar scores/dates and services render as `N/A`/`Not assessed` rather than zero.

### Nova template identity

- `backend/app/ai/nova_service.py`: removed hardcoded `Demo Owner`, `Demo Studio`, `Demo Studio`, fabricated fit percentages and unsupported battlecard claims. Drafts use the authenticated user’s name/designation/email and the active workspace name. Missing identity fields are omitted. Company intelligence now uses CRM facts or explicit “insufficient data” language.
- `backend/app/routes/ai.py`: passes the authenticated user and workspace into Nova.
- Nova responses now include `metadata.template_based: true` and `metadata.provider: "template"`. No external model provider was added.

### CRM audit logging and provenance

- `backend/app/services/audit_service.py`: recursive metadata redaction for secret-like keys, description/email/phone redaction, change snapshots and length limits. Audit events are written in the same transaction as the business action.
- `backend/app/services/provenance_service.py` (new): field-level provenance helpers with sources:
  - `user_entered`
  - `imported`
  - `externally_verified`
  - `system_calculated`
  - `legacy_unverified`
  - `demonstration`
- `backend/app/routes/companies.py`, `leads.py`, `opportunities.py`, `activities.py`, `tasks.py`, `goals.py`, `intelligence.py`, `settings.py`, `import_export.py`: create/update/delete/assignment/stage/outcome changes now write workspace-scoped audit events with safe metadata. A minimal signal create/update/delete API was added so signals can also be audited rather than remaining read-only seed data.
- Audit events cover:
  - company/lead/opportunity/task/activity/goal/signal create
  - update, delete, stage change, status/outcome change and reassignment where supported
  - settings changes and profile timezone changes
  - CSV imports (per-record and summary) and CSV exports
- Audit metadata never stores passwords, tokens, secrets, full descriptions or full records. Sensitive values are stored only as `{"changed": true}`.
- Existing workspace audit endpoint (`GET /api/workspaces/{id}/audit`) now includes these CRM events; no new audit UI was added in this phase.

### Time and date semantics

- `backend/app/time_utils.py` (new):
  - `ensure_utc`, `naive_utc`, `utc_iso`
  - `parse_iana_timezone`
  - `local_date_range_to_utc` / `local_date_range_to_naive_utc` with inclusive start and exclusive end
  - `normalize_datetime_fields` for accepting aware input while storing naive UTC
- All CRM datetime input is normalized to naive UTC before persistence. API output is serialized with UTC and a `Z` suffix. Historical naive timestamps are not shifted.
- Profile updates validate IANA timezone names and return `422` for unknown/invalid values.

### Frontend truthfulness

- `frontend/js/pages/accounts.js`, `relationships.js`, `intelligence.js`, `mission-control.js`, `reports.js`, `settings.js`:
  - removed hardcoded account health, priority, stage and fit values from create flows
  - added null-safe display
  - report KPI footers now name the source (“Stored goal progress (manual)”, “No … goal configured”, “Average of stored account health scores…”)
  - goals are labelled as stored/manual progress rather than live calculations
  - pipeline-stage drawer distinguishes saved configuration from the allowed system vocabulary
- `frontend/js/pages/settings.js` no longer implies integrations are connected when they are not.

### Seed and migration data

- `backend/app/services/seed_data.py`: every seeded record is marked `demonstration` in the provenance ledger; fake integration “connected/ready” statuses were replaced with `not_connected`/`not_implemented`.
- `backend/alembic/versions/0003_crm_provenance_foundation.py` (new): creates `data_provenance` and backfills record-level and important field-level provenance without changing CRM values. Demo workspaces are marked `demonstration`; non-demo legacy data is marked `legacy_unverified`. Known legacy defaults are marked as preserved-but-unverified in the source detail.
- Existing seeded records are not deleted or rewritten.

---

## 2. Fabricated defaults removed

| Area | Removed default / claim |
| --- | --- |
| Company | `United Kingdom`, `London`, `Advertising / Commercial Production`, `51 - 200`, `$10M - $50M`, `Private`, `Tier 1`, `High`, `Active`, health `85`, founded `2006`, `Project Based`, `Europe, North America, APAC` |
| Lead | `Production` department, `London, UK`, `In Conversation`, `High` priority, fabricated activity author |
| Opportunity | `0.0` value, `50` probability, `Qualification`, `Active`, `85` fit score, `High` confidence |
| Task | fabricated task type/priority when omitted |
| Signal | `1` opening, `90` relevance score |
| Activity | `LinkedIn` channel, `Demo Owner` author |
| Company intelligence | 95/88/84/72/55 fit scores, stars, Demo Studio service claims, guaranteed turnaround/ISO/TPN claims |
| Nova | `Demo Owner`, `Demo Studio`, personal email, hardcoded decision-maker/outreach claims |
| Search | `Electric`/`Demo Studio Charlie` company-name shortcuts and invented `General VFX` fallback |
| Settings | static target-market fallback; fake connected/ready integration states |
| Frontend | account health `85`, priority `High`, stage `Prospects` defaults in create forms |
| Reports | BD health `0` presented as if calculated; reply-rate footer claimed live calculation from activities |

Unknown values are returned as `null`, not a fabricated value.

---

## 3. Provenance model

`DataProvenance` stores one row per workspace, entity type, entity ID and field name.

- `field_name = ""` is the record-level provenance.
- `field_name = "company_size"` (for example) is field-level provenance.
- `source` is one of the six sources listed above.
- `source_detail` explains the source without storing full records or secrets.
- `verified_at`/`verified_by_user_id` are reserved for externally verified values.
- Rows are unique per `(workspace_id, entity_type, entity_id, field_name)`.
- Normal APIs cannot delete provenance rows; the ledger is append/update-only from the application.
- API responses expose `provenance` maps for companies, leads, opportunities, tasks, activities, goals and signals.

Backfill limitations:

- Historical provenance cannot be reconstructed. Legacy values are marked `legacy_unverified`; demo values are marked `demonstration`.
- Matching a known legacy default marks the source detail as a preserved historical default, but the value is not cleared.
- Polymorphic provenance has no per-entity foreign key. If a record is deleted, its provenance row may remain as audit-supporting metadata; the current API never returns it for a missing record.
- File-level provenance distinguishes `imported` but does not yet capture every import batch ID.

---

## 4. Audit coverage and safety

Audit table: `audit_events` (pre-existing), with workspace, actor, action, entity, safe metadata, IP/user agent and timestamp.

New actions include:

- `company.created`, `company.updated`, `company.reassigned`, `company.deleted`
- `lead.created`, `lead.updated`, `lead.stage_changed`, `lead.reassigned`, `lead.deleted`
- `opportunity.created`, `opportunity.updated`, `opportunity.stage_changed`, `opportunity.outcome_changed`, `opportunity.reassigned`, `opportunity.deleted`
- `task.created`, `task.updated`, `task.status_changed`, `task.reassigned`, `task.deleted`
- `activity.created`
- `goal.updated`
- `signal.created`, `signal.updated`, `signal.deleted`
- `setting.created`, `setting.updated`, `user.profile_updated`
- `company.imported`, `lead.imported`, `crm.import.completed`, `crm.export.completed`

Safety rules:

- No passwords, session tokens, CSRF tokens, API keys, credentials or authorization headers are written.
- Descriptions, notes, emails, phone numbers and AI summaries are redacted to a changed flag.
- Metadata is depth-limited and string values are truncated.
- Events are workspace-scoped and committed with the related business transaction.
- Normal CRM APIs do not expose update/delete operations for audit events.
- Tests assert that confidential values do not appear in audit metadata.

---

## 5. CRM metric semantics and date attribution

These are the authoritative Phase 2B definitions for later calculation work. Phase 2B does **not** yet replace the stored-goal KPI cards with calculated CRM totals; Phase 2E owns that change. The UI now labels stored goal progress and uncalculated health explicitly.

| Metric | Phase 2B definition | Attribution |
| --- | --- | --- |
| New lead | `Lead.created_at` inside the selected period | Lead creation timestamp (UTC) |
| Qualified lead | Lead has an opportunity at `Discovery`, `Qualification` or later | Opportunity creation/stage date; stage history arrives in Phase 2D |
| Contacted lead | Lead has a recorded outbound activity (`Connection Request`, `LinkedIn Message`, `Email Sent`) | First outbound `activity_date` |
| Reply | Activity type `LinkedIn Reply` or `Email Reply` | `activity_date` |
| Reply rate | Distinct leads with a reply / distinct leads with an outbound message in the same period | Activity dates; denominator excludes leads with no outbound record |
| Meeting | Activity type `Meeting` | `activity_date` |
| Proposal | Opportunity stage `Proposal Sent` | Stage-transition date in Phase 2D; until then use `updated_at` only with a visible caveat |
| Test project | Opportunity stage `Pilot/Test` | Stage-transition date in Phase 2D |
| Won | Opportunity status `Won` | Won timestamp in Phase 2D; until then `expected_close_date`, else `updated_at` |
| Lost | Opportunity status `Lost` | Lost timestamp in Phase 2D; until then `updated_at` |
| Pipeline | Sum of `estimated_value` for `status = Active`; null values excluded | Current snapshot, not a period metric |
| Weighted pipeline | Sum of `estimated_value × probability / 100` where both are present; null probability is **not** treated as zero/50% | Current snapshot |
| Closed revenue | Sum of `estimated_value` for `status = Won`; null values excluded and counted separately | Won period |
| Client | Company with at least one Won opportunity | First won date |
| New client | First Won opportunity for a company falls inside the period | First won date |
| Follow-up completion | Completed follow-up tasks / follow-up tasks due in the period | `completed_at` and `due_date` |
| Conversion rate | Numerator and denominator must use the same stage cohort and period; no cross-period mixing | Stage/outcome timestamps |

Timezone rules:

- Store naive UTC in SQLite for compatibility with historical values.
- Serialize every API datetime as UTC ISO 8601 with `Z`.
- Convert user-local inclusive date ranges to `[start_utc, end_utc)` exclusive end boundaries.
- Do not shift historical naive values when migrating.
- User IANA timezone is validated on profile update.

---

## 6. Migration and environment steps

### Migration

- Revision: `0003` (`0003_crm_provenance_foundation`), down_revision `0002`.
- Upgrade creates `data_provenance`, indexes and uniqueness constraint, then backfills provenance.
- Downgrade drops only `data_provenance`; CRM rows and existing columns are preserved.
- Fresh install, upgrade-from-legacy and downgrade were tested against temporary SQLite copies.
- The original developer database `bd_copilot.db` was not migrated or modified. Its SHA-256 remains `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`.

### Required steps for the owner

1. Back up the current database before upgrading a real environment.
2. Apply migrations to a copy first:
   ```bash
   alembic -c backend/alembic.ini upgrade head
   ```
3. Start the application against the migrated copy:
   ```bash
   .\.venv\Scripts\python.exe run.py
   ```
4. Do not run the development seed against production data. Demo provenance is marked `demonstration`.
5. No new environment variables or packages are required for Phase 2B.

---

## 7. Tests and verification

### Backend

```text
pytest -q
88 passed
```

This includes the 18 new Phase 2B scenarios in `tests/test_phase_2b_truthful_data.py`, the existing authentication/tenancy/CSV/migration suites and the updated migration assertions.

### Browser

```text
npm test (e2e)
39 passed
```

The browser suite runs against a disposable migrated SQLite database. The XSS test was updated to assert that `javascript:` URLs now return `422` while untrusted text is still escaped.

### Other checks

- Python `compileall`: passed.
- Frontend JavaScript syntax check: passed for every `frontend/js/**/*.js` file.
- `tests/test_migrations.py`: 5 passed, covering fresh install, legacy upgrade, workspace constraints, downgrade and the pre-0002 refusal path.
- Original database hash unchanged.

---

## 8. Known limitations and follow-ups

- **No full calculated reporting yet.** Report KPI cards still use stored goal `current_value`; they are now labelled as manual/stored. Phase 2E must calculate from CRM records and replace these values.
- **No stage/outcome history table.** Audits record changes, but proposal/test/won timestamps cannot be reconstructed exactly until Phase 2D adds stage history.
- **No duplicate/merge workflow.** Company and lead duplicate protection remains import-only name/code/URL checks; Phase 2C owns interactive duplicate review.
- **No company/lead assignment UI.** API assignment validation and audit exist, but the UI selector is Phase 2C.
- **No CRM audit UI specifically for CRM records.** Existing workspace audit view lists events; Phase 2F owns the dedicated history experience.
- **Signal provenance/audit is now possible through the new API**, but there is no signal data-entry UI or official signal ingestion in Phase 2B.
- **No external integrations.** LinkedIn, Google Sheets, SMTP/calendar and AI providers remain unconnected; no capability is labelled connected.
- **Nova remains deterministic templates.** `template_based: true` is returned deliberately; provider adapters are Phase 3.
- **Polymorphic provenance** relies on workspace/entity IDs rather than foreign keys; retention/cleanup rules should be revisited with soft deletes in a later phase.
- **Legacy timestamp timezone remains an assumption.** Existing naive values are documented as UTC; if a legacy deployment used local time, an explicit data audit is required before shifting anything.

---

## 9. Staged files

Only Phase 2B implementation, tests and this document are intended for staging. User-authored workspace documents (`AGENTS.md`, audits and roadmap files) and generated screenshots are not part of the Phase 2B commit.

If anything in this report conflicts with a later owner decision, the owner decision wins.
