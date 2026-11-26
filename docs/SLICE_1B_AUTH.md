# Slice 1B — Authentication and Session Management

**Status:** implemented for API use. Frontend UI, workspace invitations and workspace-scoped CRM authorization remain out of scope.

## Endpoints

| Method | Path | Access | Purpose |
|---|---|---|---|
| `POST` | `/api/auth/login` | Public | Verify email/password and create a session |
| `GET` | `/api/auth/me` | Authenticated | Return the current user |
| `POST` | `/api/auth/logout` | Authenticated + CSRF | Revoke the current session and clear cookies |
| `POST` | `/api/auth/session/rotate` | Authenticated + CSRF | Issue a new session token and revoke the old one |

All existing CRM routers now require authentication. Health checks, the frontend shell and auth endpoints remain public.

Unsafe cookie-authenticated requests require an `X-CSRF-Token` header matching the `bd_csrf` cookie. Login does not require CSRF because no authenticated session exists yet.

The pre-auth snapshot `docs/openapi_baseline.json` remains historical. The current contract adds four `/api/auth/*` paths and removes the unregistered extension paths; it is not regenerated in this slice.

## Login response

The login and rotation responses contain:

```json
{
  "user": { "...": "..." },
  "csrf_token": "per-session-csrf-token",
  "expires_at": "2026-11-26T12:00:00"
}
```

The raw **session token is never returned in JSON**. It is delivered only in the HttpOnly `bd_session` cookie. The database stores only SHA-256 hashes of session and CSRF tokens.

## Cookie configuration

| Setting | Default | Notes |
|---|---|---|
| `SESSION_COOKIE_NAME` | `bd_session` | HttpOnly session cookie |
| `SESSION_COOKIE_SECURE` | `false` | Must be `true` in production; set for HTTPS |
| `SESSION_COOKIE_SAMESITE` | `lax` | `strict` or `none` also supported; `none` requires Secure |
| `CSRF_COOKIE_NAME` | `bd_csrf` | Readable by same-origin JavaScript for the double-submit header |
| `SESSION_IDLE_MINUTES` | `60` | Idle timeout |
| `SESSION_ABSOLUTE_HOURS` | `12` | Absolute session lifetime |
| `LOGIN_MAX_FAILED_ATTEMPTS` | `5` | Durable account lockout threshold |
| `LOGIN_LOCKOUT_MINUTES` | `15` | Lockout duration |
| `LOGIN_THROTTLE_ATTEMPTS` | `20` | In-process per-IP throttle |
| `LOGIN_THROTTLE_WINDOW_SECONDS` | `300` | Throttle window |
| `PASSWORD_MIN_LENGTH` | `12` | CLI password policy |

`CORS_ORIGINS` defaults to the local frontend origins and must not be `*` when credentials are enabled.

## Existing sample-user bootstrap

Interactive prompt (password input is not echoed):

```powershell
.\.venv\Scripts\python.exe -m backend.app.cli set-password --email demo.owner@example.test
```

Automation-only stdin variant (pipe one line from an approved secret source):

```powershell
# Example shape only. Do not create a plaintext password file in the repository.
# <secret-source-command> | .\.venv\Scripts\python.exe -m backend.app.cli set-password --email demo.owner@example.test --password-stdin
```

The command:

- requires an existing active user;
- requires the password policy;
- hashes with Argon2id;
- never prints the password or hash;
- refuses to overwrite an existing password, including on a second run.

Do not place a password in command-line arguments or source control.

## Temporary CRM write behavior

Until workspace-aware CRUD is implemented (Slice 1D), authenticated unsafe operations on legacy CRM routers return:

```text
409 Conflict
{"detail": "Workspace-aware CRM writes are not enabled yet. No records were changed."}
```

This prevents unhandled 500 responses caused by the new non-null `workspace_id` columns. It does not assign a default workspace and does not bypass database constraints.

## Security decisions

- Argon2id password hashing through `pwdlib[argon2]`.
- Opaque 256-bit-class session tokens from `secrets.token_urlsafe`; only SHA-256 hashes stored.
- Session fixation avoided by issuing a new token on login and rotation.
- Generic `401 Invalid email or password` for wrong password, unknown account, inactive account and locked account.
- Dummy password verification for unknown/locked accounts to reduce timing differences.
- Durable account lockout plus a best-effort in-process per-IP login throttle.
- CSRF double-submit protection for all unsafe authenticated requests.
- Explicit CORS origin list instead of wildcard with credentials.
- No session token, password or password hash is written to logs or API response bodies. The CSRF token is intentionally returned to the browser and stored in the non-HttpOnly `bd_csrf` cookie so same-origin JavaScript can send it back in the header.

## Tests

`tests/test_auth.py` covers successful login, generic incorrect-password failure, inactive accounts, repeated-failure lockout, throttling, session persistence, expiry, revocation, logout, CSRF, cookie attributes, unauthenticated access and the legacy-write 409 response.

`tests/test_cli.py` covers initial CLI password setup, Argon2id storage, absence of password output and refusal to overwrite.

`tests/conftest.py` applies real migrations to a temporary database and provides authenticated fixtures. The original `bd_copilot.db` is never opened by the tests.

## Outstanding limitations

- CRM queries remain globally scoped. Authentication is required, but workspace data isolation is **not** complete until Slice 1D.
- The frontend has no login screen, workspace switcher or CSRF header integration; it will receive `401` responses until the UI/auth slice.
- Invitations, membership management and workspace switching are not enabled.
- No email verification, password reset, external email delivery or multi-factor authentication is implemented.
- The per-IP login throttle is in-memory and resets on process restart; account lockout is durable in the database.
- Session cleanup is lazy (expired sessions are rejected and marked revoked when used); there is no scheduled purge command yet.
- Sample CRM data is seeded only in `development`, `local` and `test` environments. A production first-owner creation flow is not part of this slice; the CLI can set a password only for an existing user.
- The frontend does not yet consume the CSRF token, update it after session rotation, or redirect on `401`.
