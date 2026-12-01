# Phase 5F — Backup, Restore & Disaster Recovery Foundation

**Status:** implemented and verified locally against SQLite and a disposable
PostgreSQL 16.2 database. Remote GitHub Actions has not yet run this commit.

**Alembic head:** `0018` (Phase 5F adds no schema migration).

**Scope:** provider-neutral backup creation, encryption, storage, verification,
restore, restore drills and retention-safe pruning. This phase does not provision
hosting, object storage, managed PostgreSQL, off-site credentials, legal holds,
business-record deletion, workspace export or point-in-time recovery.

---

## 1. Architecture

```
configured database
  -> consistent snapshot (SQLite backup API or pg_dump custom format)
  -> temporary plaintext file with owner-only permissions
  -> streaming chunked AES-256-GCM artifact
  -> encrypted authenticated manifest sidecar
  -> configured storage adapter
  -> download/checksum/decrypt verification at the destination
  -> completed manifest visible to `backup list`
```

The encrypted artifact is uploaded first. The encrypted manifest is uploaded only
after the artifact is verified at the configured destination. A missing or
corrupt manifest means a backup is not listed as complete.

Local filesystem storage is a development and isolated-test facility. It is not
independent off-host disaster recovery and is labelled as such by the CLI and
manifest listing output.

---

## 2. Storage adapters

### Filesystem

`BACKUP_STORAGE_BACKEND=filesystem` writes to `BACKUP_LOCAL_PATH`. Paths are
validated against traversal, files are created exclusively with owner-only
permissions, and writes are fsynced. This protects against accidental
overwrites, not against loss of the host or volume.

### S3-compatible object storage

`BACKUP_STORAGE_BACKEND=s3` uses a path-style S3-compatible endpoint with
SigV4. It requires:

- `BACKUP_S3_ENDPOINT_URL`
- `BACKUP_S3_BUCKET`
- `BACKUP_S3_ACCESS_KEY_ID`
- `BACKUP_S3_SECRET_ACCESS_KEY`
- optional `BACKUP_S3_REGION`, `BACKUP_S3_PREFIX`, `BACKUP_S3_SESSION_TOKEN`

The adapter uses only the Python standard library and does not require an AWS,
Azure or Google SDK. It does not create a bucket, account, lifecycle policy or
provider-side retention rule. Off-host availability must be verified against the
actual configured endpoint; CI uses a local fake endpoint and no cloud
credentials.

---

## 3. PostgreSQL backups

PostgreSQL uses `pg_dump --format=custom --no-owner --no-privileges`, which
creates a transactionally consistent logical snapshot without stopping the
application. Custom format preserves schema, data, constraints, indexes,
sequences and identity state. `pg_restore --list` validates the archive before
encryption.

The manifest records:

- server version and `pg_dump` client version;
- the Alembic revision;
- application version and available Git commit;
- plaintext and encrypted sizes;
- SHA-256 checksums;
- format/cipher/key-version metadata.

The supported compatibility policy is conservative and major-version based:

- Backup creation requires the `pg_dump` major version to match the source
  PostgreSQL server major version. A newer or older client is rejected before
  archive generation.
- Restore requires the archive dump-tool major version recorded in the manifest
  to be no newer than the target server major version.
- Restore also requires the `pg_restore` major version to match the target
  server major version. This prevents a newer client from writing settings that
  an older server cannot understand.
- A version-16 archive may be restored into a version-17 server only when the
  target is version 17 and `pg_restore` is also version 17.
- Missing or invalid tool/server version output fails clearly rather than being
  treated as compatible.

The code checks these versions before `pg_restore` executes. PostgreSQL client
utilities are deployment dependencies; install the major version that matches
the target server. Set `BACKUP_PG_DUMP_PATH` and `BACKUP_PG_RESTORE_PATH` when
the tools are not on `PATH`.

Credentials are supplied to `pg_dump`/`pg_restore` through `PGPASSWORD` in the
subprocess environment, never through process arguments. `shell=True` is never
used. SSL mode and root certificate URL query parameters are forwarded through
`PGSSLMODE` and `PGSSLROOTCERT`.

