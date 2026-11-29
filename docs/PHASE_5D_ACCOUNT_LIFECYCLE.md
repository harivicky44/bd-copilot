# Phase 5D — First Owner Bootstrap & Account Lifecycle

**Status:** implemented and verified locally against SQLite and PostgreSQL 16.2.

**Alembic head:** `0017` (`0017_platform_security_events.py`).

**Scope:** secure first-Owner bootstrap, account-active enforcement, password
change, other-session revocation and operator account lifecycle commands. Public
registration, email delivery, password reset by email, MFA/SSO, workspace
deletion and other adjacent lifecycle work remain deferred.

---

## 1. Fresh production preparation

1. Provision the database and set `DATABASE_URL` to PostgreSQL.
2. Set production configuration from `.env.example`, including
   `ENVIRONMENT=production`, a 32+ character `SECRET_KEY`, secure cookies,
   explicit HTTPS CORS origins, explicit trusted hosts and the credential key
   ring.
3. Apply the complete Alembic chain:

   ```bash
   alembic -c backend/alembic.ini upgrade head
   ```

   Bootstrap requires Alembic head `0017`; it refuses any other revision.

4. Run the one-time bootstrap:

   ```bash
   python -m backend.app.cli bootstrap \
     --operator "deployment-operator-name" \
     --reason "initial production bootstrap"
   ```

   The command prompts for the initial Owner name, email, workspace name and a
   hidden password plus confirmation. The password is never accepted as a
   command-line argument and is never printed. `--password-stdin` is available
   only for controlled automation and reads one non-echoing line from stdin.

5. Verify the created account by signing in and creating any non-demo data.
6. Keep demo seeding disabled; production startup does not create sample users
   or CRM records.

### One-time protection

Bootstrap checks every application-state table, not only `users`. The explicit
list is `APPLICATION_STATE_TABLES` in
`backend/app/services/account_lifecycle.py`:

`users`, `workspaces`, `workspace_memberships`, `workspace_invitations`,
`user_sessions`, `user_tokens`, `audit_events`, `platform_security_events`,
`companies`, `leads`, `activities`, `opportunities`, `tasks`, `goals`, `signals`,
`settings`, `data_provenance`, `opportunity_history`, `ai_provider_credentials`,
`ai_usage_records`, `ai_usage_policies`, `ai_crm_context_policies`,
`ai_usage_reservations`, `ai_usage_alerts`, `ai_evaluation_runs`,
`ai_evaluation_results`, `linkedin_oauth_transactions`, `linkedin_connections`
and `linkedin_post_publications`.

Any row in any of those tables refuses bootstrap. `alembic_version` is the only
excluded table because it is migration metadata.

### Concurrent protection

- **PostgreSQL:** a transaction-scoped advisory lock (`pg_advisory_xact_lock`)
  serializes bootstrap attempts. The freshness check runs after the lock is
  acquired.
- **SQLite:** `BEGIN IMMEDIATE` acquires the write lock before the freshness
  check.

Password validation and Argon2id hashing happen before acquiring the lock, so
the lock is held only for the state check and insert transaction. A second
concurrent attempt sees the committed state and fails. User, workspace,
membership and the bootstrap platform security event are committed once; any
failure rolls the whole transaction back.

---

## 2. Account-active enforcement

The existing `users.is_active` column is the authoritative account status; no
duplicate field was added. It is already enforced centrally in
`get_current_session`, so an inactive account cannot authenticate or continue
using an existing session. This covers CRM, reports, exports, Nova, LinkedIn and
all other protected routes. Login also refuses inactive accounts without
revealing whether the password was correct.

Operator deactivation:

- locks and refreshes the target user;
- checks every workspace where the target is an Owner, including the workspace
  `owner_user_id` and active Owner memberships;
- refuses if the target is the primary Owner or the only active Owner of any
  workspace, requiring ownership transfer first;
- revokes every active session;
- sets `is_active=false`;
- preserves workspace memberships, CRM records, audit history, LinkedIn
  connection rows and encrypted token metadata;
- records a platform security event with operator attribution.

Reactivation sets `is_active=true`, clears the failed-login/lockout counters and
requires a fresh login. Previously revoked sessions are never restored.

---

## 3. Password change

`POST /api/auth/password` accepts:

```json
{
  "current_password": "...",
  "new_password": "...",
  "confirm_password": "..."
}
```

The endpoint:

- applies the existing per-IP/user login throttle;
- verifies the current password with Argon2id;
- rejects an identical new password;
- validates the central password policy;
- hashes with the existing Argon2id implementation;
- revokes every session, including the current session;
- clears the authentication cookies;
- records `account.password_changed` in platform security events;
- returns `reauth_required=true`.

The frontend adds a **Password & Sessions** card to the existing Settings page.
It provides current/new/confirm fields, client-side matching checks, server error
messages and a clean return to the login screen after the session is revoked.
There is no password-history table, so reuse of a previously used password
(beyond the immediate current password) is not prevented. That is a documented
limitation, not an implied guarantee.

---

## 4. Session management

`POST /api/auth/sessions/revoke-others` revokes only sessions belonging to the
authenticated user, excluding the current session. It returns the exact revoked
count and records `account.other_sessions_revoked`. Session tokens are never
returned to the browser; revocation is server-side via `user_sessions.revoked_at`.

The Settings security drawer also exposes this action. Revoked sessions fail
subsequent authentication checks and cannot switch workspaces.

