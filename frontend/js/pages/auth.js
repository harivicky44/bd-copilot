// Authentication, workspace onboarding and invitation acceptance screens.
class AuthPage {
  static currentView = null;

  static getTokenFromHash() {
    const raw = window.location.hash || '';
    const query = raw.includes('?') ? raw.split('?').slice(1).join('?') : '';
    return new URLSearchParams(query).get('token') || '';
  }

  static showView(view, html) {
    const authRoot = document.getElementById('auth-root');
    const appRoot = document.getElementById('app-root');
    if (appRoot) appRoot.classList.add('app-hidden');
    if (!authRoot) return;
    authRoot.classList.remove('auth-hidden');
    authRoot.dataset.view = view;
    authRoot.innerHTML = html;
    AuthPage.currentView = view;
  }

  static hide() {
    const authRoot = document.getElementById('auth-root');
    const appRoot = document.getElementById('app-root');
    if (authRoot) {
      authRoot.classList.add('auth-hidden');
      authRoot.innerHTML = '';
      authRoot.dataset.view = '';
    }
    if (appRoot) appRoot.classList.remove('app-hidden');
    AuthPage.currentView = null;
  }

  static brandMark() {
    return `
      <div class="auth-brand">
        <div class="brand-icon-mark">
          <svg viewBox="0 0 24 24"><path d="M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5"></path></svg>
        </div>
        <div class="brand-title-wrap">
          <span class="brand-title-main">StressFree</span>
          <span class="brand-title-sub">BD Copilot</span>
        </div>
      </div>
    `;
  }

  static renderLoading(message = 'Starting your workspace...') {
    AuthPage.showView('loading', `
      <div class="auth-shell">
        <div class="auth-card auth-loading-card">
          ${AuthPage.brandMark()}
          <div class="auth-spinner"></div>
          <p class="auth-muted">${escapeHtml(message)}</p>
        </div>
      </div>
    `);
  }

  static renderLogin(message = '') {
    AuthPage.showView('login', `
      <div class="auth-shell">
        <div class="auth-card">
          ${AuthPage.brandMark()}
          <div class="auth-heading">
            <h1>Welcome back</h1>
            <p>Sign in to your business development workspace.</p>
          </div>
          ${message ? `<div class="auth-alert auth-alert-info">${escapeHtml(message)}</div>` : ''}
          <div id="auth-error" class="auth-alert auth-alert-error auth-hidden"></div>
          <form id="login-form" class="auth-form">
            <div class="form-group">
              <label class="form-label" for="login-email">Email address</label>
              <input id="login-email" class="form-input" type="email" autocomplete="username" required />
            </div>
            <div class="form-group">
              <label class="form-label" for="login-password">Password</label>
              <input id="login-password" class="form-input" type="password" autocomplete="current-password" required />
            </div>
            <button id="login-submit" class="btn btn-primary auth-submit" type="submit">Sign in</button>
          </form>
          <button class="auth-link-btn" type="button" onclick="AuthPage.renderForgotPassword()">Forgot password?</button>
          <p class="auth-footnote">Access is invitation-based for new team members.</p>
        </div>
      </div>
    `);
    document.getElementById('login-form').addEventListener('submit', AuthPage.handleLogin);
    document.getElementById('login-email').focus();
  }

  static renderForgotPassword(message = '') {
    AuthPage.showView('forgot-password', `
      <div class="auth-shell">
        <div class="auth-card">
          ${AuthPage.brandMark()}
          <div class="auth-heading">
            <h1>Reset your password</h1>
            <p>Enter your account email. We will send a reset link if the account is eligible. The response is the same whether or not an account exists.</p>
          </div>
          ${message ? `<div class="auth-alert auth-alert-info">${escapeHtml(message)}</div>` : ''}
          <div id="forgot-error" class="auth-alert auth-alert-error auth-hidden"></div>
          <form id="forgot-form" class="auth-form">
            <div class="form-group">
              <label class="form-label" for="forgot-email">Email address</label>
              <input id="forgot-email" class="form-input" type="email" autocomplete="email" required />
            </div>
            <button id="forgot-submit" class="btn btn-primary auth-submit" type="submit">Send reset link</button>
          </form>
          <button class="auth-link-btn" type="button" onclick="window.location.hash='#login'; AuthPage.renderLogin()">Back to sign in</button>
        </div>
      </div>
    `);
    document.getElementById('forgot-form').addEventListener('submit', AuthPage.handleForgotPassword);
    document.getElementById('forgot-email').focus();
  }

