# Phase 5G — Data Retention, Deletion & Complete Exports

**Status:** implemented and verified locally against SQLite and PostgreSQL 16.2.
Remote GitHub Actions has not yet run this commit.

**Alembic head:** `0019` (`0019_data_lifecycle.py`).

**Scope:** complete workspace exports, self-service account exports, staged
workspace/account deletion, shared-record preservation, preservation holds,
default-disabled retention cleanup and audit-aware CLI operations. This phase
does not provide legal certification, invent business retention periods,
implement public registration, provide a global Super Admin console, or change
the backup architecture.

---

## 1. Data inventory and ownership

### Account-owned data

| Data | Owner | Export | Deletion behaviour |
|---|---|---|---|
| Name, email, designation, timezone, avatar | Account | Account + workspace membership export | Anonymized on final erasure |
| Password hash | Account | Never | Cleared on erasure |
| Email verification/pending email | Account | Account export status only | Cleared on erasure |
| Sessions and CSRF/token hashes | Account | Safe session metadata only | Deleted on erasure |
| One-time verification/reset token hashes | Account | Never | Deleted on erasure |
| User-attributed security events | Account/platform | User actor events only, no operator data | Retained with pseudonymous user ID |
| LinkedIn connection metadata and tokens | User/workspace | Safe metadata; tokens never exported | Tokens/connections deleted on request/erasure |
| Personal integration consent metadata | User/workspace | Safe metadata | Retained as historical metadata unless erased |
| AI usage/reservation rows | Workspace financial history | Workspace export only | User linkage nulled on erasure; usage preserved |
| Workspace memberships | Shared workspace | Account safe references and workspace export | Retained as pseudonymous membership history |

### Workspace-owned data

| Data | Export | Workspace final deletion |
|---|---|---|
| Companies, leads, opportunities, opportunity history | JSON + CSV / JSON | Deleted |
| Tasks, activities, signals, goals | JSON + CSV / JSON | Deleted |
| Settings (safe, secret-like keys removed) | JSON | Deleted |
| Data provenance | JSON | Deleted |
| Workspace audit events | JSON with safe metadata | Retained; workspace FK becomes NULL |
| Workspace memberships and invitations | JSON (+ CSV) | Deleted |
| AI provider configuration metadata | JSON without credentials | Deleted |
| AI usage, policies, context policies, reservations, alerts, evaluations | JSON | Deleted |
| LinkedIn connection/publication metadata | JSON without tokens | Deleted |
| Data export job metadata | JSON without artifact path | Deleted/cascade |
| Active preservation holds | Not exported (operator-level metadata) | Retained; workspace FK becomes NULL |
| Platform security events | Not exported to workspace | Retained; workspace FK becomes NULL |

Shared CRM records remain workspace data regardless of which individual created
or modified them. Account erasure never deletes companies, leads, opportunities,
tasks, activities, notes, signals or goals.

---

## 2. Workspace export

**Permission:** Owner only (`workspace.export`). Admin, Manager, Member and
Viewer cannot request a complete workspace export. The existing narrow CSV
exports remain governed by `crm.export`.

The export is a ZIP containing:

- `manifest.json` — format version, export/workspace identity, timestamp,
  application version, Alembic head, counts, per-entry SHA-256 checksums and a
  content checksum;
- `json/workspace.json`;
- `json/companies.json`, `leads.json`, `activities.json`,
  `opportunities.json`, `opportunity_history.json`, `tasks.json`, `goals.json`,
  `signals.json`, `settings.json`, `data_provenance.json`, `audit_events.json`,
  memberships, invitations, safe email-outbox metadata, AI metadata, LinkedIn
  safe metadata, export jobs and deletion requests;
- `json/ai_evaluation_results.json`;
- CSV convenience files for companies, leads, opportunities, tasks, activities,
  signals, goals, memberships and invitations;
- `README.txt`.

CSV cells are protected against formula injection. JSON is authoritative and
preserves primary IDs, relationships, timestamps, status, currency, versions,
provenance and source metadata. Archived/soft-deleted business records remain
present with `deleted_at` set.

Never exported: password hashes, session tokens/CSRF hashes, reset or
verification bearer tokens, AI provider secrets, LinkedIn OAuth tokens, SMTP
credentials, backup/export encryption keys, encrypted email payloads, or
platform operator metadata. LinkedIn OAuth transactions and email cooldowns are
treated as transient and omitted.

The export reads from a repeatable-read/read-only database transaction and
streams records in bounded batches. It never loads the complete workspace into
application memory.

---

## 3. Account export

Any authenticated active user can request their own account export. It includes:

- profile and email-verification/pending-email status;
- memberships and safe workspace references;
- account security events where the user was the actor (operator-only events
  and metadata are excluded);
