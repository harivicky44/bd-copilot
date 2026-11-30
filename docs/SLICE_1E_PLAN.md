# Slice 1E — Frontend Authentication, Workspace and Team UI Plan

**Status:** implementation plan approved for execution. No backend contract changes are required.

## Discovery findings

- Entry point: `frontend/index.html`; no build system or package manager.
- Routing: hash routing in `frontend/js/app.js`; page modules are plain classes attached to `window`.
- API transport: `frontend/js/api.js` (`fetch`), currently without credentials, CSRF or authenticated error handling.
- Application shell is rendered before authentication; header/sidebar contain hard-coded user values.
- Existing pages fetch their data on each render, so workspace changes can invalidate them by re-rendering; several static selection IDs must be reset.
- Reusable UI: `.card`, `.btn`, `.form-input`, `.form-select`, `.data-table`, `.tabs-nav`, `.badge`, `ModalManager`, `DrawerManager`, `Toast`, existing CSS variables and typography.
- Backend contracts available:
  - Auth: `/api/auth/login`, `/api/auth/me`, `/api/auth/logout`, `/api/auth/session/rotate`.
  - Workspaces: list/create/current/select/archive, members, ownership transfer, audit.
  - Invitations: create/list/revoke/resend/accept.
- Cookies: `bd_session` HttpOnly; `bd_csrf` readable. Unsafe requests use `X-CSRF-Token`.
- Workspace selection is server-side in `UserSession.active_workspace_id`; multi-membership users receive `409` until selection.
- Invitation acceptance has no pre-acceptance preview endpoint, so invited email/workspace/role can only be shown from the acceptance response. The UI will clearly handle this limitation rather than inventing a backend endpoint.
- No browser automation exists. Playwright with the installed system Edge/Chrome will be used as a development-only test dependency; screenshots are written to a local output directory and are not committed.

## Implementation plan

1. **Authenticated API client**
   - Add `credentials: 'include'`, CSRF cookie/header handling, authenticated/CSRF error objects and global `401` event.
   - Add auth/workspace/member/invitation/audit methods using only existing contracts.
   - Fix multipart import error handling.

2. **Auth and workspace shell**
   - Add `AppState` for user, workspaces, current workspace, role and permissions.
   - Add `AuthPage` login, workspace chooser/setup, invitation acceptance and session-expired states.
   - Update `App` to bootstrap auth and workspace before showing CRM content.
   - Hide the application shell until authenticated and workspace-ready.

3. **Workspace switcher**
   - Add a header switcher showing current workspace, role and available workspaces.
   - Add create-workspace and manage-team actions.
   - On switch: clear the workspace pane, call the selection API, refresh state, reset static page selections, and re-render the active route.
   - Handle `403`, `404`, `409` truthfully and refresh state.

4. **Team page**
   - Add `#team` page/nav entry using existing card/table/tab styles.
   - Members: details, role/status updates, suspend/reactivate/remove, Owner-only transfer.
   - Invitations: admin-only list/create/resend/revoke; no tokens displayed.
   - Audit: Owner/Admin-only event table with actor/date/target/metadata.
   - Archive workspace control for the Owner.
   - Hide/disable actions based on `AppState.permissions`; backend remains authoritative.

5. **Existing CRM integration**
   - Route all calls through the authenticated API client.
   - Replace hard-coded user names with the authenticated user.
   - Add role-based visibility for write actions on Mission Control, Relationships, Accounts and Settings.
   - Replace hard-coded company selector data in lead creation with workspace companies.
   - Fix settings profile/goal IDs to use current workspace data.
   - Make Nova actions unavailable to Viewers and remove the `|| 1` cross-workspace entity fallback.
   - Preserve the existing layouts, typography, colors and page structure.

6. **Testing**
   - Keep the backend regression suite green.
   - Add Playwright browser checks against a temporary migrated database and isolated users/workspaces:
     login/error/logout, workspace switch/data refresh, team roles/invitations/audit, invitation acceptance, Viewer read-only, session-expiry UI, screenshots.
   - No localStorage/sessionStorage session tokens; invitation tokens stay in the URL hash for the current page only.

## Boundaries

No backend schema, auth, permissions, Nova provider, LinkedIn, SMTP or integration changes. The original `bd_copilot.db` is never used or migrated.

## Verification result

Implemented in the frontend only; backend contracts and schema are unchanged.

- Backend regression suite: **67 passed**, one Starlette `TestClient` deprecation warning.
- JavaScript syntax: `node --check` passed for every file under `frontend/js`.
- Browser checks: passed against a temporary migrated SQLite database with isolated Owner, Admin, Member, Viewer and invited users. Existing seeded records were confined to a clearly marked sample workspace.
- Original database SHA-256 remained `C1BE5D716EE50D57E36825DF3875087D82A8C23EBCB1FCBA5DC37797F456436C`.

Covered browser flows:

1. Unauthenticated app shell hidden; login form shown.
2. Invalid credentials show a generic sign-in error.
3. Multi-workspace login opens the workspace chooser.
4. Workspace selection opens Mission Control with the authenticated user and role.
5. Workspace switcher lists memberships and current selection.
6. Switching to an isolated workspace replaces CRM data.
7. Switching back removes stale records from the previous workspace.
8. Owner sees the member directory and management actions.
9. Member role changes require confirmation and update the table.
10. Suspend/reactivate requires confirmation and updates status.
11. Invitations can be created, listed and resent/revoked.
12. Owner/Admin audit history loads workspace events.
13. Ownership-transfer confirmation is available to the Owner only.
14. Workspace creation makes the creator Owner.
15. Workspace archiving clears the selection and returns to the chooser.
16. Settings/profile drawers show the authenticated user's stored values.
17. New-lead company options come from workspace accounts.
18. A new invited account can accept an invitation and sign in.
19. An invitation for another email returns a truthful `403` state.
20. Revoked and already-used invitations return truthful `410` states.
21. Viewer role is read-only in CRM pages and Nova drafting is disabled.
22. Viewer cannot see invitation/audit tabs or member role controls.
23. Logout clears the session and returns to sign-in.
24. Expired sessions return to sign-in with an explicit message.

The historical screenshot set is not distributed in this repository. It was removed for privacy reasons; regenerate screenshots locally if needed.

### Known limitations

- No invitation preview endpoint exists. The invited email, workspace and role are shown only after successful acceptance; the UI states this before acceptance.
- Invitation delivery is development-only (`dev_outbox/`). Production invitation create/resend returns `503`; real email delivery and SMTP are not implemented.
- Nova remains deterministic template generation with hard-coded template identity text from the existing backend. No external model provider, workspace provider configuration or real LinkedIn integration is connected.
- Expired invitations use the same server-returned `410` path as revoked/used invitations; no separate pre-acceptance status check is available without a backend endpoint change.