  static async handleForgotPassword(event) {
    event.preventDefault();
    const email = document.getElementById('forgot-email').value.trim();
    const button = document.getElementById('forgot-submit');
    const errorBox = document.getElementById('forgot-error');
    if (errorBox) errorBox.classList.add('auth-hidden');
    button.disabled = true;
    button.textContent = 'Sending...';
    try {
      const result = await ApiService.requestPasswordReset(email);
      AuthPage.renderForgotPassword(result.message || 'If an eligible account exists, a reset email has been queued.');
    } catch (error) {
      if (errorBox) {
        errorBox.textContent = error.message || 'Unable to request a reset link.';
        errorBox.classList.remove('auth-hidden');
      }
      button.disabled = false;
      button.textContent = 'Send reset link';
    }
  }

  static async handleEmailVerificationLink() {
    const token = AuthPage.getTokenFromHash();
    if (!token) {
      AuthPage.renderEmailVerificationResult(false, 'This verification link is incomplete.');
      return;
    }
    AuthPage.showView('verify-email', `
      <div class="auth-shell"><div class="auth-card">
        ${AuthPage.brandMark()}
        <div class="auth-loading"><p>Verifying your email...</p></div>
      </div></div>
    `);
    try {
      const result = await ApiService.confirmEmailVerification(token);
      AuthPage.renderEmailVerificationResult(true, result.message || 'Email address verified.');
    } catch (error) {
      AuthPage.renderEmailVerificationResult(false, error.message || 'This verification link is invalid or expired.');
    }
  }

  static async goToLogin(message = '') {
    try {
      await ApiService.logout();
    } catch (error) {
      // A password reset may already have revoked the session.
    }
    ApiService.clearCsrfToken();
    window.location.hash = '#login';
    if (window.AppState) {
      window.AppState.resetAll();
      window.AppState.ready = false;
    }
    AuthPage.renderLogin(message);
  }

  static renderEmailVerificationResult(success, message) {
    AuthPage.showView('verify-email-result', `
      <div class="auth-shell"><div class="auth-card">
        ${AuthPage.brandMark()}
        <div class="auth-heading">
          <h1>${success ? 'Email verified' : 'Verification unavailable'}</h1>
          <p>${escapeHtml(message)}</p>
        </div>
        <button class="btn btn-primary auth-submit" type="button" onclick="AuthPage.goToLogin(${success ? "'Email verified. Sign in to continue.'" : "''"})">Go to sign in</button>
      </div></div>
    `);
  }

  static renderResetPassword(token, message = '') {
    if (!token) {
      AuthPage.showView('reset-password-result', `
        <div class="auth-shell"><div class="auth-card">
          ${AuthPage.brandMark()}
          <div class="auth-heading"><h1>Reset link unavailable</h1><p>This password reset link is incomplete or expired.</p></div>
          <button class="btn btn-primary auth-submit" type="button" onclick="window.location.hash='#login'; AuthPage.renderLogin()">Go to sign in</button>
        </div></div>
      `);
      return;
    }
    AuthPage.showView('reset-password', `
      <div class="auth-shell"><div class="auth-card">
        ${AuthPage.brandMark()}
        <div class="auth-heading"><h1>Choose a new password</h1><p>Your reset link is single-use. After the password changes, all sessions are signed out.</p></div>
        ${message ? `<div class="auth-alert auth-alert-info">${escapeHtml(message)}</div>` : ''}
        <div id="reset-error" class="auth-alert auth-alert-error auth-hidden"></div>
        <form id="reset-form" class="auth-form">
          <div class="form-group"><label class="form-label" for="reset-new">New password</label><input id="reset-new" class="form-input" type="password" autocomplete="new-password" required /></div>
          <div class="form-group"><label class="form-label" for="reset-confirm">Confirm new password</label><input id="reset-confirm" class="form-input" type="password" autocomplete="new-password" required /></div>
          <button id="reset-submit" class="btn btn-primary auth-submit" type="submit">Reset password</button>
        </form>
        <button class="auth-link-btn" type="button" onclick="window.location.hash='#login'; AuthPage.renderLogin()">Back to sign in</button>
      </div></div>
    `);
    document.getElementById('reset-form').addEventListener('submit', (event) => AuthPage.handleResetPassword(event, token));
  }