- safe audit **action references** for shared records created/modified by the
  user, without CRM content or metadata payloads;
- non-sensitive session metadata (no tokens, IP addresses or user agents);
- safe LinkedIn connection metadata (no tokens);
- the user's own export/deletion request metadata.

It does not include full workspace CRM records, other users' data, credentials,
tokens, password hashes or platform operator records.

---

## 4. Export lifecycle and security

`data_exports` is a durable job record with scope, requester, workspace/account
binding, status, creation/completion/expiry timestamps, counts, encrypted
artifact size/checksum/key version and a sanitized failure reason.

- Exports are encrypted with the dedicated `EXPORT_ENCRYPTION_KEYS` ring using
  chunked AES-256-GCM and export/scope/subject-bound associated data.
- Plaintext ZIPs exist only in a protected `0700` temporary directory with
  `0600` files and are removed after completion/failure.
- Only the original requester can download. Workspace downloads recheck the
  active workspace, active Owner membership and requester identity.
- Membership suspension/removal, workspace switching, revoked sessions and
  expired artifacts cannot be used to obtain another workspace's export.
- Downloads use `Cache-Control: no-store, private`, sanitized filenames and no
  bearer links in email or logs.
- Request, completion, download and cancellation produce workspace audit or
  platform account events.
- Expiry is enforced at download and by `exports cleanup`. The default
  `EXPORT_ARTIFACT_TTL_HOURS=24` is a temporary-artifact safety default, not a
  business retention policy; the Owner must approve the final value.

Format version is `1.0`.

---

## 5. Workspace deletion lifecycle

1. Owner opens the impact preview.
2. Owner supplies current password, exact workspace name and optional reason.
3. A pending deletion request is recorded; the workspace is immediately
   restricted (inactive; normal routes return not found/forbidden).
4. Pending invitations are revoked, pending invitation email is cancelled,
   workspace LinkedIn tokens/pending OAuth transactions are deleted and session
   workspace selections are cleared.
5. `deletion_scheduled_for` is set only when deletion is enabled and a non-zero
   grace period is configured.
6. Permanent execution is an operator CLI workflow requiring a second exact name
   confirmation, operator attribution, reason, elapsed grace period, no active
   hold and no processing export.
7. Final deletion removes workspace business/external-integration data in
   dependency-safe order. Audit and platform security history are retained with
   `workspace_id = NULL`.
8. Attempting deletion while the policy is disabled, the grace period has not
   elapsed, a hold is active or an export is processing is refused.

The Owner may cancel a pending request before execution. Independent backups are
never deleted by workspace deletion. A restored backup can contain data that was
deleted after that backup was created; post-restore reconciliation must be
performed operationally using the current deletion requests and audit history,
not by modifying backup artifacts.

---

## 6. Account deletion lifecycle

1. User requests deletion with current password, exact email and reason.
2. Ownership of every workspace must be transferred first.
3. An active account hold, processing account export or existing pending request
   blocks the request.
4. Sessions are revoked, account tokens invalidated, pending messages cancelled,
   pending invitations revoked and personal LinkedIn tokens removed.
5. The account becomes inactive immediately, preventing further authentication.
6. Final erasure requires an operator CLI command with explicit email
   confirmation, a configured non-zero grace period and no active hold.
7. Final erasure anonymizes the user identity (`Deleted account <id>`,
   `deleted-user-<id>@invalid.local`), clears password/email/pending/avatar
   profile fields, deletes sessions/tokens/connections and expires export access.
8. Shared CRM records, workspace memberships, audit rows and AI usage/billing
   history remain with pseudonymous attribution. Foreign keys are not bypassed.

This is application-level pseudonymization/erasure, not a claim of legal
compliance or complete deletion from independent backups.

---

## 7. Retention framework

`retention_policies` stores one row per category. **No row means disabled.**
No CRM business record, workspace audit event, platform security event, AI
usage/billing record, or LinkedIn publication metadata is in an automatic
retention category.

Available transient categories:

- expired/revoked sessions;
- used or expired one-time account tokens;
- expired/revoked unaccepted invitations;
- cancelled/failed email outbox messages;
- expired email request cooldowns;
- expired export jobs/artifacts;
- stale export processing jobs.

Operators set a positive `retention_days` explicitly. Dry run is the default.
Execution requires `--execute` and an operator label. Batches are bounded and
resumable (`RETENTION_BATCH_SIZE`, `RETENTION_MAX_BATCHES`). `minimum_retained`
protects the newest N rows. Active account/workspace holds exclude affected
rows. Each execution writes a platform audit event with counts only.