---

## 4. SQLite backups

SQLite uses the built-in backup API, not a file copy. The source is opened
read-only with `mode=ro`; the backup API produces a consistent destination even
when WAL mode is active. The snapshot is then checked with:

- `PRAGMA integrity_check` must return `ok`;
- `PRAGMA foreign_key_check` must return no rows;
- `alembic_version` must be present;
- essential application tables must exist.

The source main database and WAL are not modified. The original
`bd_copilot.db` is explicitly rejected as a backup source or restore target.

---

## 5. Backup artifact encryption

`BACKUP_ENCRYPTION_KEYS` is a dedicated key ring using the same
`version:base64-32-byte-key` shape as the email/AI rings. It must not reuse
those keys.

Artifact format:

```
BDCBACK1 | 4-byte header length | canonical JSON header | chunk records
```

Each chunk is a length-prefixed AES-256-GCM ciphertext. The final chunk is
marked as final and may contain a short final plaintext or be empty. Each chunk
uses:

- a per-backup 8-byte random nonce prefix, plus a 32-bit chunk counter;
- authenticated data containing the artifact-header hash, chunk index and
  final/data flag.

Changing the header, reordering chunks, truncating after a non-final chunk or
appending trailing data fails authentication. No plaintext backup is written to
the final storage destination. Plaintext temporary files are created in a
`0700` temporary directory with `0600` file mode and are removed on success or
failure.

The encrypted manifest sidecar uses AES-256-GCM with a fresh nonce and binds the
manifest to the artifact SHA-256 and key version. The manifest does not contain
CRM content, emails, tokens, credentials or key material.

### Key rotation

1. Add a new version to `BACKUP_ENCRYPTION_KEYS`.
2. Set `BACKUP_ENCRYPTION_ACTIVE_KEY_VERSION` to the new version.
3. Keep all old versions until every stored backup encrypted with them has been
   retired.
4. Verify a sample old backup with `backup verify`; a missing key fails closed.

There is no silent replacement or auto-generated fallback key. Backups store the
key version, not the key. Escrow/recovery of the key ring is a deployment
secret-management responsibility.

---

## 6. Manifest fields

The authenticated manifest records:

- backup ID, creation timestamp and completion status;
- database dialect and version;
- application version/commit;
- Alembic revision;
- format version, cipher and encryption key version;
- chunk size/count, plaintext size and encrypted artifact size;
- plaintext and artifact SHA-256 checksums;
- storage backend/key;
- backup type (`manual`, `scheduled`, `incident`) and preserved flag;
- optional non-sensitive label and PostgreSQL tool version.

It deliberately excludes credentials, tokens, email addresses, CRM content and
encryption keys.

---

## 7. CLI

All commands use the existing `python -m backend.app.cli` entry point and the
configured `DATABASE_URL`. For local development, point `DATABASE_URL` at the
migrated `bd_copilot.dev.db` copy; the original `bd_copilot.db` is rejected as a
backup source or restore target.

```bash
# Create and verify an encrypted backup
python -m backend.app.cli backup create --label "pre-deploy"

# Create an incident backup that pruning will not remove
python -m backend.app.cli backup create --type incident --preserve

# Show completed, non-sensitive metadata
python -m backend.app.cli backup list
python -m backend.app.cli backup list --json

# Integrity/decryption/structure verification
python -m backend.app.cli backup verify --backup-id <id>

# Restore into a new SQLite file or new PostgreSQL database
python -m backend.app.cli backup restore \
  --backup-id <id> \
  --target "C:\restore\bd_copilot_restored.db" \
  --confirm-target "bd_copilot_restored.db"

# Restore drill into a disposable PostgreSQL database
python -m backend.app.cli backup restore-verify \
  --backup-id <id> \
  --verification-database-url "postgresql+psycopg://user@host/bd_copilot_restore_test"

# Pruning preview; add --execute only after policy approval
python -m backend.app.cli backup prune
python -m backend.app.cli backup prune --execute

# Non-sensitive capability/configuration report
python -m backend.app.cli backup status
```