---

## 5. Operator account commands

All commands use `python -m backend.app.cli` and require an explicit
`--operator` attribution label plus a reason for sensitive actions.

```bash
python -m backend.app.cli inspect-account --email user@example.com

python -m backend.app.cli deactivate-account \
  --email user@example.com \
  --operator "ops-shift-a" \
  --reason "security investigation"

python -m backend.app.cli reactivate-account \
  --email user@example.com \
  --operator "ops-shift-b" \
  --reason "investigation resolved"

python -m backend.app.cli reset-account-password \
  --email user@example.com \
  --operator "ops-shift-c" \
  --reason "user requested operator reset"
```

`reset-account-password` uses a hidden prompt by default; `--password-stdin` is
an automation-only non-echoing stdin path. It validates the central password
policy, revokes every session and records a redacted operator event. No password
or hash is printed.

`inspect-account` shows non-sensitive status only: user ID, name, email active
state, active session count and workspace memberships. It never shows password
hashes, tokens or secrets.

The operator label is an **attribution field**, not independent proof of
identity. OS access, database credentials and command execution remain the
deployment operator's security responsibility.

---

## 6. Security events and privacy

Migration `0017` adds `platform_security_events`, an append-only table separate
from workspace audit events. It records:

- initial Owner bootstrap;
- authenticated password change;
- other-session revocation;
- operator account deactivation;
- operator account reactivation;
- operator password reset.

Fields include event type, actor type, actor user ID or operator label, target
user ID, workspace ID where relevant, reason, source (`api`/`cli`/`system`),
sanitized metadata and timestamp. The event writer rejects or filters password,
hash, token, secret, CSRF, authorization, cookie, credential and recovery keys.
There is no API exposing platform events to ordinary workspace members.

---

## 7. Migration details

`0017_platform_security_events.py`:

- creates `platform_security_events`;
- foreign keys to users/workspaces use `SET NULL`;
- check constraints for actor type and source;
- indexes for event type, target user and operator label;
- upgrade and downgrade are supported on SQLite and PostgreSQL.

Existing users remain active because no column or value change was needed.
`ALEMBIC_HEAD` and application startup now require `0017`.

---

## 8. Tests added

- `tests/test_phase5d_bootstrap.py` — fresh SQLite/PostgreSQL bootstrap,
  atomicity, repeat/existing-state refusal, CRM/AI/LinkedIn state refusal,
  migration-head mismatch, concurrent bootstrap and CLI password non-disclosure.
- `tests/test_phase5d_account_lifecycle.py` — password change validation,
  session revocation, inactive-account enforcement across protected routes,
  reactivation, last/primary Owner protection, operator reset, operator CLI
  attribution and concurrent ownership/deactivation invariants.
- `e2e/tests/security-account.spec.js` — Settings password change and
  other-session revocation in the browser.
- Migration and schema assertions updated to head `0017`.

---

## 9. Verification

| Check | Result |
| --- | --- |
| SQLite full backend suite | **458 passed, 12 skipped** |
| PostgreSQL 16.2 full backend suite | **464 passed, 6 skipped** |
| Bootstrap/account lifecycle tests | 9 bootstrap + 9 account tests in the full suites; 1 PostgreSQL-only account test skipped on SQLite |
| SQLite migration suite | **6 passed** |
| PostgreSQL migration/constraint suite | **6 passed** |
| PostgreSQL dialect/concurrency suite | **12 passed** |
| Playwright | **88 passed** (including the new account security scenario) |
| Python compilation | passed |
| JavaScript syntax | passed |
| Dependency check | `pip check` passed |
| Alembic head | `0017` |
| Original `bd_copilot.db` SHA-256 | `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C` |

Remote GitHub Actions has **not** been run or confirmed for this phase.

Skipped tests are the expected PostgreSQL-only concurrency tests on SQLite and
the PostgreSQL migration suite when its dedicated URL is not configured. No
browser test was removed or silently skipped. The earlier Phase 5B report of 89
Playwright tests included two temporary diagnostic specs created and deleted
during that phase's troubleshooting; the tracked Phase 5C suite was 87. Phase 5D
adds one tracked account-security spec for a total of **88**.

---

## 10. Known limitations

- No password history beyond rejecting the immediate current password.
- No email delivery, password reset by email, email verification, MFA or SSO.
- No public registration, unauthenticated workspace creation or global admin web
  console.
- Operator attribution is a label, not cryptographic operator identity.
- Account deactivation is a platform operation; there is no workspace UI for an
  operator to manage other accounts.
- Platform security events are not exposed through a workspace API.
- Remote CI PostgreSQL jobs remain pending.
- No live AI or LinkedIn calls were added.

---

## 11. Fresh deployment sequence

1. Back up any existing database.
2. Set production environment variables and a secure key ring.
3. Run `alembic upgrade head`; confirm `0017`.
4. Run `python -m backend.app.cli bootstrap --operator "..."`.
5. Sign in as the initial Owner and create/verify workspace settings.
6. Keep `LINKEDIN_SHARE_PRODUCT_ENABLED=false` and
   `LINKEDIN_TRUST_OIDC_SUB_AS_PERSON_ID=false` until the previously documented
   external approval and live verification steps are complete.
7. Probe `/ready` before directing traffic to the application.

The original `bd_copilot.db` must never be used as the bootstrap or migration
target.