  static async handleResetPassword(event, token) {
    event.preventDefault();
    const newPassword = document.getElementById('reset-new').value;
    const confirmPassword = document.getElementById('reset-confirm').value;
    const errorBox = document.getElementById('reset-error');
    if (errorBox) errorBox.classList.add('auth-hidden');
    if (newPassword !== confirmPassword) {
      if (errorBox) { errorBox.textContent = 'Passwords do not match.'; errorBox.classList.remove('auth-hidden'); }
      return;
    }
    const button = document.getElementById('reset-submit');
    button.disabled = true;
    button.textContent = 'Resetting...';
    try {
      await ApiService.confirmPasswordReset(token, newPassword, confirmPassword);
      AuthPage.renderResetPasswordSuccess();
    } catch (error) {
      if (errorBox) { errorBox.textContent = error.message || 'Unable to reset the password.'; errorBox.classList.remove('auth-hidden'); }
      button.disabled = false;
      button.textContent = 'Reset password';
    }
  }

  static renderResetPasswordSuccess() {
    AuthPage.showView('reset-password-success', `
      <div class="auth-shell"><div class="auth-card">
        ${AuthPage.brandMark()}
        <div class="auth-heading"><h1>Password reset</h1><p>Your password was changed and all sessions were signed out. Sign in with the new password.</p></div>
        <button class="btn btn-primary auth-submit" type="button" onclick="AuthPage.goToLogin('Password reset complete. Sign in with the new password.')">Go to sign in</button>
      </div></div>
    `);
  }

  static async handleLogin(event) {
    event.preventDefault();
    const email = document.getElementById('login-email').value.trim();
    const password = document.getElementById('login-password').value;
    const button = document.getElementById('login-submit');
    AuthPage.setError('');
    button.disabled = true;
    button.textContent = 'Signing in...';
    try {
      const result = await ApiService.login(email, password);
      ApiService.setCsrfToken(result.csrf_token);
      AppState.user = result.user;
      await App.startAfterLogin();
    } catch (error) {
      AuthPage.setError(error.message || 'Sign-in failed.');
      button.disabled = false;
      button.textContent = 'Sign in';
    }
  }

  static setError(message) {
    const box = document.getElementById('auth-error');
    if (!box) return;
    if (!message) {
      box.textContent = '';
      box.classList.add('auth-hidden');
      return;
    }
    box.textContent = message;
    box.classList.remove('auth-hidden');
  }

  static renderWorkspaceChooser(workspaces = [], message = '') {
    const items = workspaces.map((workspace) => `
      <button class="workspace-choice ${workspace.is_current ? 'selected' : ''}" onclick="AuthPage.selectWorkspace(${workspace.id})">
        <div class="workspace-choice-main">
          <div class="workspace-choice-icon">${escapeHtml((workspace.name || 'W').slice(0, 1).toUpperCase())}</div>
          <div class="workspace-choice-text">
            <strong>${escapeHtml(workspace.name)}</strong>
            <span>${escapeHtml(workspace.role)}${workspace.is_demo ? ' • Sample data' : ''}</span>
          </div>
        </div>
        <span class="badge ${workspace.is_current ? 'badge-connected' : 'badge-in-conversation'}">${workspace.is_current ? 'Current' : 'Open'}</span>
      </button>
    `).join('');

    AuthPage.showView('workspaces', `
      <div class="auth-shell auth-shell-wide">
        <div class="auth-card">
          ${AuthPage.brandMark()}
          <div class="auth-heading">
            <h1>Choose a workspace</h1>
            <p>Signed in as ${escapeHtml(AppState.user?.email || '')}. Select the team context to open.</p>
          </div>
          ${message ? `<div class="auth-alert auth-alert-info">${escapeHtml(message)}</div>` : ''}
          <div id="workspace-error" class="auth-alert auth-alert-error auth-hidden"></div>
          ${items ? `<div class="workspace-choice-list">${items}</div>` : '<p class="auth-muted">No active workspace memberships were found.</p>'}
          <div class="auth-divider"><span>Create a new workspace</span></div>
          <form id="create-workspace-form" class="auth-inline-form">
            <input id="new-workspace-name" class="form-input" type="text" placeholder="Workspace name" required />
            <button id="create-workspace-submit" class="btn btn-primary" type="submit">Create</button>
          </form>
          <button class="auth-link-btn" type="button" onclick="App.logout()">Sign out</button>
        </div>
      </div>
    `);
    document.getElementById('create-workspace-form').addEventListener('submit', AuthPage.handleCreateWorkspace);
  }