Exit codes:

| Code | Meaning |
| --- | --- |
| `0` | Success |
| `1` | Unexpected backup failure |
| `2` | Configuration, validation, confirmation or safeguard failure |
| `3` | Backup verification, restore or integrity failure |
| `4` | Storage/not-found failure |
| `5` | Another backup job holds the lock |

Do not put a database password in a command-line restore target URL. The CLI
rejects it; use `PGPASSWORD`, `.pgpass` or the deployment secret store.

---

## 8. Restoration safeguards

A restore never overwrites the configured database or the original
`bd_copilot.db`.

- SQLite requires a non-existent target path and the exact target file name in
  `--confirm-target`.
- PostgreSQL requires a new/empty database, a PostgreSQL URL without a password,
  and the exact database name in `--confirm-target`.
- A target containing application tables is refused; restore into a new database
  and perform a controlled cutover.
- `--single-transaction` and `--exit-on-error` make PostgreSQL restore
  all-or-nothing.
- After restore, the workflow verifies the Alembic revision, essential tables,
  foreign-key constraints, foreign-key orphans and server version.
- Restore refuses a backup whose Alembic head differs from the running
  application's head; restore it with the matching application version and a
  controlled migration instead.
- For restore drills, the PostgreSQL verification database name must contain an
  approved disposable token (`test`, `verify`, `restore`, `scratch`, `drill`)
  and is dropped after successful verification unless `--keep-target` is used.
- SQLite restore drills decrypt into a disposable temporary file and remove it
  afterward.

Restoring a backup does not restore external secrets. The application is not
fully recovered until the dependency checklist below is satisfied.

---

## 9. Scheduling and overlap protection

Use an external scheduler; the application does not run an internal scheduler.

Linux cron example:

```cron
15 2 * * * cd /srv/bd_copilot && /srv/bd_copilot/.venv/bin/python -m backend.app.cli backup create --type scheduled >> /var/log/bd_copilot-backup.log 2>&1
```

systemd timer or a hosting-platform scheduled task are equivalent. The command
returns success only after the artifact is written and verified at its configured
destination and the manifest is readable.

Overlap protection:

- PostgreSQL: session-level `pg_try_advisory_lock(hashtext('bd_copilot_backup'))`.
  The lock releases automatically when the process exits.
- SQLite: exclusive lock file in `BACKUP_WORK_DIR` with PID/host/timestamp and
  stale-lock recovery.

A crashed PostgreSQL worker releases its advisory lock. A crashed SQLite worker
leaves a lock file that is removed after `BACKUP_LOCK_STALE_SECONDS` or when the
same-host PID is gone. Temporary `bdcb-*` files older than the cleanup window are
removed by the next lock holder.

---

## 10. Verification and disaster-recovery distinctions

- **Logical backup:** this repository's encrypted `pg_dump`/SQLite snapshot.
  Restorable into a new database and verified by a restore drill.
- **Managed PostgreSQL point-in-time recovery:** provider/database feature using
  WAL archiving or managed snapshots. It is **not** implemented or claimed by
  this repository.
- **Full disaster recovery:** database artifact + off-host storage + independent
  secret recovery + infrastructure/configuration recreation + tested cutover.
- **Application-level restore verification:** this phase's `restore-verify`
  command, which restores into a disposable target and checks schema/data
  structure without touching production.

A backup that has never been restored is not a verified recovery mechanism. Run
`restore-verify` on a schedule and record the result. Local verification does not
prove that an off-host copy exists.

### Recovery dependency checklist

Restore these independently before users resume work:

- [ ] `BACKUP_ENCRYPTION_KEYS` (current and all old versions needed by retained
      backups)
