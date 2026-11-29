# Phase 5E — Transactional Email, Email Verification & Team Onboarding

**Status:** implemented and verified locally against SQLite and PostgreSQL 16.2.

**Alembic head:** `0018` (`0018_transactional_email.py`).

**Scope:** provider-neutral SMTP delivery, durable encrypted outbox, worker,
invitation delivery, email verification, password recovery, verified email
changes and shared email-request cooldowns. Public registration, MFA/SSO,
transactional-email vendor provisioning and data-retention automation remain
deferred.

---

## 1. Email architecture

```
business transaction
  -> email-outbox row (encrypted payload)
  -> commit business record + outbox atomically
  -> CLI/SMTP worker claims row
  -> decrypt + validate current token/invitation state
  -> SMTP send
  -> mark sent/failure and clear encrypted payload on success
```

The initial transport is SMTP using Python's standard `smtplib`; no commercial
provider SDK or extra dependency is required.

### SMTP settings

| Variable | Purpose |
| --- | --- |
| `EMAIL_DELIVERY_ENABLED` | Enable real SMTP delivery |
| `SMTP_HOST` / `SMTP_PORT` | SMTP endpoint |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | Optional SMTP authentication |
| `SMTP_SECURITY` | `starttls`, `ssl` or `none` (`none` rejected in production) |
| `SMTP_TIMEOUT_SECONDS` | Connection/operation timeout |
| `EMAIL_FROM_ADDRESS` / `EMAIL_FROM_NAME` | Sender identity |
| `PUBLIC_APP_BASE_URL` | Canonical public URL used in every email link |
| `EMAIL_MAX_ATTEMPTS` | Bounded retry count |
| `EMAIL_RETRY_BASE_SECONDS` / `EMAIL_RETRY_MAX_SECONDS` | Exponential backoff bounds |
| `EMAIL_BATCH_SIZE` / `EMAIL_WORKER_POLL_SECONDS` | Worker cadence |
| `EMAIL_PROCESSING_TIMEOUT_SECONDS` | Reclaim stale worker claims |
| `EMAIL_REQUEST_COOLDOWN_SECONDS` | Shared DB-backed request cooldown |
| `EMAIL_VERIFICATION_TTL_MINUTES` | Verification link lifetime |
| `PASSWORD_RESET_TTL_MINUTES` | Recovery link lifetime |

TLS certificates are verified with `ssl.create_default_context()`. SMTP
credentials never appear in logs, responses or the outbox. Public links are
built from `PUBLIC_APP_BASE_URL`, never from an incoming Host header.

---

## 2. Durable outbox and encryption

`email_outbox` stores:

- recipient and template type;
- pending/processing/sent/retry_scheduled/failed/cancelled status;
- attempt count, max attempts and next attempt time;
- sanitized last-error category;
- optional invitation/user/workspace references;
- deduplication key;
- encrypted subject/text/html payload and encryption key version.

The payload includes the raw bearer token only inside AES-256-GCM ciphertext.
The associated data binds it to the outbox row, template type and key version.
The dedicated `EMAIL_ENCRYPTION_KEYS` key ring is separate from the AI provider
credential key ring and is required even when SMTP delivery is disabled. Generate
a key with:

```bash
python -c "import base64,secrets; print('1:'+base64.b64encode(secrets.token_bytes(32)).decode())"
```

Multiple key versions are supported so pending messages can
be decrypted during rotation; new messages use
`EMAIL_ENCRYPTION_ACTIVE_KEY_VERSION`.

On successful delivery the encrypted payload and key version are cleared. On
permanent failure the payload is also cleared. Invitation/token hashes remain in
their business tables; raw tokens are never persisted there.

### Worker

```bash
python -m backend.app.cli email-worker
python -m backend.app.cli email-worker --once --limit 20
```

The worker:

- claims rows with PostgreSQL `FOR UPDATE SKIP LOCKED` or SQLite
  `BEGIN IMMEDIATE`;
- marks them `processing` and increments attempts;
- performs SMTP delivery outside long database transactions;
- re-validates the invitation/token state immediately before sending;
- retries temporary transport failures with bounded exponential backoff;
- marks authentication/rejection failures permanent;
- reclaims stale `processing` claims;
- never prints message links, tokens or SMTP credentials.

`--once` is the deterministic batch mode for operations/CI.

---

## 3. Development and test behavior

When `EMAIL_DELIVERY_ENABLED=false` in development/local/test, no SMTP call is
made. Invitation links are written to `dev_outbox/invitations.jsonl`; verification,
email-change and password-reset links are written to `dev_outbox/emails.jsonl`.
These files are git-ignored and are only inspection aids. Automated tests use
fake transports or read the development outbox; no test sends a real email.

---

## 4. Workspace invitations

Invitation creation now:

1. validates permission and tenancy;
2. creates the invitation and hashed token;
3. creates the encrypted outbox message in the same transaction;
4. commits both atomically;
5. leaves delivery to the worker.

The development outbox is still written after commit for local inspection.
Invitation status is computed from the invitation record; email delivery status
is separate (`pending`, `sent`, `failed`, `cancelled`, `dev_outbox`). The Team
screen displays the delivery state and does not claim delivery merely because
the invitation exists.