  static async selectWorkspace(workspaceId) {
    AuthPage.renderLoading('Switching workspace...');
    try {
      const current = await ApiService.selectWorkspace(workspaceId);
      AppState.applyCurrent(current);
      AppState.workspaces = await ApiService.getWorkspaces();
      try {
        AppState.members = await ApiService.getMembers(AppState.workspaceId);
      } catch (error) {
        AppState.members = [];
      }
      await App.enterApp();
    } catch (error) {
      AuthPage.renderWorkspaceChooser(AppState.workspaces, error.message || 'Unable to open that workspace.');
    }
  }

  static async handleCreateWorkspace(event) {
    event.preventDefault();
    const input = document.getElementById('new-workspace-name');
    const button = document.getElementById('create-workspace-submit');
    const name = input.value.trim();
    if (!name) return;
    button.disabled = true;
    button.textContent = 'Creating...';
    try {
      const workspace = await ApiService.createWorkspace(name);
      const current = await ApiService.getCurrentWorkspace();
      AppState.applyCurrent(current);
      AppState.workspaces = await ApiService.getWorkspaces();
      try {
        AppState.members = await ApiService.getMembers(AppState.workspaceId);
      } catch (error) {
        AppState.members = [];
      }
      await App.enterApp();
    } catch (error) {
      const box = document.getElementById('workspace-error');
      if (box) {
        box.textContent = error.message || 'Unable to create the workspace.';
        box.classList.remove('auth-hidden');
      }
      button.disabled = false;
      button.textContent = 'Create';
    }
  }

  static async renderInvitation() {
    const token = AuthPage.getTokenFromHash();
    if (!token) {
      AuthPage.renderInvitationError('This invitation link is incomplete.');
      return;
    }
    // Keep the token in memory for this view only. Do not leave it in the
    // address bar, browser history or test/reporting URLs after page load.
    window.history.replaceState(null, '', '#invite');

    AuthPage.renderLoading('Checking your invitation...');
    let user = null;
    try {
      user = await ApiService.getMe({ suppressAuthEvent: true });
    } catch (error) {
      user = null;
    }

    if (user) {
      AppState.user = user;
      AuthPage.renderInvitationPanel(user, token);
    } else {
      AuthPage.renderInvitationAuthTabs(token, 'new');
    }
  }

  static invitationBase(token, body) {
    return `
      <div class="auth-shell">
        <div class="auth-card">
          ${AuthPage.brandMark()}
          <div class="auth-heading">
            <h1>Join a workspace</h1>
            <p>Your invitation is verified by the server when you accept it.</p>
          </div>
          <div class="auth-note">The workspace, role and invited email are confirmed in the success state after acceptance.</div>
          <div id="invite-error" class="auth-alert auth-alert-error auth-hidden"></div>
          ${body}
          <input id="invite-token" type="hidden" value="${escapeHtml(token)}" />
        </div>
      </div>
    `;
  }

