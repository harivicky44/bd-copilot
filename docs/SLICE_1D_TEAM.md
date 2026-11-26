# Slice 1D — Workspace Lifecycle, Team Membership, Invitations and Audit

**Status:** implemented for API use. Frontend workspace/team UI, real email delivery, Nova AI and external integrations remain out of scope.

## API inventory

### Auth and workspace context

- `POST /api/auth/login`
- `GET /api/auth/me`
- `POST /api/auth/logout`
- `POST /api/auth/session/rotate` — preserves the selected workspace

### Workspaces

- `GET /api/workspaces` — active workspaces accessible to the authenticated user
- `POST /api/workspaces` — create a workspace; creator becomes Owner
- `GET /api/workspaces/current` — active workspace, role and permissions
- `POST /api/workspaces/{workspace_id}/select` — server-side active-workspace selection
- `POST /api/workspaces/{workspace_id}/archive` — archive-only lifecycle action
- `GET /api/workspaces/{workspace_id}/members`
- `GET /api/workspaces/{workspace_id}/members/{user_id}`
- `PATCH /api/workspaces/{workspace_id}/members/{user_id}` — role/status changes
- `DELETE /api/workspaces/{workspace_id}/members/{user_id}` — remove membership
- `POST /api/workspaces/{workspace_id}/transfer-ownership`
- `GET /api/workspaces/{workspace_id}/audit`

### Invitations

- `POST /api/workspaces/{workspace_id}/invitations`
- `GET /api/workspaces/{workspace_id}/invitations`
- `POST /api/workspaces/{workspace_id}/invitations/{invitation_id}/revoke`
- `POST /api/workspaces/{workspace_id}/invitations/{invitation_id}/resend`
- `POST /api/invitations/accept`

All state-changing workspace/membership/invitation endpoints require CSRF when an authenticated session is used. New-user invitation acceptance uses the invitation token as the capability and has no pre-existing session.

## Workspace-selection design

- The trusted selection is `UserSession.active_workspace_id`, stored in the session row.
- `GET /api/workspaces/{id}/...` resource paths validate active membership for that workspace; the path is a selector, not proof.
- `POST /api/workspaces/{id}/select` verifies active membership and an active workspace, then updates the server-side session.
- Header/query/body `workspace_id` values are never consulted for authorization.
- Exactly one active membership is auto-selected server-side.
- Multiple active memberships without a selection return `409`.
- A selected workspace that becomes unavailable fails closed; if exactly one authorized membership remains, automatic selection is preserved.
- Archived workspaces are not selectable and are omitted from workspace listings.
- Session rotation copies the valid selected workspace to the new session row.

## Membership and ownership rules

- Members can list/view team membership but cannot administer it.
- Only Owner/Admin can change roles or suspend/reactivate/remove members.
- Manager, Member and Viewer cannot administer membership.
- Owner membership cannot be edited or removed through normal member routes; ownership changes use the explicit transfer endpoint.
- Ownership transfer requires the current Owner, an active target membership/user and a transactional role swap.
- The last active Owner is protected by blocking Owner role/status/delete mutations and by the transfer transaction.
- Owner role cannot be granted through invitation or member role-edit payloads.
- Suspended/removed memberships fail workspace access immediately through the session dependency.
- Archiving a workspace never deletes CRM records.

## Invitation security

- Tokens are generated with `secrets.token_urlsafe(32)`.
- Only SHA-256 token hashes are stored in `workspace_invitations`.
- Tokens are single-use, expiry-limited and validated against normalized email/workspace/role.
- Acceptance uses an atomic conditional update so concurrent redemption can only succeed once.
- Duplicate pending invitations and duplicate active memberships are rejected.
- Invitations cannot grant the Owner role.
- Existing users must authenticate and match the invited email.
- New users can create an account only through a valid token, with the existing Argon2id password policy.
- New invited users are **not** marked email-verified because the development outbox does not prove email ownership.
- `email_verified_at` is left null for those accounts.