- [ ] `SECRET_KEY` / session signing secrets
- [ ] `AI_CREDENTIAL_ENCRYPTION_KEYS` and active version
- [ ] `EMAIL_ENCRYPTION_KEYS` and active version
- [ ] LinkedIn OAuth client ID/secret/redirect URI
- [ ] SMTP host/credentials/sender/public application URL
- [ ] Database credentials and TLS/CA configuration
- [ ] `PUBLIC_APP_BASE_URL`, trusted hosts/proxy settings and CORS origins
- [ ] Email worker and any application worker process configuration
- [ ] Off-host backup storage credentials
- [ ] Any external provider accounts, approvals and domain/DNS configuration

Live secrets must be stored in a secret manager and backed up separately. They
are never placed inside the database backup.

### Restore runbook

1. Declare an incident and stop writes/traffic or isolate the application.
2. Select a completed backup and run `backup verify`.
3. Recover the external secret/key rings listed above.
4. Restore into a new database/file on an isolated target.
5. Run `backup restore-verify` or verify the restored target directly.
6. Confirm Alembic `0018`, essential tables, foreign keys and application login.
7. Start the application against the restored database with readiness checks.
8. Restart the email worker; review queued email and session/token state.
9. Run `/health` and `/ready`; perform a controlled cutover/DNS change.
10. Record the incident, backup ID, restore target, verification result, operator,
    timestamps and any data-loss window. Do not claim an RPO/RTO that was not
    approved.

---

## 11. Retention and pruning

Pruning is disabled by default (`BACKUP_RETENTION_DAYS=0`). No guessed policy is
applied. To enable it, the owner must approve a retention period and set it
explicitly.

Safeguards:

- dry run is the default; `--execute` is required;
- incomplete/unreadable backups are never treated as completed and are not
  deleted by the normal prune path;
- the newest `BACKUP_RETENTION_MIN_COUNT` completed backups are protected;
- `--preserve` backups are skipped;
- the manifest completion marker is deleted before the artifact, so an
  interrupted prune cannot leave a manifest claiming a deleted backup is
  complete;
- failures are reported with a non-zero exit code.

Daily/weekly/monthly/manual/incident classes are represented by the `--type` and
`--preserve` fields. Automated class-specific retention, legal holds and
business-record deletion are deferred to Phase 5G.

---

## 12. Managed PostgreSQL PITR requirements

If the deployment chooses managed PostgreSQL PITR, the provider must actually
provide:

- continuous WAL archiving or equivalent;
- an approved retention window and restore-point selection;
- encryption and access control for provider backups;
- independent key/credential recovery;
- a tested restore into a separate instance;
- documentation of the provider's RPO/RTO and data-loss boundary.

This repository does not claim PITR, continuous archiving or provider-managed
backups. Its logical backups are complementary and can be used for migration,
export, independent retention and restore drills.

---

## 13. Known limitations

- No cloud provider or object store was provisioned. The S3-compatible adapter
  is exercised only against a local fake endpoint by the automated test suite.
- No live off-host destination was exercised in this phase; do not claim
  independent off-host backups until an operator configures and verifies one.
- No automatic scheduling is built in.
- No ownership-approved RPO/RTO, retention period or legal-hold policy exists.
- No PITR, WAL archiving or provider-native snapshot automation.
- Logical backups capture a point-in-time snapshot; changes after the snapshot
  are not included.
- SMTP, AI and LinkedIn credentials are external recovery dependencies.
- Backup verification checks schema and foreign-key integrity, not every
  application-level business invariant.
- Restore drills require PostgreSQL client tools and a disposable database.
- SQLite remains a single-server option; file-level/local backups are not
  multi-host disaster recovery.
- Remote GitHub Actions status is pending until the workflow actually runs.

---

## 14. Unresolved owner decisions

These require explicit approval and are intentionally not invented:

- RPO (maximum acceptable data loss).
- RTO (maximum acceptable recovery time).
- Backup frequency and daily/weekly/monthly retention periods.
- Whether managed PostgreSQL PITR is required in addition to logical backups.
- Approved off-host storage provider, region, encryption/access policy and
  cross-region requirement.
- Key-ring escrow, rotation cadence and break-glass access.
- Restore-drill frequency and evidence retention.
- Legal/administrative preservation rules.