There is no internal scheduler. Use cron/systemd/platform orchestration after an
owner-approved policy is configured.

---

## 8. Preservation holds

`data_holds` records an application-level hold with ID, scope
(`workspace`/`account`), subject, reason, operator attribution, status and
release metadata. Holds:

- block workspace/account deletion requests and final execution;
- exclude affected rows from applicable retention categories;
- are created/released only by operator CLI workflows;
- produce platform audit events.

This is not a legal-hold compliance product. Legal/regulatory interpretation,
release authority and preservation scope remain owner/legal decisions.

---

## 9. CLI

```bash
# Exports
python -m backend.app.cli exports status
python -m backend.app.cli exports cleanup
python -m backend.app.cli exports cleanup --execute --operator "ops"

# Retention
python -m backend.app.cli retention status
python -m backend.app.cli retention policy --category expired_sessions --enable --days 30 --minimum-retained 5
python -m backend.app.cli retention cleanup --category expired_sessions
python -m backend.app.cli retention cleanup --category expired_sessions --execute --operator "ops" --reason "approved cleanup"

# Holds
python -m backend.app.cli hold create --scope workspace --workspace-id 4 --reason "investigation" --operator "ops"
python -m backend.app.cli hold list --scope workspace
python -m backend.app.cli hold release --hold-id hold_... --operator "ops" --reason "released"

# Deletion
python -m backend.app.cli deletion preview --scope workspace --workspace-id 4
python -m backend.app.cli deletion preview --scope account --email user@example.test
python -m backend.app.cli deletion status --scope workspace --workspace-id 4
python -m backend.app.cli deletion execute-workspace --workspace-id 4 --confirm-name "Studio Name" --operator "ops" --reason "approved"
python -m backend.app.cli deletion execute-account --email user@example.test --confirm-email user@example.test --operator "ops" --reason "approved"
python -m backend.app.cli deletion cancel-account --email user@example.test --operator "ops" --reason "request withdrawn"
```

Deletion execution is refused unless the corresponding `*_DELETION_ENABLED` is
true, a non-zero grace period is configured and elapsed, and no hold/export/
ownership blocker exists.

---

## 10. Backup interaction

Backups remain a separate responsibility. Workspace deletion does **not** delete
independent backup artifacts or change backup retention. A restored backup may
contain records deleted after the backup was taken. Documented post-restore
reconciliation:

1. restore into an isolated target;
2. compare current deletion requests, holds and audit history with the backup;
3. re-apply authorized deletions through the lifecycle tools or a reviewed
   operational procedure;
4. verify `/ready`, workspace access and audit integrity before cutover.

Do not modify backup artifacts in place or assume a backup reflects current
deletion state.

---

## 11. Migration and operational notes

Migration `0019` adds:

- `data_exports`;
- `deletion_requests`;
- `data_holds`;
- `retention_policies`;
- workspace deletion lifecycle columns;
- user deletion/anonymization timestamps.

Upgrade/downgrade is tested on SQLite and PostgreSQL. Apply with:

```bash
alembic -c backend/alembic.ini upgrade head
```

Required configuration:

- `EXPORT_ENCRYPTION_KEYS` and active version;
- `EXPORT_STORAGE_PATH` and protected work directory;
- optional `EXPORT_ARTIFACT_TTL_HOURS`;
- deletion enable/grace values if permanent execution is intended.

`EXPORT_ENCRYPTION_KEYS` must be separate from backup/email/AI/session keys.

---

## 12. Owner decisions still required

- Business-record retention periods.
- Workspace audit-history retention.
- Platform security-event retention.
- AI usage/billing retention.
- Workspace deletion grace period.
- Account deletion grace period.
- Export artifact expiration.
- Legal-hold release authority and preservation scope.
- Whether workspace exports are downloadable by Admins as well as Owners.
- Whether offboarding requires an export before deletion.
- Whether additional transient categories are in scope.

No inferred 30/90/365-day business retention policy is hardcoded.

---

## 13. Known limitations

- Exports are synchronous backgroundless requests in this phase; bounded
  streaming avoids unbounded memory, but very large workspaces should use an
  operational HTTP timeout/worker orchestration review. Durable job rows and
  stale-processing cleanup exist.
- No legal/regulatory certification or advice.
- No PITR or backup deletion is added or changed.
- No public registration, global Super Admin console or new providers.
- Account erasure is anonymization because the existing foreign-key model
  preserves shared workspace history; it is not unconditional row deletion.
- Holds and deletion authority are application-level controls, not a substitute
  for legal process.
- Remote CI status remains pending until GitHub Actions actually runs.

---

## 14. Verification

Local verification is reported in the completion response. The original
`bd_copilot.db` remains untouched with SHA-256
`C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`.