### Development outbox

- `DEV_OUTBOX_DIR` defaults to `dev_outbox/`.
- It is enabled only for `development`, `local` and `test`.
- It writes invitation message JSONL locally, with the raw token; the directory is git-ignored.
- Raw invitation tokens are not returned by invitation APIs.
- In any other environment invitation creation/resend returns `503` rather than pretending email was sent.
- Real SMTP/provider delivery remains future work.

## Audit events

Events are written transactionally with their actions:

- `workspace.created`
- `workspace.selected`
- `workspace.archived`
- `invitation.created`
- `invitation.resent`
- `invitation.revoked`
- `invitation.accepted`
- `membership.activated`
- `membership.role_changed`
- `membership.suspended`
- `membership.reactivated`
- `membership.removed`
- `workspace.owner_transferred`

Each event records actor, workspace, entity type/ID, safe metadata and timestamp. Audit metadata is sanitized and never includes passwords, session/CSRF tokens, invitation tokens or credentials. Audit history is workspace-scoped and readable only by Owner/Admin.

## Query audit

Current inventory: **60 `db.query` call sites across 16 files**, including the new workspace, membership, invitation and audit paths. A heuristic source audit found **0 tenant-model CRM query blocks without a `workspace_id` filter**. Workspace/membership/invitation/audit queries are either scoped by `workspace_id` or are identity/session lookups.

## Tests

Final suite: **67 passed**, one pre-existing FastAPI/httpx TestClient deprecation warning.

`tests/test_team_lifecycle.py` adds 22 tests covering:

- Workspace creation and Owner membership.
- Multi-workspace listing and valid selection.
- Foreign/archived selection rejection.
- Session rotation preserving workspace selection.
- Role changes and forbidden role paths.
- Suspension/reactivation and session access loss/recovery.
- Removal and last-Owner protection.
- Ownership transfer and Owner-only enforcement.
- Non-destructive archival.
- Invitation creation, role restrictions, token hashing/outbox separation.
- Duplicate pending invitations and existing-member rejection.
- Expired/revoked/resend behavior.
- Existing-user acceptance and new-user account creation.
- Email/token mismatch and unauthenticated existing-user rejection.
- Concurrent single-use redemption.
- Invitation listing and cross-workspace inspection rejection.
- Workspace-scoped audit creation and access.
- CSRF on workspace/member/invitation/ownership/archive operations.
- Production delivery unavailability.

## Database migration

No migration was required. The accepted `0002` schema already contains workspaces, memberships, invitations, audit events, session selection, hashes, status fields and expiry timestamps.

## Remaining risks / limitations

- No frontend workspace switcher, team management UI, invitation-acceptance UI or audit UI.
- No real SMTP/provider delivery. Production invitation creation is intentionally unavailable.
- The development outbox stores raw invitation tokens on the local filesystem for development; it is git-ignored and must not be used in production.
- No scheduled invitation-expiry job; status and acceptance enforce expiry lazily.
- No unarchive flow; archive is terminal in this slice. Archived workspace audit remains in the database but the workspace is not accessible through normal API context.
- No rate limiting specifically for invitation creation or member administration.
- Duplicate-pending protection is service-level; there is no database partial unique constraint for concurrent invitation creation.
- Invitation-created accounts are not email-verified. A future real-delivery flow should decide when verification can be set.
- Existing CRM reports still use display-only period labels; not part of this slice.
- Nova remains deterministic template generation; no provider integration.

## Manual verification

```powershell
$env:DATABASE_URL = "sqlite:///C:/path/to/verified/migrated-copy.db"
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
.\.venv\Scripts\python.exe -m backend.app.cli set-password --email demo.owner@example.test
```

Use `POST /api/auth/login`, then `GET /api/workspaces`, `POST /api/workspaces/{id}/select`, and the membership/invitation/audit APIs. Do not run against the original `bd_copilot.db`.