Resend generates a new token in the same invitation record, cancels older queued
messages, and relies on worker context validation so a stale link cannot be sent
after supersession. Revocation cancels queued messages. Invitation acceptance
remains atomic and single-use; acceptance from the exact normalized address is
treated as email-control evidence and marks that account verified.

---

## 5. Email verification

Authenticated users can request verification from Settings. The workflow:

- refuses to issue a duplicate when an already-verified current email has no
  pending change;
- creates a high-entropy, purpose-bound, expiring `UserToken`;
- stores only its hash and normalized bound email;
- stores the raw token only inside the encrypted outbox payload;
- validates expiration, purpose, user, current/pending email binding and
  single use;
- sets `email_verified_at` only after successful confirmation;
- records a platform security event without tokens.

Bootstrap Owners are not automatically verified. They can sign in and request
verification like any other user. Previously existing unverified accounts remain
able to sign in; password recovery requires `email_verified_at`.

---

## 6. Password recovery

`POST /api/auth/password-reset/request` always returns equivalent neutral
semantics for unknown, inactive, unverified and eligible addresses. It applies
an in-process IP throttle plus a shared database cooldown keyed by a hash of the
email. Recovery email is issued only for an active account with a verified
email.

`POST /api/auth/password-reset/confirm`:

- validates purpose, expiry, single use and email binding;
- enforces the central password policy and immediate password reuse rejection;
- consumes the token atomically under a row lock;
- updates the Argon2id hash;
- revokes all sessions;
- records a redacted platform event.

The login screen has a neutral forgot-password request flow and a secure reset
link flow. Tokens are carried in the URL fragment and submitted in the request
body, not as API query strings.

---

## 7. Email address changes

Direct email edits through the profile endpoint are rejected. The new workflow:

1. requires the current password;
2. validates/normalizes the new address;
3. checks primary and pending-email conflicts;
4. stores `users.pending_email` while leaving the current verified email
   unchanged;
5. issues an email-change verification token to the pending address;
6. promotes the pending address only after the link is confirmed;
7. sets `email_verified_at`, clears pending state, revokes sessions and records
   a redacted event.

A partial unique index on `pending_email` and application checks prevent
concurrent pending-address reuse. Pending addresses cannot log in or receive
password recovery. A token for one pending address cannot verify another.

---

## 8. Rate limiting and abuse protection

- Existing login throttle remains for authentication.
- Forgot-password requests use IP throttling plus `email_request_cooldowns`.
- Verification requests, email changes and invitation creation/resend use
  shared DB-backed cooldowns.
- Verification/reset token submission uses the login throttle keyed by client
  IP.
- Cooldown records store hashed values for recovery-email keys where practical.
- Error messages for recovery requests do not reveal account existence,
  active state or verification state.

The in-process throttle remains best-effort across workers; the database
cooldown is the shared durable control.

---

## 9. Readiness and operations

`/ready` now reports a redacted `email` check:

- `disabled` when delivery is disabled in development/test;
- `configured` when SMTP, sender and email encryption configuration are valid;
- `configuration_invalid` or `encryption_unavailable` otherwise.

In production (or with `READINESS_REQUIRE_EMAIL=true`), a not-ready state is
returned when email is not fully configured. No SMTP connection or test email is
made by readiness. SMTP credentials are never included in readiness responses.

Production must run the email worker separately from the web process. Example
systemd/process-manager command:

```bash
python -m backend.app.cli email-worker
```

The worker uses the same `DATABASE_URL`, secret store and email key ring as the
web process.

---

## 10. Database migration

`0018_transactional_email.py`:

- adds `users.pending_email` and its partial unique index;
- adds `user_tokens.email_normalized`;
- creates `email_outbox` with status, retry, relationship and encryption fields;
- creates `email_request_cooldowns`.

Existing users, invitations and tokens are preserved. No historical migration
was rewritten. Upgrade/downgrade tests run on SQLite and PostgreSQL.

---

## 11. Security limitations

- SMTP deliverability, sender-domain reputation, SPF/DKIM/DMARC and bounce
  handling are deployment/provider responsibilities; this phase does not
  provision a provider or sender domain.
- The in-process IP throttle is not globally coordinated across workers; the
  DB cooldown covers email-request frequency but is not a general rate limiter.
- No password history beyond immediate reuse; no email-based password reset
  without a verified address.
- No public registration, MFA/SSO or global admin console.
- Email templates intentionally avoid tracking pixels and external images.
- Outbox payloads require the email key ring; losing the keys makes pending
  encrypted messages undeliverable. Key rotation must retain old versions until
  pending rows are drained.
- No live AI or LinkedIn calls were added. LinkedIn publishing flags remain
  disabled.

---

## 12. Fresh deployment sequence

1. Back up the database.
2. Configure SMTP, `PUBLIC_APP_BASE_URL`, `EMAIL_ENCRYPTION_KEYS`, sender identity
   and `EMAIL_DELIVERY_ENABLED=true`.
3. Run `alembic upgrade head`; confirm `0018`.
4. Run `python -m backend.app.cli email-worker` as a supervised service.
5. Run `/ready`; confirm `checks.email == "configured"` (when required) and the
   database/schema/encryption checks pass.
6. Bootstrap the first Owner if needed, then sign in and verify the Owner email.
7. Exercise a test invitation and a test recovery request in the deployment's
   approved non-production environment before relying on delivery.