  static renderInvitationAuthTabs(token, mode = 'new') {
    const newPanel = `
      <form id="invite-new-form" class="auth-form ${mode === 'new' ? '' : 'auth-hidden'}">
        <div class="form-group">
          <label class="form-label" for="invite-name">Full name</label>
          <input id="invite-name" class="form-input" type="text" autocomplete="name" required />
        </div>
        <div class="form-group">
          <label class="form-label" for="invite-password">Password</label>
          <input id="invite-password" class="form-input" type="password" autocomplete="new-password" required />
        </div>
        <div class="form-group">
          <label class="form-label" for="invite-confirm">Confirm password</label>
          <input id="invite-confirm" class="form-input" type="password" autocomplete="new-password" required />
        </div>
        <button id="invite-new-submit" class="btn btn-primary auth-submit" type="submit">Create account and accept</button>
      </form>
    `;
    const signInPanel = `
      <form id="invite-signin-form" class="auth-form ${mode === 'signin' ? '' : 'auth-hidden'}">
        <div class="form-group">
          <label class="form-label" for="invite-email">Email address</label>
          <input id="invite-email" class="form-input" type="email" autocomplete="username" required />
        </div>
        <div class="form-group">
          <label class="form-label" for="invite-signin-password">Password</label>
          <input id="invite-signin-password" class="form-input" type="password" autocomplete="current-password" required />
        </div>
        <button id="invite-signin-submit" class="btn btn-primary auth-submit" type="submit">Sign in and accept</button>
      </form>
    `;

    AuthPage.showView('invitation', AuthPage.invitationBase(token, `
      <div class="auth-tabs">
        <button type="button" class="auth-tab ${mode === 'new' ? 'active' : ''}" data-invite-mode="new">New account</button>
        <button type="button" class="auth-tab ${mode === 'signin' ? 'active' : ''}" data-invite-mode="signin">Sign in</button>
      </div>
      ${newPanel}
      ${signInPanel}
    `));

    document.querySelectorAll('[data-invite-mode]').forEach((button) => {
      button.addEventListener('click', () => AuthPage.renderInvitationAuthTabs(token, button.dataset.inviteMode));
    });
    document.getElementById('invite-new-form').addEventListener('submit', (event) => AuthPage.handleInviteNew(event, token));
    document.getElementById('invite-signin-form').addEventListener('submit', (event) => AuthPage.handleInviteSignIn(event, token));
  }

  static renderInvitationPanel(user, token) {
    AuthPage.showView('invitation', AuthPage.invitationBase(token, `
      <div class="auth-signed-in">
        <div class="auth-signed-in-label">Signed in as</div>
        <strong>${escapeHtml(user.name)}</strong>
        <span>${escapeHtml(user.email)}</span>
      </div>
      <form id="invite-authenticated-form" class="auth-form">
        <button id="invite-authenticated-submit" class="btn btn-primary auth-submit" type="submit">Accept invitation</button>
      </form>
      <button class="auth-link-btn" type="button" onclick="AuthPage.signOutForInvitation()">Use another account</button>
    `));
    document.getElementById('invite-authenticated-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      await AuthPage.acceptInvitation(token, {}, true);
    });
  }

  static async signOutForInvitation() {
    try {
      await ApiService.logout();
    } catch (error) {
      // The invitation page must remain usable even if the session already expired.
    }
    ApiService.clearCsrfToken();
    AppState.resetAll();
    await AuthPage.renderInvitation();
  }

  static setInviteError(message) {
    const box = document.getElementById('invite-error');
    if (!box) return;
    if (!message) {
      box.textContent = '';
      box.classList.add('auth-hidden');
      return;
    }
    box.textContent = message;
    box.classList.remove('auth-hidden');
  }

  static async handleInviteNew(event, token) {
    event.preventDefault();
    const name = document.getElementById('invite-name').value.trim();
    const password = document.getElementById('invite-password').value;
    const confirm = document.getElementById('invite-confirm').value;
    const button = document.getElementById('invite-new-submit');
    AuthPage.setInviteError('');
    if (password !== confirm) {
      AuthPage.setInviteError('The passwords do not match.');
      return;
    }
    button.disabled = true;
    button.textContent = 'Creating account...';
    await AuthPage.acceptInvitation(token, { name, password }, false, button, 'Create account and accept');
  }

  static async handleInviteSignIn(event, token) {
    event.preventDefault();
    const email = document.getElementById('invite-email').value.trim();
    const password = document.getElementById('invite-signin-password').value;
    const button = document.getElementById('invite-signin-submit');
    AuthPage.setInviteError('');
    button.disabled = true;
    button.textContent = 'Signing in...';
    try {
      const login = await ApiService.login(email, password);
      ApiService.setCsrfToken(login.csrf_token);
      AppState.user = login.user;
      await AuthPage.acceptInvitation(token, {}, true, button, 'Sign in and accept');
    } catch (error) {
      AuthPage.setInviteError(error.message || 'Sign-in failed.');
      button.disabled = false;
      button.textContent = 'Sign in and accept';
    }
  }

  static async acceptInvitation(token, payload, existingUser, button = null, label = 'Accept invitation') {
    try {
      const result = await ApiService.acceptInvitation({ token, ...payload });
      AuthPage.renderInvitationSuccess(result, !existingUser);
    } catch (error) {
      if (error.status === 401 && !existingUser) {
        AuthPage.renderInvitationAuthTabs(token, 'signin');
        AuthPage.setInviteError('An account already exists for this invitation. Use “Sign in” to accept it.');
        return;
      }
      const messages = {
        401: 'Sign in to accept this invitation.',
        403: 'This invitation belongs to a different email address.',
        404: 'This invitation link is invalid.',
        409: 'This invitation was already used or the account already belongs to the workspace.',
        410: 'This invitation is expired, revoked or no longer valid.',
      };
      AuthPage.setInviteError(messages[error.status] || error.message || 'Unable to accept the invitation.');
      if (button) {
        button.disabled = false;
        button.textContent = label;
      }
    }
  }

  static renderInvitationSuccess(result, newAccount) {
    AuthPage.showView('invitation-success', `
      <div class="auth-shell">
        <div class="auth-card">
          ${AuthPage.brandMark()}
          <div class="auth-success-icon">✓</div>
          <div class="auth-heading">
            <h1>Invitation accepted</h1>
            <p>You joined <strong>${escapeHtml(result.workspace_name)}</strong> as <strong>${escapeHtml(result.role)}</strong>.</p>
          </div>
          <div class="auth-detail-list">
            <div><span>Email</span><strong>${escapeHtml(result.email)}</strong></div>
            <div><span>Workspace</span><strong>${escapeHtml(result.workspace_name)}</strong></div>
            <div><span>Role</span><strong>${escapeHtml(result.role)}</strong></div>
            <div><span>Email verification</span><strong>${result.email_verified ? 'Verified' : 'Not verified'}</strong></div>
          </div>
          ${newAccount
            ? `<button class="btn btn-primary auth-submit" type="button" onclick="window.location.hash='#login'; AuthPage.renderLogin('Account created. Sign in with the password you just set.')">Sign in</button>`
            : `<button class="btn btn-primary auth-submit" type="button" onclick="AuthPage.continueToWorkspace(${result.workspace_id})">Open workspace</button>`}
        </div>
      </div>
    `);
  }

  static async continueToWorkspace(workspaceId) {
    try {
      const current = await ApiService.selectWorkspace(workspaceId);
      AppState.applyCurrent(current);
      AppState.workspaces = await ApiService.getWorkspaces();
      await App.enterApp();
    } catch (error) {
      AuthPage.renderWorkspaceChooser(AppState.workspaces, error.message || 'Unable to open the workspace.');
    }
  }

  static renderInvitationError(message) {
    AuthPage.showView('invitation-error', `
      <div class="auth-shell">
        <div class="auth-card">
          ${AuthPage.brandMark()}
          <div class="auth-heading">
            <h1>Invitation unavailable</h1>
            <p>${escapeHtml(message)}</p>
          </div>
          <button class="btn btn-primary auth-submit" type="button" onclick="window.location.hash='#login'; AuthPage.renderLogin()">Go to sign in</button>
        </div>
      </div>
    `);
  }

  static renderFatalError(message) {
    AuthPage.showView('error', `
      <div class="auth-shell">
        <div class="auth-card">
          ${AuthPage.brandMark()}
          <div class="auth-heading">
            <h1>Unable to start</h1>
            <p>${escapeHtml(message)}</p>
          </div>
          <button class="btn btn-primary auth-submit" type="button" onclick="window.location.reload()">Retry</button>
        </div>
      </div>
    `);
  }
}

window.AuthPage = AuthPage;
