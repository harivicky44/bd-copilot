// Workspace settings, personal profile, goals and honest integration status.
class SettingsPage {
  static currentSettings = null;
  static linkedInStatus = null;
  static linkedInCallbackHandled = null;
  static linkedInPublishingStatus = null;
  static linkedInPublishingProfile = null;
  static linkedInPublishingHistory = [];
  static linkedInPublishingBusy = false;
  static linkedInPublishingDraftKey = null;
  static linkedInPublishingProfileLoading = false;
  static linkedInPublishingDraft = { content: '', article_url: '', visibility: 'PUBLIC' };
  static linkedInPublishingUnknownOutcome = false;
  static linkedInPublishingLastResult = null;

  static async render(container, params = {}) {
    NovaCopilotComponent.setContext('settings');

    container.innerHTML = `
      <div style="padding: 40px; text-align: center; color: var(--text-muted);">
        <svg style="animation: spin 1s linear infinite;" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        <p style="margin-top: 10px; font-size: 13px;">Loading Workspace Settings...</p>
      </div>
    `;

    try {
      const data = await ApiService.getSettings();
      this.currentSettings = data;
      this.renderContent(container, data);
      this.handleLinkedInCallback(params);
    } catch (err) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load Settings</h3>
          <p style="font-size: 12px; margin-top: 6px;">${escapeHtml(err.message)}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="SettingsPage.render(App.workspaceContainer())">Retry</button>
        </div>
      `;
    }
  }

  static settingsCard({ icon, title, description, action, onclick }) {
    return `
      <div class="settings-card" ${onclick ? `onclick="${onclick}"` : ''}>
        <div class="settings-card-top">
          <div class="settings-card-icon">${icon}</div>
          <div class="settings-card-info">
            <h3>${escapeHtml(title)}</h3>
            <p>${escapeHtml(description)}</p>
          </div>
        </div>
        <div class="settings-card-action">
          <span>${escapeHtml(action)}</span>
          <span>→</span>
        </div>
      </div>
    `;
  }

  static renderContent(container, settings) {
    const canManageSettings = AppState.can('settings.manage');
    const canManagePipeline = AppState.can('settings.pipeline');
    const canImport = AppState.can('crm.import');
    const canExport = AppState.can('crm.export');
    const canUseAI = AppState.can('ai.use');
    const canManageAI = AppState.can('ai.providers.manage');

    const cards = [
      this.settingsCard({
        icon: '👤',
        title: 'Profile',
        description: 'Manage your own name, email, designation and timezone preferences.',
        action: 'Edit profile',
        onclick: 'SettingsPage.openProfileDrawer()',
      }),
      this.settingsCard({
        icon: '🔒',
        title: 'Password & Sessions',
        description: 'Change your password or sign out other active sessions. Security events are recorded server-side.',
        action: 'Manage security',
        onclick: 'SettingsPage.openSecurityDrawer()',
      }),
      this.settingsCard({
        icon: '✉️',
        title: 'Email & Verification',
        description: 'Check whether your email is verified, resend verification, or request a verified email change.',
        action: 'Manage email',
        onclick: 'SettingsPage.openEmailDrawer()',
      }),
      this.settingsCard({
        icon: '🎯',
        title: 'Business Goals',
        description: 'Review workspace revenue, call, pilot and reply targets. Progress comes from stored CRM records.',
        action: AppState.can('goals.manage') ? 'Configure goals' : 'View goals',
        onclick: 'SettingsPage.openGoalsDrawer()',
      }),
      this.settingsCard({
        icon: '👥',
        title: 'Team & Permissions',
        description: 'Invite members, change roles, review audit history and manage workspace access.',
        action: 'Open team management',
        onclick: "window.location.hash='#team'",
      }),
      this.settingsCard({
        icon: '🌍',
        title: 'Target Markets',
        description: 'Workspace market focus used for account research and BD planning.',
        action: canManageSettings ? 'Manage markets' : 'View markets',
        onclick: 'SettingsPage.openMarketsDrawer()',
      }),
      this.settingsCard({
        icon: '🎬',
        title: 'Service Portfolio',
        description: 'Services configured for this workspace. No service data is inferred or auto-generated.',
        action: 'View services',
        onclick: 'SettingsPage.openServicesDrawer()',
      }),
      this.settingsCard({
        icon: '📊',
        title: 'Pipeline Stages',
        description: 'Reference list of relationship stages used by the CRM pipeline.',
        action: 'View stages',
        onclick: 'SettingsPage.openStagesDrawer()',
      }),
      this.settingsCard({
        icon: '🤖',
        title: 'Nova AI Status',
        description: 'Template drafts plus optional Gemini, OpenAI or Claude provider mode when configured and verified.',
        action: 'View Nova status',
        onclick: 'SettingsPage.openNovaAIDrawer()',
      }),
      ...(canUseAI ? [this.settingsCard({
        icon: '🔐',
        title: 'AI Providers',
        description: canManageAI
          ? 'Configure encrypted workspace credentials, enabled models and spending limits.'
          : 'Review the AI providers and models enabled for this workspace.',
        action: canManageAI ? 'Manage providers' : 'View providers',
        onclick: 'SettingsPage.openAIProvidersDrawer()',
      })] : []),
      this.settingsCard({
        icon: '🔌',
        title: 'Integrations',
        description: 'Review the database, your own LinkedIn OIDC connection, and unconfigured services.',
        action: 'View connections',
        onclick: 'SettingsPage.openIntegrationsDrawer()',
      }),
      this.settingsCard({
        icon: '&#128227;',
        title: 'LinkedIn Publishing',
        description: 'Explicitly review and publish a text or article post to your own LinkedIn member account.',
        action: 'Open publisher',
        onclick: 'SettingsPage.openLinkedInPublishingDrawer()',
      }),
    ];

    if (canImport || canExport) {
      cards.push(this.settingsCard({
        icon: '📁',
        title: 'Data Import & Export',
        description: 'Import permitted CSV files or export workspace records within your role permissions.',
        action: 'Open data tools',
        onclick: 'SettingsPage.openImportExportDrawer()',
      }));
    }

    cards.push(this.settingsCard({
      icon: '🗂️',
      title: 'Data & Privacy',
      description: 'Download your account data, review workspace export history, or request a staged deletion.',
      action: 'Manage data',
      onclick: 'SettingsPage.openDataPrivacyDrawer()',
    }));

    if (AppState.can('crm.delete')) {
      cards.push(this.settingsCard({
        icon: '♻️',
        title: 'Archived Records',
        description: 'Review soft-deleted records and restore them deliberately. Archived history is retained.',
        action: 'Review archive',
        onclick: 'SettingsPage.openArchiveDrawer()',
      }));
    }

    container.innerHTML = `
      <div class="page-header-block">
        <h1 class="page-main-title">Workspace Settings</h1>
        <p class="page-subtitle">Configure your profile and workspace targets, and review the actual state of data connections.</p>
      </div>

      ${!canManageSettings
        ? `<div class="team-permission-note" style="margin-bottom: 18px;">
             Workspace-wide settings are managed by the Owner or Admin. You can edit your own profile and view shared goals.
           </div>`
        : ''}

      <div class="settings-cards-grid">
        ${cards.join('')}
      </div>
    `;
  }

  static openProfileDrawer() {
    const profile = (this.currentSettings && this.currentSettings.profile) || AppState.user || {};
    const timezones = [
      ['Europe/London', 'Europe / London (GMT)'],
      ['America/New_York', 'America / New York (EST)'],
      ['America/Los_Angeles', 'America / Los Angeles (PST)'],
      ['Asia/Kolkata', 'Asia / Kolkata (IST)'],
      ['Australia/Sydney', 'Australia / Sydney (AEST)'],
      ['UTC', 'UTC'],
    ];
    if (profile.timezone && !timezones.some(([value]) => value === profile.timezone)) {
      timezones.push([profile.timezone, profile.timezone]);
    }

    DrawerManager.open({
      title: 'User Profile & Preferences',
      contentHtml: `
        <form onsubmit="event.preventDefault(); SettingsPage.handleSaveProfile();">
          <div class="form-group">
            <label class="form-label">Full Name</label>
            <input type="text" id="prof-name" class="form-input" value="${escapeHtml(profile.name || '')}" required />
          </div>
          <div class="form-group">
            <label class="form-label">Email Address</label>
            <input type="email" id="prof-email" class="form-input" value="${escapeHtml(profile.email || '')}" disabled />
            <p style="font-size: 10px; color: var(--text-muted); margin-top: 4px;">Email changes require verification. Use Email &amp; Verification in Settings.</p>
          </div>
          <div class="form-group">
            <label class="form-label">Designation</label>
            <input type="text" id="prof-desig" class="form-input" value="${escapeHtml(profile.designation || '')}" />
          </div>
          <div class="form-group">
            <label class="form-label">Timezone</label>
            <select id="prof-tz" class="form-select">
              ${timezones.map(([value, label]) => `<option value="${escapeHtml(value)}" ${profile.timezone === value ? 'selected' : ''}>${escapeHtml(label)}</option>`).join('')}
            </select>
          </div>
          <div style="text-align: right; margin-top: 20px;">
            <button type="submit" class="btn btn-primary">Save Profile</button>
          </div>
        </form>
      `,
    });
  }

  static async handleSaveProfile() {
    const name = document.getElementById('prof-name').value.trim();
    const designation = document.getElementById('prof-desig').value.trim();
    const timezone = document.getElementById('prof-tz').value;

    try {
      const result = await ApiService.updateProfile({ name, designation, timezone });
      if (result && result.profile) {
        AppState.user = { ...AppState.user, ...result.profile };
        if (this.currentSettings) this.currentSettings.profile = result.profile;
      }
      HeaderComponent.updateUserAndWorkspace();
      DrawerManager.close();
      Toast.show('Profile updated.', 'success');
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }

  static openSecurityDrawer() {
    DrawerManager.open({
      title: 'Password & Session Security',
      contentHtml: `
        <div style="padding: 10px; background: #F8FAFC; border: 1px solid var(--border-color); border-radius: 8px; font-size: 11px; color: var(--text-muted); margin-bottom: 16px;">
          Changing your password signs out every session, including this one. You will need to sign in again with the new password. Passwords are hashed with Argon2id and never displayed.
        </div>
        <form id="security-password-form" onsubmit="event.preventDefault(); SettingsPage.handleChangePassword();">
          <div class="form-group">
            <label class="form-label" for="sec-current-password">Current password</label>
            <input id="sec-current-password" class="form-input" type="password" autocomplete="current-password" required />
          </div>
          <div class="form-group">
            <label class="form-label" for="sec-new-password">New password</label>
            <input id="sec-new-password" class="form-input" type="password" autocomplete="new-password" required />
          </div>
          <div class="form-group">
            <label class="form-label" for="sec-confirm-password">Confirm new password</label>
            <input id="sec-confirm-password" class="form-input" type="password" autocomplete="new-password" required />
          </div>
          <div id="security-password-error" style="display: none; margin: 8px 0; padding: 8px; border-left: 3px solid #B91C1C; background: #FEF2F2; font-size: 11px; color: #991B1B;"></div>
          <div style="display: flex; justify-content: space-between; gap: 10px; align-items: center; flex-wrap: wrap; margin-top: 16px;">
            <button type="button" class="btn btn-secondary" onclick="SettingsPage.revokeOtherSessions()">Sign out other sessions</button>
            <button type="submit" class="btn btn-primary">Change password</button>
          </div>
        </form>
        <div id="security-session-result" style="display: none; margin-top: 12px; padding: 9px; border-left: 3px solid #10B981; background: #ECFDF5; font-size: 11px; color: #065F46;"></div>
      `,
    });
  }

  static async handleChangePassword() {
    const currentPassword = document.getElementById('sec-current-password').value;
    const newPassword = document.getElementById('sec-new-password').value;
    const confirmPassword = document.getElementById('sec-confirm-password').value;
    const errorBox = document.getElementById('security-password-error');
    if (errorBox) {
      errorBox.style.display = 'none';
      errorBox.textContent = '';
    }
    if (!currentPassword) {
      SettingsPage.showSecurityError('Enter your current password.');
      return;
    }
    if (newPassword.length < 8) {
      SettingsPage.showSecurityError('The new password must be at least 8 characters long.');
      return;
    }
    if (newPassword !== confirmPassword) {
      SettingsPage.showSecurityError('The new password confirmation does not match.');
      return;
    }
    if (newPassword === currentPassword) {
      SettingsPage.showSecurityError('The new password must differ from the current password.');
      return;
    }
    try {
      await ApiService.changePassword(currentPassword, newPassword, confirmPassword);
      DrawerManager.close();
      ApiService.clearCsrfToken();
      AppState.resetAll();
      AppState.ready = false;
      AuthPage.renderLogin('Password changed. All sessions were signed out. Sign in again with the new password.');
    } catch (error) {
      SettingsPage.showSecurityError(error.message || 'Unable to change the password.');
    }
  }

  static showSecurityError(message) {
    const errorBox = document.getElementById('security-password-error');
    if (errorBox) {
      errorBox.textContent = message;
      errorBox.style.display = 'block';
    }
    Toast.show(message, 'error');
  }

  static async revokeOtherSessions() {
    const resultBox = document.getElementById('security-session-result');
    try {
      const result = await ApiService.revokeOtherSessions();
      if (resultBox) {
        resultBox.textContent = result.message || 'Other sessions signed out.';
        resultBox.style.display = 'block';
      }
      Toast.show(result.message || 'Other sessions signed out.', 'success');
    } catch (error) {
      SettingsPage.showSecurityError(error.message || 'Unable to sign out other sessions.');
    }
  }

  static openEmailDrawer() {
    const profile = (this.currentSettings && this.currentSettings.profile) || AppState.user || {};
    const verified = Boolean(profile.email_verified || profile.email_verified_at);
    const pending = profile.pending_email || '';
    const statusText = pending
      ? `Pending verification for <strong>${escapeHtml(pending)}</strong>. Your current email remains active until confirmed.`
      : (verified ? 'Your current email address is verified.' : 'Your current email address is not verified.');
    DrawerManager.open({
      title: 'Email & Verification',
      contentHtml: `
        <div style="padding: 12px; background: #F8FAFC; border: 1px solid var(--border-color); border-radius: 8px; font-size: 12px; line-height: 1.6;">
          <div><strong>Current email:</strong> ${escapeHtml(profile.email || '')}</div>
          <div style="margin-top: 6px; color: ${verified ? '#065F46' : '#92400E'};">${statusText}</div>
          ${pending ? `<div style="font-size: 11px; margin-top: 4px; color: var(--text-muted);">A confirmation link was queued for the pending address. Check its inbox.</div>` : ''}
        </div>
        ${!pending ? `<div style="display:flex; gap:8px; flex-wrap:wrap; margin-top: 14px;">
          <button type="button" class="btn btn-secondary" onclick="SettingsPage.requestEmailVerification()">Send verification email</button>
        </div>` : ''}
        <div class="auth-divider" style="margin:18px 0 12px;"><span>Change email address</span></div>
        <form onsubmit="event.preventDefault(); SettingsPage.handleRequestEmailChange();">
          <div class="form-group">
            <label class="form-label" for="email-change-new">New email address</label>
            <input id="email-change-new" class="form-input" type="email" autocomplete="email" required />
          </div>
          <div class="form-group">
            <label class="form-label" for="email-change-password">Current password</label>
            <input id="email-change-password" class="form-input" type="password" autocomplete="current-password" required />
          </div>
          <div id="email-change-error" style="display:none; margin:8px 0; padding:8px; border-left:3px solid #B91C1C; background:#FEF2F2; font-size:11px; color:#991B1B;"></div>
          <div style="display:flex; justify-content:flex-end; gap:8px;">
            <button type="submit" class="btn btn-primary">Send confirmation</button>
          </div>
        </form>
        <div id="email-change-result" style="display:none; margin-top:12px; padding:9px; border-left:3px solid #10B981; background:#ECFDF5; font-size:11px; color:#065F46;"></div>
      `,
    });
  }

  static showEmailError(message) {
    const box = document.getElementById('email-change-error');
    if (box) {
      box.textContent = message;
      box.style.display = 'block';
    }
    Toast.show(message, 'error');
  }

  static async requestEmailVerification() {
    try {
      const result = await ApiService.requestEmailVerification();
      Toast.show(result.message || 'Verification email queued.', 'success');
      await SettingsPage.render(App.workspaceContainer());
    } catch (error) {
      Toast.show(error.message || 'Unable to request email verification.', 'error');
    }
  }

  static async handleRequestEmailChange() {
    const newEmail = document.getElementById('email-change-new').value.trim();
    const currentPassword = document.getElementById('email-change-password').value;
    const errorBox = document.getElementById('email-change-error');
    const resultBox = document.getElementById('email-change-result');
    if (errorBox) {
      errorBox.style.display = 'none';
      errorBox.textContent = '';
    }
    if (!newEmail || !currentPassword) {
      SettingsPage.showEmailError('Enter the new email address and your current password.');
      return;
    }
    try {
      const result = await ApiService.requestEmailChange(newEmail, currentPassword);
      if (resultBox) {
        resultBox.textContent = result.message || 'Confirmation email queued.';
        resultBox.style.display = 'block';
      }
      Toast.show('Confirmation email queued for the new address.', 'success');
      await SettingsPage.render(App.workspaceContainer());
    } catch (error) {
      SettingsPage.showEmailError(error.message || 'Unable to request an email change.');
    }
  }

  static formatGoalValue(value, unit) {
    const currencies = ['USD', 'GBP', 'EUR', 'CAD', 'AUD', 'AED', 'INR', 'JPY', 'NZD', 'SGD'];
    if (value === null || value === undefined) return 'No data';
    if (currencies.includes(unit)) return formatDealValue(value, unit);
    if (unit === 'percent') return `${value}%`;
    return String(value);
  }

  static openGoalsDrawer() {
    const goals = (this.currentSettings && this.currentSettings.business_goals) || [];
    const canManage = AppState.can('goals.manage');
    DrawerManager.open({
      title: 'Business Goals',
      contentHtml: `
        <p style="font-size: 12px; color: var(--text-muted); margin-bottom: 16px;">
          Targets are workspace-wide. Actual progress is calculated from CRM records over each goal's own period; changing a target does not invent progress. Create goals, choose custom periods, assign owners or archive goals in <a href="#reports" onclick="DrawerManager.close()">Reports</a>.
        </p>
        ${goals.length === 0
          ? '<div class="team-empty-state" style="padding: 20px 8px;"><h3>No goals configured</h3><p>This workspace does not have active goals yet.</p></div>'
          : `<div style="display: flex; flex-direction: column; gap: 14px;">
              ${goals.map((goal) => `
                <div class="form-group" style="margin-bottom: 0;">
                  <label class="form-label" for="goal-target-${goal.id}">${escapeHtml(goal.title)} (${escapeHtml(goal.period || 'Period')})</label>
                  <input id="goal-target-${goal.id}" data-goal-id="${goal.id}" data-goal-original="${Number(goal.target_value || 0)}"
                         class="form-input" type="number" min="0.01" step="any"
                         value="${Number(goal.target_value || 0)}" ${canManage ? '' : 'disabled'} />
                  <p style="font-size: 11px; color: var(--text-subtle); margin-top: 4px;">
                    Calculated actual: ${escapeHtml(this.formatGoalValue(goal.actual_value, goal.unit))}
                    ${goal.progress_percentage === null || goal.progress_percentage === undefined ? '' : `(${Number(goal.progress_percentage).toFixed(1)}%)`}
                    · ${escapeHtml(goal.actual_source || 'Source not recorded')}
                  </p>
                  <p style="font-size: 10px; color: var(--text-subtle); margin-top: 2px;">
                    ${goal.current_value ? `Legacy/manual value retained: ${escapeHtml(this.formatGoalValue(goal.current_value, goal.unit))} (not used as progress)` : 'No legacy manual value.'}
                  </p>
                </div>
              `).join('')}
            </div>`}
        ${canManage && goals.length
          ? `<div style="text-align: right; margin-top: 18px;">
              <button class="btn btn-primary" type="button" onclick="SettingsPage.handleSaveGoals()">Save Goals</button>
            </div>`
          : ''}
      `,
    });
  }

  static async handleSaveGoals() {
    if (!AppState.can('goals.manage')) {
      Toast.show('Your role cannot change workspace goals.', 'error');
      return;
    }
    const inputs = Array.from(document.querySelectorAll('[data-goal-id]'));
    try {
      for (const input of inputs) {
        const original = Number(input.dataset.goalOriginal || 0);
        const value = Number(input.value);
        if (!Number.isFinite(value) || value <= 0) {
          throw new Error('Goal targets must be greater than zero.');
        }
        if (value !== original) {
          const goal = (SettingsPage.currentSettings.business_goals || []).find(
            (item) => item.id === parseInt(input.dataset.goalId, 10)
          );
          await ApiService.updateGoal(parseInt(input.dataset.goalId, 10), {
            target_value: value,
            ...expectedVersion(goal),
          });
        }
      }
      DrawerManager.close();
      Toast.show('Business goals updated.', 'success');
      await SettingsPage.render(App.workspaceContainer());
    } catch (error) {
      if (!showVersionConflict(error, () => SettingsPage.render(App.workspaceContainer()))) {
        Toast.show(error.message || 'Unable to update goals.', 'error');
      }
    }
  }

  static openMarketsDrawer() {
    const markets = (this.currentSettings && this.currentSettings.target_markets) || [];
    const canManage = AppState.can('settings.manage');
    DrawerManager.open({
      title: 'Target Markets & Regions',
      contentHtml: `
        <p style="font-size: 12px; color: var(--text-muted); margin-bottom: 14px;">
          Market focus configured for this workspace.
        </p>
        ${canManage
          ? `<div class="form-group">
              <label class="form-label" for="market-input">Markets (comma separated)</label>
              <input id="market-input" class="form-input" type="text" value="${escapeHtml(markets.join(', '))}" />
            </div>
            <div style="text-align: right;">
              <button class="btn btn-primary" type="button" onclick="SettingsPage.handleSaveMarkets()">Save Markets</button>
            </div>`
          : `<div class="market-tags-grid">
              ${markets.length ? markets.map((market) => `<div class="market-tag-item">${escapeHtml(market)}</div>`).join('') : '<p class="team-muted-paragraph">No target markets configured.</p>'}
            </div>`}
      `,
    });
  }

  static async handleSaveMarkets() {
    if (!AppState.can('settings.manage')) {
      Toast.show('Your role cannot change workspace settings.', 'error');
      return;
    }
    const raw = document.getElementById('market-input').value;
    const markets = raw.split(',').map((item) => item.trim()).filter(Boolean);
    try {
      await ApiService.updateSetting('target_markets', markets);
      if (this.currentSettings) this.currentSettings.target_markets = markets;
      DrawerManager.close();
      Toast.show('Target markets updated.', 'success');
    } catch (error) {
      Toast.show(error.message || 'Unable to update target markets.', 'error');
    }
  }

  static openServicesDrawer() {
    const services = (this.currentSettings && this.currentSettings.service_portfolio) || [];
    const names = services.map((service) => {
      if (typeof service === 'string') return service;
      return service.name || service.title || service.service || '';
    }).filter(Boolean);

    DrawerManager.open({
      title: 'Service Portfolio',
      contentHtml: `
        ${names.length === 0
          ? '<div class="team-empty-state" style="padding: 20px 8px;"><h3>No service portfolio configured</h3><p>No services have been stored in workspace settings. This screen does not invent offerings.</p></div>'
          : `<div class="service-checklist">
              ${names.map((name) => `
                <div class="service-check-row">
                  <strong>${escapeHtml(name)}</strong>
                  <span class="badge badge-active">Configured</span>
                </div>
              `).join('')}
            </div>`}
        <p class="team-muted-paragraph" style="margin-top: 14px;">Editing the service portfolio is not implemented in this slice.</p>
      `,
    });
  }

  static openStagesDrawer() {
    const configured = (this.currentSettings && this.currentSettings.pipeline_stages) || [];
    const systemVocabulary = ['Connected', 'In Conversation', 'Follow-up', 'Prospects', 'Future Prospects', 'Connection Pending', 'DND', 'No Benefit'];
    const stages = configured.length
      ? configured.map((stage) => (typeof stage === 'string' ? stage : stage.label || stage.name || stage.key || '')).filter(Boolean)
      : [];

    DrawerManager.open({
      title: 'CRM Pipeline Stages',
      contentHtml: `
        ${stages.length
          ? `<div style="display: flex; flex-direction: column; gap: 8px;">
              ${stages.map((stage, index) => `
                <div class="action-item-row" style="background: #FFFFFF;">
                  <span>${index + 1}. ${escapeHtml(stage)}</span>
                  <span class="badge badge-${escapeHtml(String(stage).toLowerCase().replace(/[\s-]+/g, '_'))}">${escapeHtml(stage)}</span>
                </div>
              `).join('')}
            </div>
            <p class="team-muted-paragraph" style="margin-top: 14px;">Stages are loaded from saved workspace settings.</p>`
          : `<div class="team-empty-state" style="padding: 18px 8px;">
              <h3>No saved pipeline configuration</h3>
              <p>This workspace has not stored a pipeline-stage configuration. The allowed CRM stage vocabulary is listed below; it is not presented as a saved custom pipeline.</p>
            </div>
            <div class="market-tags-grid" style="margin-top: 12px;">
              ${systemVocabulary.map((stage) => `<div class="market-tag-item">${escapeHtml(stage)}</div>`).join('')}
            </div>`}
      `,
    });
  }

  static aiProviderState = null;
  static aiEvaluationState = null;

  static aiProviderStatusMeta(status) {
    return {
      not_configured: { label: 'Not configured', color: '#475569', background: '#F1F5F9' },
      disabled: { label: 'Configured · disabled', color: '#92400E', background: '#FFFBEB' },
      configured_unverified: { label: 'Configured · unverified', color: '#1D4ED8', background: '#EFF6FF' },
      verification_failed: { label: 'Verification failed', color: '#B91C1C', background: '#FEF2F2' },
      connected: { label: 'Connected', color: '#047857', background: '#ECFDF5' },
    }[status] || { label: status || 'Unknown', color: '#475569', background: '#F1F5F9' };
  }

  static aiVerificationLabel(provider) {
    if (!provider || !provider.configured) return 'not configured';
    if (provider.verification_status === 'connected') return 'connected';
    if (provider.verification_status === 'failed') return 'failed';
    return 'not verified';
  }

  static aiProviderPrivacyText(providerKey) {
    if (providerKey === 'gemini') {
      return "Free-tier Gemini content must not be used for confidential CRM context. CRM context approval requires a paid-tier/data-policy attestation that the application cannot independently verify.";
    }
    if (providerKey === 'openai') {
      return "OpenAI store=false avoids application-state storage but is not a zero-retention guarantee; abuse-monitoring logs may be retained. Do not treat it as an invoice or contractual assurance.";
    }
    if (providerKey === 'anthropic') {
      return "Anthropic retention depends on the organisation agreement. Claude Fable 5.2 requires 30-day retention; do not assume zero retention for any Claude model.";
    }
    return "Review the provider data-handling and retention terms before approving CRM context.";
  }

  static aiContextStatusMeta(status) {    return {
      active: { label: 'Approved · active', color: '#047857', background: '#ECFDF5' },
      approved: { label: 'Approved · blocked', color: '#92400E', background: '#FFFBEB' },
      blocked: { label: 'Approval blocked', color: '#B45309', background: '#FFFBEB' },
      disabled: { label: 'CRM context disabled', color: '#475569', background: '#F1F5F9' },
      revoked: { label: 'Approval revoked', color: '#B91C1C', background: '#FEF2F2' },
      expired: { label: 'Approval expired', color: '#B91C1C', background: '#FEF2F2' },
      policy_version_mismatch: { label: 'Policy needs review', color: '#B45309', background: '#FFFBEB' },
    }[status] || { label: 'CRM context not approved', color: '#475569', background: '#F1F5F9' };
  }

  static async verifyAIProvider(providerKey) {
    const select = document.getElementById(`ai-verify-model-${providerKey}`);
    const model = select ? select.value : null;
    const provider = (SettingsPage.aiProviderState?.providers || []).find(
      (item) => item.provider_key === providerKey
    );
    const displayName = provider?.display_name || providerKey;
    const button = document.querySelector(`button[onclick="SettingsPage.verifyAIProvider('${providerKey}')"]`);
    if (button) {
      button.disabled = true;
      button.textContent = 'Verifying...';
    }
    try {
      const result = await ApiService.verifyAIProvider(providerKey, model);
      Toast.show(result.message || `${displayName} connection verified.`, 'success');
      await SettingsPage.loadAIProviders();
    } catch (error) {
      Toast.show(error.message || `${displayName} verification failed.`, 'error');
      await SettingsPage.loadAIProviders();
    }
  }

  static async openAIProvidersDrawer() {
    if (!AppState.can('ai.use')) {
      Toast.show('Your role does not have AI provider access.', 'error');
      return;
    }
    DrawerManager.open({
      title: 'AI Providers',
      contentHtml: `
        <div id="ai-providers-body">
          <p style="font-size: 12px; color: var(--text-muted);">Loading provider configuration...</p>
        </div>
      `,
    });
    await SettingsPage.loadAIProviders();
  }

  static async loadAIProviders() {
    const box = document.getElementById('ai-providers-body');
    if (!box) return;
    box.innerHTML = '<p style="font-size: 12px; color: var(--text-muted);">Loading provider configuration...</p>';
    try {
      const data = await ApiService.getAIProviders();
      let usage = null;
      let evaluations = null;
      if (AppState.can('ai.providers.manage')) {
        try {
          usage = await ApiService.getAIUsage();
        } catch (error) {
          usage = { error: error.message || 'Usage summary unavailable.' };
        }
      }
      try {
        evaluations = await ApiService.getAIEvaluations();
      } catch (error) {
        evaluations = { error: error.message || 'Evaluation status unavailable.' };
      }
      SettingsPage.aiProviderState = data;
      SettingsPage.aiEvaluationState = evaluations;
      SettingsPage.renderAIProviders(data, usage, evaluations);
    } catch (error) {
      box.innerHTML = `<p style="font-size: 12px; color: #DC2626;">${escapeHtml(error.message || 'Unable to load AI providers.')}</p>`;
    }
  }

  static renderAIProviders(data, usage, evaluations = null) {
    const box = document.getElementById('ai-providers-body');
    if (!box) return;
    const canManage = AppState.can('ai.providers.manage');
    const encryption = data.encryption || {};
    const versions = encryption.key_versions_in_use || [];
    const needsRotation = versions.some((item) => item.version !== encryption.active_key_version);
    const encryptionBanner = encryption.configured
      ? `<div style="padding: 10px 12px; background: #ECFDF5; border-left: 4px solid #10B981; font-size: 11px; color: #065F46; margin-bottom: 12px;">
          Credentials are encrypted at rest with authenticated encryption. Active key version ${escapeHtml(String(encryption.active_key_version || ''))}.
          ${versions.length ? `Stored key versions: ${versions.map((item) => `v${escapeHtml(String(item.version))} (${Number(item.credential_count || 0)})`).join(', ')}.` : 'No credentials are stored yet.'}
          ${needsRotation && canManage ? `<div style="margin-top: 7px;"><button class="btn btn-secondary btn-sm" type="button" onclick="SettingsPage.reencryptAICredentials()">Re-encrypt credentials with active key</button></div>` : ''}
        </div>`
      : `<div style="padding: 10px 12px; background: #FFFBEB; border-left: 4px solid #F59E0B; font-size: 11px; color: #92400E; margin-bottom: 12px;">
          ${escapeHtml(encryption.message || 'Credential encryption is not configured on this server.')}
          Provider credentials cannot be saved until the server key ring is configured.
        </div>`;

    const providerCards = (data.providers || []).map((provider) => (
      SettingsPage.renderAIProviderCard(provider, canManage, encryption.configured)
    )).join('');

    box.innerHTML = `
      ${encryptionBanner}
      <p style="font-size: 11px; color: var(--text-muted); line-height: 1.6; margin-bottom: 14px;">
        ${escapeHtml(data.notice || '')}
      </p>
      <div style="display: flex; flex-direction: column; gap: 12px;">${providerCards}</div>
      ${canManage ? SettingsPage.renderAIUsagePanel(usage) : ''}
      ${SettingsPage.renderAIEvaluationPanel(evaluations, canManage)}
    `;
  }

  static renderAIProviderCard(provider, canManage, encryptionConfigured) {
    const status = SettingsPage.aiProviderStatusMeta(provider.status);
    const models = provider.available_models || [];
    const allowed = new Set(provider.allowed_models || []);
    const visibleModels = canManage
      ? models
      : models.filter((model) => allowed.has(model.model_id));
    const modelRows = visibleModels.map((model, index) => {
      const inputId = `ai-model-${provider.provider_key}-${index}`;
      const capabilityText = [
        `${Number(model.max_context_tokens || 0).toLocaleString()} context`,
        `${Number(model.max_output_tokens || 0).toLocaleString()} output`,
        model.supports_streaming ? 'streaming' : null,
        model.supports_tools ? 'tools' : null,
        model.supports_json_schema ? 'JSON schema' : null,
        model.supports_reasoning ? 'reasoning' : null,
        model.supports_vision ? 'vision' : null,
      ].filter(Boolean).map((item) => escapeHtml(item)).join(' · ');
      return `
        <label for="${inputId}" style="display: flex; gap: 8px; align-items: flex-start; padding: 8px 0; border-top: 1px solid var(--border-light); cursor: ${canManage ? 'pointer' : 'default'};">
          ${canManage
            ? `<input id="${inputId}" type="checkbox" data-ai-provider="${escapeHtml(provider.provider_key)}" value="${escapeHtml(model.model_id)}" ${allowed.has(model.model_id) ? 'checked' : ''} style="margin-top: 3px;" />`
            : `<span style="font-size: 10px; color: ${allowed.has(model.model_id) ? '#047857' : '#94A3B8'}; margin-top: 3px;">${allowed.has(model.model_id) ? '●' : '○'}</span>`}
          <span style="display: flex; flex-direction: column; gap: 2px;">
            <span style="font-size: 12px; font-weight: 600;">${escapeHtml(model.display_name)}${model.is_preview ? ' <span style="font-size: 9px; font-weight: 500; color: #92400E;">preview</span>' : ''}</span>
            <span style="font-size: 10px; color: var(--text-muted);">${escapeHtml(model.description || '')}</span>
            <span style="font-size: 9px; color: var(--text-subtle);">${capabilityText}</span>
          </span>
        </label>
      `;
    }).join('');

    const canVerify = Boolean(
      provider.verification_available
      && provider.configured
      && (provider.allowed_models || []).length
      && encryptionConfigured
    );
    const verificationModels = (provider.available_models || [])
      .filter((model) => allowed.has(model.model_id))
      .map((model) => `<option value="${escapeHtml(model.model_id)}" ${provider.verification_model === model.model_id || (!provider.verification_model && provider.recommended_default_model === model.model_id) ? 'selected' : ''}>${escapeHtml(model.display_name)}</option>`)
      .join('');
    const crmContext = provider.crm_context || {};
    const contextStatus = SettingsPage.aiContextStatusMeta(crmContext.status);
    const contextModelOptions = (provider.allowed_models || []).map((modelId) => {
      const descriptor = (provider.available_models || []).find((model) => model.model_id === modelId);
      const label = descriptor ? descriptor.display_name : modelId;
      const checked = (crmContext.approved_models || []).includes(modelId) ? 'checked' : '';
      return `<label style="display: flex; align-items: center; gap: 6px; font-size: 11px;">
        <input type="checkbox" data-ai-context-model="${escapeHtml(provider.provider_key)}" value="${escapeHtml(modelId)}" ${checked} />
        ${escapeHtml(label)}
      </label>`;
    }).join('');
    const contextPolicy = canManage
      ? `
        <div style="margin-top: 14px; padding: 12px; background: #F8FAFC; border: 1px solid var(--border-light); border-radius: 6px;">
          <div style="display: flex; justify-content: space-between; gap: 8px; align-items: flex-start;">
            <div>
              <div style="font-size: 11px; font-weight: 700;">CRM context approval (Owner/Admin)</div>
              <div style="font-size: 10px; color: var(--text-muted); margin-top: 2px;">Policy ${escapeHtml(crmContext.policy_version || 'unavailable')} · ${escapeHtml(crmContext.policy_title || '')}</div>
            </div>
            <span style="font-size: 9px; font-weight: 700; padding: 4px 7px; border-radius: 999px; color: ${contextStatus.color}; background: ${contextStatus.background}; white-space: nowrap;">${escapeHtml(contextStatus.label)}</span>
          </div>
          <p style="font-size: 10px; color: var(--text-muted); line-height: 1.45; margin-top: 7px;">
            Provider credentials and verification do not authorize CRM transmission. Approve only models below after reviewing the provider's data-handling and retention terms.
          </p>
          ${crmContext.blocked_reason ? `<p style="font-size: 10px; color: #B45309; margin-top: 5px;">${escapeHtml(crmContext.blocked_reason)}</p>` : ''}
          ${crmContext.approved_at ? `<p style="font-size: 10px; color: var(--text-muted); margin-top: 5px;">Approved ${escapeHtml(formatDateTime(crmContext.approved_at))}${crmContext.expires_at ? ` · expires ${escapeHtml(formatDateTime(crmContext.expires_at))}` : ''}.</p>` : ''}
          <div style="display: flex; flex-direction: column; gap: 5px; margin-top: 8px;">
            <div style="font-size: 10px; font-weight: 700; color: var(--text-subtle); text-transform: uppercase;">Approved models</div>
            ${contextModelOptions || '<p style="font-size: 10px; color: var(--text-muted);">Enable at least one workspace model first.</p>'}
          </div>
          <label style="display: flex; gap: 6px; align-items: flex-start; font-size: 10px; margin-top: 9px;">
            <input id="ai-context-terms-${escapeHtml(provider.provider_key)}" type="checkbox" ${crmContext.terms_acknowledged ? 'checked' : ''} />
            I confirm this workspace permits the selected minimized CRM fields to be sent to this provider under its applicable terms.
          </label>
          <label style="display: flex; gap: 6px; align-items: flex-start; font-size: 10px; margin-top: 6px;">
            <input id="ai-context-retention-${escapeHtml(provider.provider_key)}" type="checkbox" ${crmContext.retention_acknowledged ? 'checked' : ''} />
            I acknowledge that provider retention and abuse-monitoring controls apply and zero data retention must not be assumed.
          </label>
          ${crmContext.requires_paid_tier ? `<label style="display: flex; gap: 6px; align-items: flex-start; font-size: 10px; margin-top: 6px;">
            <input id="ai-context-paid-${escapeHtml(provider.provider_key)}" type="checkbox" ${crmContext.paid_tier_acknowledged ? 'checked' : ''} />
            I attest that this workspace has reviewed and approved a paid-tier/data policy for Gemini. The application cannot verify the provider billing tier.
          </label>` : ''}
          ${crmContext.requires_model_retention && (provider.allowed_models || []).some((model) => model.includes('fable-5-2')) ? `<label style="display: flex; gap: 6px; align-items: flex-start; font-size: 10px; margin-top: 6px;">
            <input id="ai-context-model-retention-${escapeHtml(provider.provider_key)}" type="checkbox" ${crmContext.model_retention_acknowledged ? 'checked' : ''} />
            I acknowledge that Claude Fable 5.2 requires 30-day data retention under current Anthropic policy.
          </label>` : ''}
          <div style="display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px;">
            <button class="btn btn-primary btn-sm" type="button" onclick="SettingsPage.saveAIContextPolicy('${escapeHtml(provider.provider_key)}')">Approve CRM context</button>
            ${crmContext.approved ? `<button class="btn btn-secondary btn-sm" type="button" onclick="SettingsPage.revokeAIContextPolicy('${escapeHtml(provider.provider_key)}')">Revoke approval</button>` : ''}
          </div>
        </div>
      `
      : `
        <div style="margin-top: 10px; padding: 9px 10px; background: #F8FAFC; border-radius: 6px; font-size: 10px; color: var(--text-muted);">
          CRM context: <strong>${escapeHtml(contextStatus.label)}</strong>.
          ${crmContext.approved_models?.length ? `Approved models: ${escapeHtml(crmContext.approved_models.join(', '))}.` : 'No approved models.'}
          Provider credentials and CRM-context approval are managed by the Owner or Admin.
        </div>
      `;
    const management = canManage
      ? `
        <div style="display: flex; flex-direction: column; gap: 8px; margin-top: 12px; padding-top: 12px; border-top: 1px dashed var(--border-light);">
          <div class="form-group" style="margin: 0;">
            <label class="form-label" for="ai-key-${escapeHtml(provider.provider_key)}">${provider.configured ? 'Replace API credential' : 'API credential'}</label>
            <input id="ai-key-${escapeHtml(provider.provider_key)}" class="form-input" type="password" autocomplete="new-password"
              placeholder="${provider.configured ? 'Enter a new key to replace the stored credential' : escapeHtml(provider.credential_format_hint || 'Paste provider API key')}"
              ${encryptionConfigured ? '' : 'disabled'} />
            <p style="font-size: 10px; color: var(--text-muted); margin-top: 4px;">The credential is sent only to this server and is never displayed again.</p>
          </div>
          ${provider.provider_key === 'anthropic' ? `<div class="form-group" style="margin: 0;">
            <label class="form-label" for="ai-workspace-id-${escapeHtml(provider.provider_key)}">Anthropic workspace ID (optional)</label>
            <input id="ai-workspace-id-${escapeHtml(provider.provider_key)}" class="form-input" type="text" maxlength="120" value="${escapeHtml(provider.provider_workspace_id || '')}" placeholder="Required only when the API key acts across Anthropic workspaces" />
          </div>` : ''}
          <label style="display: flex; align-items: center; gap: 6px; font-size: 11px;">
            <input id="ai-enabled-${escapeHtml(provider.provider_key)}" type="checkbox" ${provider.enabled ? 'checked' : ''} />
            Enable this provider for workspace members
          </label>
          <div class="form-group" style="margin: 0; max-width: 320px;">
            <label class="form-label" for="ai-verify-model-${escapeHtml(provider.provider_key)}">Verification model</label>
            <select id="ai-verify-model-${escapeHtml(provider.provider_key)}" class="form-select" ${canVerify ? '' : 'disabled'}>
              ${verificationModels || '<option value="">No approved model</option>'}
            </select>
            <p style="font-size: 10px; color: var(--text-muted); margin-top: 4px;">Recommended stable default: ${escapeHtml(provider.recommended_default_model || 'none')}</p>
          </div>
          <div style="display: flex; gap: 8px; flex-wrap: wrap; align-items: center;">
            <button class="btn btn-primary btn-sm" type="button" ${encryptionConfigured ? '' : 'disabled'} onclick="SettingsPage.saveAIProvider('${escapeHtml(provider.provider_key)}')">Save provider</button>
            ${provider.configured ? `<button class="btn btn-secondary btn-sm" type="button" onclick="SettingsPage.confirmRemoveAIProviderCredential('${escapeHtml(provider.provider_key)}')">Remove credential</button>` : ''}
            <button class="btn btn-secondary btn-sm" type="button" ${canVerify ? '' : 'disabled'} title="${escapeHtml(provider.verification_note || 'Verification unavailable.')}" onclick="SettingsPage.verifyAIProvider('${escapeHtml(provider.provider_key)}')">Verify connection</button>
          </div>
          <p style="font-size: 10px; color: var(--text-muted);">${escapeHtml(provider.verification_note || '')}</p>
          ${provider.verification_checked_at ? `<p style="font-size: 10px; color: var(--text-muted);">Last checked ${escapeHtml(formatDateTime(provider.verification_checked_at))}${provider.verification_model ? ` with ${escapeHtml(provider.verification_model)}` : ''}.</p>` : ''}
          ${provider.verification_error_message ? `<p style="font-size: 10px; color: #B91C1C;">${escapeHtml(provider.verification_error_message)}</p>` : ''}
          ${contextPolicy}
        </div>
      `
      : `
        <p style="font-size: 10px; color: var(--text-muted); margin-top: 10px;">
          ${provider.can_use ? 'Workspace members can use the enabled models shown above.' : 'AI access is not available for your role.'}
          Provider credentials are managed by the Owner or Admin.
        </p>
        ${contextPolicy}
      `;

    return `
      <div class="card" style="margin: 0;">
        <div class="card-header" style="display: flex; justify-content: space-between; gap: 10px; align-items: flex-start;">
          <div>
            <h3 class="card-title" style="margin-bottom: 3px;">${escapeHtml(provider.display_name)}</h3>
            <p style="font-size: 10px; color: var(--text-muted);">${escapeHtml(provider.description || '')}</p>
          </div>
          <span style="font-size: 9px; font-weight: 700; padding: 4px 7px; border-radius: 999px; color: ${status.color}; background: ${status.background}; white-space: nowrap;">${escapeHtml(status.label)}</span>
        </div>
        <div class="card-body" style="padding-top: 10px;">
          <p style="font-size: 10px; color: #92400E; line-height: 1.45; margin-bottom: 8px;">${escapeHtml(SettingsPage.aiProviderPrivacyText(provider.provider_key))}</p>
          <div style="display: flex; gap: 16px; flex-wrap: wrap; font-size: 10px; color: var(--text-muted); margin-bottom: 8px;">
            <span>Credential: <strong>${provider.configured ? 'stored encrypted' : 'not configured'}</strong></span>
            <span>Workspace use: <strong>${provider.enabled ? 'enabled' : 'disabled'}</strong></span>
            <span>Permissions: <strong>${provider.can_manage ? 'Owner/Admin management' : 'Member use only'}</strong></span>
            <span>Generation: <strong>${provider.generation_available ? 'available' : 'not implemented'}</strong></span>
            <span>Verification: <strong>${escapeHtml(SettingsPage.aiVerificationLabel(provider))}</strong></span>
            ${provider.verification_checked_at ? `<span>Checked: ${escapeHtml(formatDateTime(provider.verification_checked_at))}</span>` : ''}
            ${provider.verification_request_id ? `<span>Request: <strong>${escapeHtml(provider.verification_request_id)}</strong></span>` : ''}
            ${provider.credential_updated_at ? `<span>Updated: ${escapeHtml(formatDateTime(provider.credential_updated_at))}</span>` : ''}
          </div>
          <div style="font-size: 10px; font-weight: 700; color: var(--text-subtle); text-transform: uppercase; letter-spacing: 0.04em; margin-top: 8px;">Models</div>
          ${modelRows || '<p style="font-size: 11px; color: var(--text-muted);">No models in this catalog.</p>'}
          ${management}
        </div>
      </div>
    `;
  }

  static renderAIUsagePanel(usage) {
    if (!usage || usage.error) {
      return `<div class="card" style="margin-top: 12px;"><div class="card-body"><p style="font-size: 11px; color: #DC2626;">${escapeHtml(usage && usage.error ? usage.error : 'Usage summary unavailable.')}</p></div></div>`;
    }
    const totals = usage.totals || {};
    const policy = usage.spending_policy || {};
    const budget = usage.budget || {};
    const alerts = usage.alerts || [];
    const money = (value) => (
      value === null || value === undefined
        ? 'No estimate'
        : `$${Number(value).toFixed(4)}`
    );
    const number = (value) => Number(value || 0).toLocaleString();
    const rows = (items, labelHeading) => (items || []).map((item) => `
      <tr>
        <td>${escapeHtml(item.label || item.key)}</td>
        <td style="text-align: right;">${number(item.request_count)}</td>
        <td style="text-align: right;">${number(item.total_tokens)}</td>
        <td style="text-align: right;">${money(item.estimated_cost_usd)}</td>
      </tr>
    `).join('') || `<tr><td colspan="4" style="text-align: center; color: var(--text-muted);">No ${escapeHtml(labelHeading)} usage recorded in this period.</td></tr>`;
    const providerLimitInputs = ['gemini', 'openai', 'anthropic'].map((key) => `
      <label style="display: flex; flex-direction: column; gap: 3px; font-size: 10px; color: var(--text-muted);">
        ${escapeHtml(key)} limit (USD)
        <input id="ai-provider-limit-${escapeHtml(key)}" class="form-input" type="number" min="0" step="0.01" value="${policy.provider_limits_usd && policy.provider_limits_usd[key] !== undefined ? escapeHtml(String(policy.provider_limits_usd[key])) : ''}" placeholder="No limit" />
      </label>
    `).join('');
    const alertRows = alerts.length
      ? alerts.map((alert) => `<div style="padding: 7px 9px; background: #FFFBEB; border-left: 3px solid #F59E0B; font-size: 10px; color: #92400E; margin-top: 5px;">${escapeHtml(alert.threshold_percent)}% threshold crossed for ${escapeHtml(alert.scope)} ${escapeHtml(alert.scope_key || 'cost')} at ${escapeHtml(formatDateTime(alert.triggered_at))}.</div>`).join('')
      : '<p style="font-size: 10px; color: var(--text-muted);">No usage threshold has been crossed in this period.</p>';
    const enforced = policy.enforced === true;
    return `
      <div class="card" style="margin-top: 12px;">
        <div class="card-header" style="display: flex; justify-content: space-between; gap: 10px;">
          <h3 class="card-title">AI Usage and Budget This Month</h3>
          <span class="badge ${enforced ? 'badge-active' : 'badge-no_benefit'}" style="font-size: 9px;">${enforced ? 'Enforced' : 'Not configured'}</span>
        </div>
        <div class="card-body" style="display: flex; flex-direction: column; gap: 10px;">
          <div style="display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px;">
            <div style="padding: 9px; background: #F8FAFC; border-radius: 6px;"><div style="font-size: 10px; color: var(--text-muted);">Requests</div><strong>${number(totals.request_count)}</strong></div>
            <div style="padding: 9px; background: #F8FAFC; border-radius: 6px;"><div style="font-size: 10px; color: var(--text-muted);">Reported tokens</div><strong>${number(totals.total_tokens)}</strong></div>
            <div style="padding: 9px; background: #F8FAFC; border-radius: 6px;"><div style="font-size: 10px; color: var(--text-muted);">Estimated cost</div><strong>${money(budget.used_estimated_usd)}</strong></div>
            <div style="padding: 9px; background: #F8FAFC; border-radius: 6px;"><div style="font-size: 10px; color: var(--text-muted);">Remaining estimate</div><strong>${money(budget.remaining_estimated_usd)}</strong></div>
            <div style="padding: 9px; background: #FFFBEB; border-radius: 6px;"><div style="font-size: 10px; color: var(--text-muted);">Reserved pending</div><strong>${money(budget.reserved_estimated_usd)}</strong></div>
            <div style="padding: 9px; background: #FEF2F2; border-radius: 6px;"><div style="font-size: 10px; color: var(--text-muted);">Uncertain exposure</div><strong>${money(totals.uncertain_estimated_cost_usd)}</strong></div>
          </div>
          <div style="font-size: 10px; color: var(--text-muted);">
            Input: ${number(totals.input_tokens)} &middot; Output: ${number(totals.output_tokens)} &middot; Cache read: ${number(totals.cached_input_tokens)} &middot; Cache write: ${number(totals.cache_creation_input_tokens)} &middot; Reasoning: ${number(totals.reasoning_tokens)}
          </div>
          <div style="font-size: 10px; color: var(--text-muted);">
            Successful: ${number(totals.successful_request_count)} &middot; Failed: ${number(totals.failed_request_count)} &middot; Cancelled: ${number(totals.cancelled_request_count)} &middot; Uncertain: ${number(totals.uncertain_request_count)} &middot; Verification: ${number(totals.verification_request_count)}
          </div>
          <div style="font-size: 10px; color: var(--text-muted);">
            CRM records referenced: ${number(totals.crm_record_count)} &middot; Tool calls: ${number(totals.tool_call_count)} &middot; Reserved/uncertain tokens: ${number(totals.reserved_or_uncertain_tokens)}
          </div>
          <div>
            <div style="font-size: 10px; font-weight: 700; color: var(--text-subtle); text-transform: uppercase;">Usage alerts</div>
            ${alertRows}
          </div>
          <div style="padding: 10px; background: #F8FAFC; border: 1px solid var(--border-light); border-radius: 6px;">
            <div style="font-size: 11px; font-weight: 700; margin-bottom: 7px;">Workspace budgets and warnings (Owner/Admin)</div>
            <div style="display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px;">
              <label style="display: flex; flex-direction: column; gap: 3px; font-size: 10px; color: var(--text-muted);">Monthly spending limit (USD)<input id="ai-usage-monthly-limit" class="form-input" type="number" min="0" step="0.01" value="${policy.monthly_spending_limit_usd === null || policy.monthly_spending_limit_usd === undefined ? '' : escapeHtml(String(policy.monthly_spending_limit_usd))}" placeholder="No limit" /></label>
              <label style="display: flex; flex-direction: column; gap: 3px; font-size: 10px; color: var(--text-muted);">Daily spending limit (USD)<input id="ai-usage-daily-limit" class="form-input" type="number" min="0" step="0.01" value="${policy.daily_spending_limit_usd === null || policy.daily_spending_limit_usd === undefined ? '' : escapeHtml(String(policy.daily_spending_limit_usd))}" placeholder="No limit" /></label>
              <label style="display: flex; flex-direction: column; gap: 3px; font-size: 10px; color: var(--text-muted);">Per-user monthly limit (USD)<input id="ai-usage-user-limit" class="form-input" type="number" min="0" step="0.01" value="${policy.per_user_monthly_limit_usd === null || policy.per_user_monthly_limit_usd === undefined ? '' : escapeHtml(String(policy.per_user_monthly_limit_usd))}" placeholder="No limit" /></label>
              <label style="display: flex; flex-direction: column; gap: 3px; font-size: 10px; color: var(--text-muted);">Monthly token limit<input id="ai-usage-monthly-tokens" class="form-input" type="number" min="1" step="1" value="${policy.monthly_token_limit === null || policy.monthly_token_limit === undefined ? '' : escapeHtml(String(policy.monthly_token_limit))}" placeholder="No limit" /></label>
              <label style="display: flex; flex-direction: column; gap: 3px; font-size: 10px; color: var(--text-muted);">Monthly request limit<input id="ai-usage-monthly-requests" class="form-input" type="number" min="1" step="1" value="${policy.monthly_request_limit === null || policy.monthly_request_limit === undefined ? '' : escapeHtml(String(policy.monthly_request_limit))}" placeholder="No limit" /></label>
              <label style="display: flex; flex-direction: column; gap: 3px; font-size: 10px; color: var(--text-muted);">Daily request limit<input id="ai-usage-daily-requests" class="form-input" type="number" min="1" step="1" value="${policy.daily_request_limit === null || policy.daily_request_limit === undefined ? '' : escapeHtml(String(policy.daily_request_limit))}" placeholder="No limit" /></label>
              <label style="display: flex; flex-direction: column; gap: 3px; font-size: 10px; color: var(--text-muted);">Per-request input-token cap<input id="ai-usage-input-cap" class="form-input" type="number" min="1" step="1" value="${policy.per_request_input_token_cap === null || policy.per_request_input_token_cap === undefined ? '' : escapeHtml(String(policy.per_request_input_token_cap))}" placeholder="No cap" /></label>
              <label style="display: flex; flex-direction: column; gap: 3px; font-size: 10px; color: var(--text-muted);">Per-request output-token cap<input id="ai-usage-output-cap" class="form-input" type="number" min="1" step="1" value="${policy.per_request_output_token_cap === null || policy.per_request_output_token_cap === undefined ? '' : escapeHtml(String(policy.per_request_output_token_cap))}" placeholder="No cap" /></label>
              <label style="display: flex; flex-direction: column; gap: 3px; font-size: 10px; color: var(--text-muted);">Warning threshold (%)<input id="ai-usage-warning" class="form-input" type="number" min="0" max="100" step="1" value="${escapeHtml(String(policy.warning_threshold_percent === undefined ? 80 : policy.warning_threshold_percent))}" /></label>
              <label style="display: flex; flex-direction: column; gap: 3px; font-size: 10px; color: var(--text-muted);">Critical threshold (%)<input id="ai-usage-critical" class="form-input" type="number" min="0" max="100" step="1" value="${escapeHtml(String(policy.critical_threshold_percent === undefined ? 95 : policy.critical_threshold_percent))}" /></label>
              ${providerLimitInputs}
            </div>
            <div style="display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin-top: 9px;">
              <button class="btn btn-primary btn-sm" type="button" onclick="SettingsPage.saveAIUsagePolicy()">Save enforced budgets</button>
              <span style="font-size: 10px; color: var(--text-muted);">A blank field clears that limit. Limits are enforced before every provider call.</span>
            </div>
            <p style="font-size: 10px; color: var(--text-muted); margin-top: 5px;">${escapeHtml(usage.notice || '')}</p>
          </div>
          <div>
            <div style="font-size: 10px; font-weight: 700; color: var(--text-subtle); text-transform: uppercase;">Provider usage</div>
            <table class="data-table"><thead><tr><th>Provider</th><th style="text-align: right;">Requests</th><th style="text-align: right;">Tokens</th><th style="text-align: right;">Estimated cost</th></tr></thead><tbody>${rows(usage.providers, 'provider')}</tbody></table>
          </div>
          <div>
            <div style="font-size: 10px; font-weight: 700; color: var(--text-subtle); text-transform: uppercase;">Per-user usage</div>
            <table class="data-table"><thead><tr><th>User</th><th style="text-align: right;">Requests</th><th style="text-align: right;">Tokens</th><th style="text-align: right;">Estimated cost</th></tr></thead><tbody>${rows(usage.users, 'user')}</tbody></table>
          </div>
          <div>
            <div style="font-size: 10px; font-weight: 700; color: var(--text-subtle); text-transform: uppercase;">Model usage</div>
            <table class="data-table"><thead><tr><th>Model</th><th style="text-align: right;">Requests</th><th style="text-align: right;">Tokens</th><th style="text-align: right;">Estimated cost</th></tr></thead><tbody>${rows(usage.models, 'model')}</tbody></table>
          </div>
          <div>
            <div style="font-size: 10px; font-weight: 700; color: var(--text-subtle); text-transform: uppercase;">Request sources</div>
            <table class="data-table"><thead><tr><th>Source</th><th style="text-align: right;">Requests</th><th style="text-align: right;">Tokens</th><th style="text-align: right;">Estimated cost</th></tr></thead><tbody>${rows(usage.request_sources, 'request source')}</tbody></table>
          </div>
          <div style="font-size: 9.5px; color: var(--text-muted); line-height: 1.5;">
            ${(usage.pricing_assumptions || []).map((item) => `${escapeHtml(item.provider_key)}: ${escapeHtml(item.catalog_version)}. ${escapeHtml(item.note)}`).join(' ')}
            These are application estimates from published price catalogs, not provider invoices.
          </div>
        </div>
      </div>
    `;
  }

  static renderAIEvaluationPanel(evaluations, canManage) {
    if (!evaluations || evaluations.error) {
      return `<div class="card" style="margin-top: 12px;"><div class="card-body"><p style="font-size: 11px; color: #DC2626;">${escapeHtml(evaluations && evaluations.error ? evaluations.error : 'Evaluation status unavailable.')}</p></div></div>`;
    }
    const providers = evaluations.providers || [];
    const rows = providers.map((item) => `
      <tr>
        <td>${escapeHtml(item.provider_key)}<br /><span style="font-size: 9px; color: var(--text-muted);">${escapeHtml(item.model_id)}</span></td>
        <td>${escapeHtml(item.status || 'not run')}</td>
        <td style="text-align: right;">${item.success_rate === null || item.success_rate === undefined ? 'No data' : `${Math.round(Number(item.success_rate) * 100)}%`}</td>
        <td style="text-align: right;">${item.latency_ms_avg === null || item.latency_ms_avg === undefined ? 'No data' : `${Number(item.latency_ms_avg).toLocaleString()} ms`}</td>
        <td style="text-align: right;">${item.estimated_cost_usd === null || item.estimated_cost_usd === undefined ? 'No estimate' : `$${Number(item.estimated_cost_usd).toFixed(4)}`}</td>
        <td style="text-align: right;">${Number(item.tool_failures || 0)} / ${Number(item.structured_output_failures || 0)}</td>
      </tr>
    `).join('') || '<tr><td colspan="6" style="text-align: center; color: var(--text-muted);">No evaluation run has been recorded for this workspace.</td></tr>';
    const targets = [];
    (SettingsPage.aiProviderState?.providers || []).forEach((provider) => {
      if (!provider.configured || !provider.enabled) return;
      (provider.allowed_models || []).forEach((model) => {
        targets.push({ provider: provider.provider_key, model });
      });
    });
    const targetOptions = targets.map((target) => `<option value="${escapeHtml(`${target.provider}|${target.model}`)}">${escapeHtml(target.provider)} - ${escapeHtml(target.model)}</option>`).join('');
    return `
      <div class="card" style="margin-top: 12px;">
        <div class="card-header" style="display: flex; justify-content: space-between; gap: 10px;">
          <h3 class="card-title">Synthetic Provider Evaluation</h3>
          <span class="badge badge-active" style="font-size: 9px;">${escapeHtml(evaluations.dataset_version || 'not run')}</span>
        </div>
        <div class="card-body" style="display: flex; flex-direction: column; gap: 9px;">
          <p style="font-size: 10px; color: var(--text-muted);">${escapeHtml(evaluations.notice || '')}</p>
          <table class="data-table">
            <thead><tr><th>Provider / model</th><th>Status</th><th style="text-align: right;">Checks</th><th style="text-align: right;">Latency</th><th style="text-align: right;">Est. cost</th><th style="text-align: right;">Tool / JSON failures</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
          ${canManage ? `<div style="display: flex; gap: 8px; flex-wrap: wrap; align-items: end;">
            <label style="display: flex; flex-direction: column; gap: 3px; font-size: 10px; color: var(--text-muted); flex: 1; min-width: 240px;">Evaluation target
              <select id="ai-evaluation-target" class="form-select">${targetOptions || '<option value="">No enabled provider/model</option>'}</select>
            </label>
            <button class="btn btn-secondary btn-sm" type="button" ${targetOptions ? '' : 'disabled'} onclick="SettingsPage.runAIEvaluation()">Run synthetic evaluation</button>
          </div>
          <p style="font-size: 9.5px; color: #92400E;">A live run sends only synthetic dataset prompts through the configured encrypted provider connection and consumes budget. Human review remains required; results do not automatically change provider selection or model allowlists.</p>` : ''}
        </div>
      </div>
    `;
  }

  static async runAIEvaluation() {
    const select = document.getElementById('ai-evaluation-target');
    if (!select || !select.value) {
      Toast.show('Select an enabled provider and model.', 'error');
      return;
    }
    const [provider, model] = select.value.split('|');
    try {
      await ApiService.runAIEvaluation({ provider, model });
      Toast.show('Synthetic evaluation completed.', 'success');
      await SettingsPage.loadAIProviders();
    } catch (error) {
      Toast.show(error.message || 'Evaluation failed safely.', 'error');
    }
  }

  static async reencryptAICredentials() {
    try {
      const result = await ApiService.reencryptAICredentials();
      Toast.show(result.message || 'Credentials re-encrypted.', 'success');
      await SettingsPage.loadAIProviders();
    } catch (error) {
      Toast.show(error.message || 'Credential rotation failed.', 'error');
    }
  }

  static async saveAIProvider(providerKey) {
    const models = Array.from(
      document.querySelectorAll(`input[data-ai-provider="${providerKey}"]:checked`)
    ).map((input) => input.value);
    const keyInput = document.getElementById(`ai-key-${providerKey}`);
    const enabledInput = document.getElementById(`ai-enabled-${providerKey}`);
    const workspaceInput = document.getElementById(`ai-workspace-id-${providerKey}`);
    const apiKey = keyInput ? keyInput.value.trim() : '';
    const payload = {
      allowed_models: models,
      is_enabled: Boolean(enabledInput && enabledInput.checked),
    };
    if (apiKey) payload.api_key = apiKey;
    if (providerKey === 'anthropic' && workspaceInput) {
      payload.external_workspace_id = workspaceInput.value.trim();
    }
    try {
      await ApiService.updateAIProvider(providerKey, payload);
      Toast.show('Provider settings saved.', 'success');
      await SettingsPage.loadAIProviders();
    } catch (error) {
      Toast.show(error.message || 'Unable to save provider settings.', 'error');
    }
  }

  static async saveAIContextPolicy(providerKey) {
    const provider = (SettingsPage.aiProviderState?.providers || []).find(
      (item) => item.provider_key === providerKey
    );
    if (!provider) return;
    const models = Array.from(
      document.querySelectorAll(`input[data-ai-context-model="${providerKey}"]:checked`)
    ).map((input) => input.value);
    const terms = document.getElementById(`ai-context-terms-${providerKey}`);
    const retention = document.getElementById(`ai-context-retention-${providerKey}`);
    const paid = document.getElementById(`ai-context-paid-${providerKey}`);
    const modelRetention = document.getElementById(
      `ai-context-model-retention-${providerKey}`
    );
    const payload = {
      crm_context_enabled: true,
      approved_models: models,
      acknowledge_terms: Boolean(terms && terms.checked),
      acknowledge_retention: Boolean(retention && retention.checked),
      acknowledge_paid_tier: Boolean(paid && paid.checked),
      acknowledge_model_retention: Boolean(modelRetention && modelRetention.checked),
      policy_version: provider.crm_context?.policy_version || null,
    };
    try {
      await ApiService.updateAIContextPolicy(providerKey, payload);
      Toast.show('CRM context approval saved.', 'success');
      await SettingsPage.loadAIProviders();
    } catch (error) {
      Toast.show(error.message || 'Unable to save CRM context approval.', 'error');
    }
  }

  static async revokeAIContextPolicy(providerKey) {
    const provider = (SettingsPage.aiProviderState?.providers || []).find(
      (item) => item.provider_key === providerKey
    );
    try {
      await ApiService.revokeAIContextPolicy(providerKey);
      Toast.show(
        `CRM context approval revoked for ${provider?.display_name || providerKey}.`,
        'success',
      );
      await SettingsPage.loadAIProviders();
    } catch (error) {
      Toast.show(error.message || 'Unable to revoke CRM context approval.', 'error');
    }
  }

  static confirmRemoveAIProviderCredential(providerKey) {
    const provider = (SettingsPage.aiProviderState?.providers || []).find(
      (item) => item.provider_key === providerKey
    );
    ModalManager.open({
      title: 'Remove provider credential',
      contentHtml: `
        <p style="font-size: 12px; color: var(--text-muted); line-height: 1.5;">
          Remove the stored credential for ${escapeHtml(provider?.display_name || providerKey)}?
          The provider will be disabled immediately. This does not delete CRM records or audit history.
        </p>
        <div style="display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px;">
          <button class="btn btn-secondary" type="button" onclick="ModalManager.close()">Cancel</button>
          <button class="btn btn-primary" type="button" onclick="SettingsPage.removeAIProviderCredential('${escapeHtml(providerKey)}')">Remove credential</button>
        </div>
      `,
    });
  }

  static async removeAIProviderCredential(providerKey) {
    try {
      await ApiService.deleteAIProviderCredential(providerKey);
      ModalManager.close();
      Toast.show('Provider credential removed.', 'success');
      await SettingsPage.loadAIProviders();
    } catch (error) {
      Toast.show(error.message || 'Unable to remove the credential.', 'error');
    }
  }

  static async saveAIUsagePolicy() {
    const readOptional = (id, { integer = false, label = id } = {}) => {
      const element = document.getElementById(id);
      if (!element) return { present: false, value: null };
      const raw = String(element.value || '').trim();
      if (!raw) return { present: true, value: null };
      const value = integer ? Number.parseInt(raw, 10) : Number(raw);
      if (!Number.isFinite(value) || value < (integer ? 1 : 0)) {
        throw new Error(`${label} is invalid.`);
      }
      return { present: true, value };
    };
    try {
      const limits = {};
      for (const [id, key, options] of [
        ['ai-usage-monthly-limit', 'monthly_spending_limit_usd', {}],
        ['ai-usage-daily-limit', 'daily_spending_limit_usd', {}],
        ['ai-usage-user-limit', 'per_user_monthly_limit_usd', {}],
        ['ai-usage-monthly-tokens', 'monthly_token_limit', { integer: true, label: 'Monthly token limit' }],
        ['ai-usage-monthly-requests', 'monthly_request_limit', { integer: true, label: 'Monthly request limit' }],
        ['ai-usage-daily-requests', 'daily_request_limit', { integer: true, label: 'Daily request limit' }],
        ['ai-usage-input-cap', 'per_request_input_token_cap', { integer: true, label: 'Input-token cap' }],
        ['ai-usage-output-cap', 'per_request_output_token_cap', { integer: true, label: 'Output-token cap' }],
      ]) {
        const parsed = readOptional(id, options);
        if (parsed.present) limits[key] = parsed.value;
      }
      const warning = readOptional('ai-usage-warning', { integer: true, label: 'Warning threshold' });
      const critical = readOptional('ai-usage-critical', { integer: true, label: 'Critical threshold' });
      if (warning.present) limits.warning_threshold_percent = warning.value === null ? 80 : warning.value;
      if (critical.present) limits.critical_threshold_percent = critical.value === null ? 95 : critical.value;
      const providerLimits = {};
      ['gemini', 'openai', 'anthropic'].forEach((provider) => {
        const parsed = readOptional(`ai-provider-limit-${provider}`, {
          label: `${provider} provider limit`,
        });
        if (parsed.present && parsed.value !== null) providerLimits[provider] = parsed.value;
      });
      limits.provider_limits_usd = providerLimits;
      await ApiService.updateAIUsagePolicy(limits);
      Toast.show('Enforced AI budgets saved.', 'success');
      await SettingsPage.loadAIProviders();
    } catch (error) {
      Toast.show(error.message || 'Unable to save the AI budget policy.', 'error');
    }
  }

  static openNovaAIDrawer() {
    DrawerManager.open({
      title: 'Nova AI Status',
      contentHtml: `
        <div class="service-checklist">
          <div class="service-check-row">
            <div>
              <strong>Draft generation</strong>
              <div style="font-size: 11px; color: var(--text-muted);">Deterministic templates using workspace CRM context</div>
            </div>
            <span class="badge badge-active">Available</span>
          </div>
          <div class="service-check-row">
            <div>
              <strong>External model provider</strong>
              <div style="font-size: 11px; color: var(--text-muted);">Gemini, OpenAI and Anthropic Claude adapters are implemented. A provider is shown as connected only after its workspace credential passes a real verification request.</div>
            </div>
            <span class="badge badge-no_benefit">Check provider status</span>
          </div>
          <div class="service-check-row">
            <div>
              <strong>Provider / model selection</strong>
              <div style="font-size: 11px; color: var(--text-muted);">Workspace allowlists, explicit provider selection and connection verification are managed in AI Providers. There is no automatic fallback.</div>
            </div>
            <span class="badge badge-no_benefit">Explicit selection</span>
          </div>
          <div class="service-check-row">
            <div>
              <strong>External message sending</strong>
              <div style="font-size: 11px; color: var(--text-muted);">Nova drafts are in-app only; a human must review and send</div>
            </div>
            <span class="badge badge-no_benefit">Disabled</span>
          </div>
        </div>
        <p class="team-muted-paragraph" style="margin-top: 14px;">
          Nova output is untrusted plain text. Missing CRM data is reported as missing rather than invented.
        </p>
        ${AppState.can('ai.use') ? `<button class="btn btn-secondary" type="button" style="margin-top: 10px;" onclick="DrawerManager.close(); SettingsPage.openAIProvidersDrawer()">Open AI Providers</button>` : ''}
      `,
    });
  }

  static handleLinkedInCallback(params) {
    const status = params && params.linkedin;
    if (!status || this.linkedInCallbackHandled === status) return;
    this.linkedInCallbackHandled = status;
    window.history.replaceState(null, '', '#settings');

    const notices = {
      connected: ['LinkedIn account connected. The OAuth grant is stored encrypted for this workspace.', 'success'],
      reconnected: ['LinkedIn account reauthorized. The previous encrypted grant was replaced.', 'success'],
      denied: ['LinkedIn authorization was declined. No connection was created.', 'error'],
      expired: ['The LinkedIn authorization request expired. Start the connection again.', 'error'],
      invalid_state: ['The LinkedIn response was invalid or already used. Start the connection again.', 'error'],
      conflict: ['A different LinkedIn account is already connected for this user or workspace. Disconnect it before reconnecting.', 'error'],
      unavailable: ['LinkedIn OIDC is unavailable on this deployment. No connection was created.', 'error'],
      permission: ['Your role cannot connect a LinkedIn account. No connection was created.', 'error'],
      error: ['LinkedIn connection failed. No tokens were stored. Start again or check the server logs for the normalized error code.', 'error'],
      publishing_authorized: ['LinkedIn publishing permission granted. Every post still requires preview and explicit confirmation.', 'success'],
      publishing_denied_usable: ['LinkedIn publishing permission was not granted. Your existing LinkedIn connection was checked and remains usable.', 'error'],
      publishing_denied_reconnect: ['LinkedIn publishing permission was not granted, and the previous access token could not be verified. Reconnect LinkedIn.', 'error'],
      publishing_denied_unverified: ['LinkedIn publishing permission was not granted. The existing LinkedIn connection could not be verified; check it before relying on it.', 'error'],
      publishing_product_not_enabled_usable: ['Share on LinkedIn is not enabled for this application. Your existing LinkedIn connection remains usable.', 'error'],
      publishing_product_not_enabled_reconnect: ['Share on LinkedIn is not enabled, and the previous access token could not be verified. Reconnect LinkedIn.', 'error'],
      publishing_product_not_enabled_unverified: ['Share on LinkedIn is not enabled. The existing LinkedIn connection could not be verified.', 'error'],
      publishing_conflict_usable: ['The LinkedIn account returned during publishing authorization did not match the existing connection. The existing LinkedIn connection remains usable.', 'error'],
      publishing_conflict_reconnect: ['The LinkedIn account returned during publishing authorization did not match. The existing connection requires reconnection.', 'error'],
      publishing_conflict_unverified: ['The LinkedIn account returned during publishing authorization did not match, and the existing connection could not be verified.', 'error'],
      publishing_failed_usable: ['LinkedIn publishing authorization failed. The existing LinkedIn connection remains usable.', 'error'],
      publishing_failed_reconnect: ['LinkedIn publishing authorization failed, and the existing connection requires reconnection.', 'error'],
      publishing_failed_unverified: ['LinkedIn publishing authorization failed. The existing connection could not be verified.', 'error'],
      publishing_failed_missing: ['LinkedIn publishing authorization failed because the existing connection was missing.', 'error'],
      publishing_reauthorization_required: ['This LinkedIn connection has publishing permission. Use LinkedIn Publishing to reauthorize all current permissions instead of ordinary reconnect.', 'error'],
    };
    const notice = notices[status];
    if (notice) Toast.show(notice[0], notice[1]);
    if (String(status).startsWith('publishing')) {
      this.openLinkedInPublishingDrawer();
    } else {
      this.openIntegrationsDrawer();
    }
  }

  static openIntegrationsDrawer() {
    DrawerManager.open({
      title: 'Data & Service Connections',
      contentHtml: `
        <div style="display: flex; flex-direction: column; gap: 12px;">
          <div class="service-check-row">
            <div>
              <strong>Application database</strong>
              <div style="font-size: 11px; color: var(--text-muted);">Workspace-scoped CRM records and authentication data</div>
            </div>
            <span class="badge badge-connected">In use</span>
          </div>

          <div class="card" style="padding: 14px; background: #F8FAFC;">
            <div style="display: flex; justify-content: space-between; gap: 12px; align-items: flex-start;">
              <div>
                <strong>LinkedIn OIDC &mdash; your account</strong>
                <div id="linkedin-status-message" style="font-size: 11px; color: var(--text-muted); margin-top: 4px;">Checking connection status...</div>
              </div>
              <span id="linkedin-status-badge" class="badge badge-dnd">Checking</span>
            </div>
            <div id="linkedin-integration-panel" style="margin-top: 12px;">
              <p style="font-size: 11px; color: var(--text-muted);">Loading LinkedIn connection details...</p>
            </div>
          </div>

          <div class="service-check-row">
            <div>
              <strong>Google Sheets</strong>
              <div style="font-size: 11px; color: var(--text-muted);">OAuth sync is not configured; no spreadsheet is connected</div>
            </div>
            <span class="badge badge-dnd">Not connected</span>
          </div>

          <div class="service-check-row">
            <div>
              <strong>Email & calendar</strong>
              <div style="font-size: 11px; color: var(--text-muted);">No provider connected. Drafts are in-app only.</div>
            </div>
            <span class="badge badge-dnd">Not connected</span>
          </div>
        </div>
        <p class="team-muted-paragraph" style="margin-top: 14px;">
          A connection is shown only after its OAuth flow succeeds. No credentials are stored in this frontend. The OIDC connection does not enable LinkedIn scraping, extensions, messaging or Sales Navigator. Publishing requires the separate, explicitly confirmed LinkedIn Publishing authorization.
        </p>
      `,
    });
    this.loadLinkedInIntegration();
  }

  static async loadLinkedInIntegration() {
    const panel = document.getElementById('linkedin-integration-panel');
    if (!panel) return;
    panel.innerHTML = '<p style="font-size: 11px; color: var(--text-muted);">Loading LinkedIn connection details...</p>';
    try {
      const status = await ApiService.getLinkedInStatus();
      this.linkedInStatus = status;
      if (!document.body.contains(panel)) return;
      this.renderLinkedInIntegration(status);
    } catch (err) {
      if (!document.body.contains(panel)) return;
      panel.innerHTML = `
        <p style="font-size: 11px; color: #B91C1C;">Unable to load LinkedIn status: ${escapeHtml(err.message)}</p>
        <button class="btn btn-sm btn-secondary" type="button" style="margin-top: 8px;" onclick="SettingsPage.loadLinkedInIntegration()">Retry</button>
      `;
    }
  }

  static linkedInBadgeMeta(state) {
    return {
      connected: ['Connected', 'badge-connected'],
      expired: ['Expired', 'badge-no_benefit'],
      not_connected: ['Not connected', 'badge-dnd'],
      unavailable: ['Unavailable', 'badge-dnd'],
    }[state] || ['Unknown', 'badge-dnd'];
  }

  static renderLinkedInIntegration(status) {
    const messageBox = document.getElementById('linkedin-status-message');
    const badgeBox = document.getElementById('linkedin-status-badge');
    const panel = document.getElementById('linkedin-integration-panel');
    if (!panel) return;
    const [badgeLabel, badgeClass] = this.linkedInBadgeMeta(status.state);
    if (messageBox) messageBox.textContent = status.message || 'LinkedIn connection status is unavailable.';
    if (badgeBox) {
      badgeBox.className = `badge ${badgeClass}`;
      badgeBox.textContent = badgeLabel;
    }

    const disclosure = status.disclosure || {};
    const scopeRows = Object.entries(disclosure.scope_descriptions || {})
      .map(([scope, description]) => `
        <li style="margin-bottom: 4px;"><strong>${escapeHtml(scope)}</strong> &mdash; ${escapeHtml(description)}</li>
      `).join('');
    const accessedRows = (disclosure.data_accessed || [])
      .map((item) => `<li>${escapeHtml(item)}</li>`).join('');
    const notAccessedRows = (disclosure.not_accessed || [])
      .map((item) => `<li>${escapeHtml(item)}</li>`).join('');
    const connection = status.connection;
    const credentialStatus = connection
      ? (connection.credential_status === 'expired' ? 'Expired' : 'Stored')
      : 'No stored grant';
    const scopes = connection && Array.isArray(connection.scopes)
      ? connection.scopes.join(', ')
      : (status.scopes || []).join(', ');
    const connectionDetails = connection ? `
      <div style="margin-top: 10px; padding: 10px; background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px;">
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px; font-size: 11px; color: var(--text-muted);">
          <div><strong>Grant state:</strong> ${escapeHtml(credentialStatus)}</div>
          <div><strong>Connected:</strong> ${escapeHtml(formatDateTime(connection.connected_at))}</div>
          <div><strong>Scopes:</strong> ${escapeHtml(scopes)}</div>
          <div><strong>Consent version:</strong> ${escapeHtml(connection.consent_version)}</div>
          <div><strong>Access expiry:</strong> ${connection.access_token_expires_at ? escapeHtml(formatDateTime(connection.access_token_expires_at)) : 'Not returned by LinkedIn'}</div>
          <div><strong>Refresh expiry:</strong> ${connection.refresh_token_expires_at ? escapeHtml(formatDateTime(connection.refresh_token_expires_at)) : 'Not returned / not present'}</div>
        </div>
      </div>
    ` : '';

    const isExpired = status.state === 'expired';
    const canUseIntegration = AppState.can('integrations.connect_self');
    let unavailableNote = '';
    if (!status.can_connect && !connection) {
      unavailableNote = canUseIntegration
        ? 'A connection cannot be started while LinkedIn OIDC is unavailable on this deployment.'
        : 'Your role can view the connection state but cannot connect or disconnect a LinkedIn account.';
    }
    if (connection && !canUseIntegration) {
      unavailableNote = 'Your role can view the connection state but cannot fetch the profile or disconnect this LinkedIn account.';
    }
    const consentCheckbox = status.can_connect ? `
      <label style="display: flex; gap: 8px; align-items: flex-start; font-size: 11px; margin-top: 10px;">
        <input type="checkbox" id="linkedin-consent" onchange="SettingsPage.toggleLinkedInConsent(this.checked)" style="margin-top: 2px;" />
        <span>I have read this disclosure and consent to requesting these three scopes for my own LinkedIn member account in this workspace.</span>
      </label>
      <div id="linkedin-action-error" style="display: none; margin-top: 8px; font-size: 11px; color: #B91C1C;"></div>
      <button class="btn btn-sm btn-primary" id="linkedin-connect-btn" type="button" style="margin-top: 10px;" disabled onclick="SettingsPage.connectLinkedIn()">
        ${isExpired ? 'Reauthorize LinkedIn' : 'Connect LinkedIn'}
      </button>
    ` : (unavailableNote ? `<p style="font-size: 11px; color: var(--text-muted); margin-top: 10px;">${escapeHtml(unavailableNote)}</p>` : '');

    const actions = [];
    if (connection && canUseIntegration && status.encryption_ready && status.state === 'connected') {
      actions.push(`
        <button class="btn btn-sm btn-secondary" type="button" onclick="SettingsPage.viewLinkedInProfile()">View my LinkedIn profile</button>
      `);
    }
    if (connection && status.can_disconnect) {
      actions.push(`
        <button class="btn btn-sm btn-secondary" type="button" style="color: #B91C1C;" onclick="SettingsPage.disconnectLinkedIn()">Disconnect LinkedIn</button>
      `);
    }

    panel.innerHTML = `
      <div style="font-size: 11px; line-height: 1.55; color: var(--text-muted);">
        <p>${escapeHtml(disclosure.summary || '')}</p>
        <p style="margin-top: 6px;"><strong>Requested scopes:</strong> ${escapeHtml((status.scopes || []).join(', '))}</p>
        <ul style="margin: 5px 0 0 16px;">${scopeRows}</ul>
        <p style="margin-top: 8px;"><strong>Data requested on demand:</strong></p>
        <ul style="margin: 4px 0 0 16px;">${accessedRows}</ul>
        <p style="margin-top: 8px;"><strong>Not requested or accessed:</strong></p>
        <ul style="margin: 4px 0 0 16px;">${notAccessedRows}</ul>
        <p style="margin-top: 8px;">${escapeHtml(disclosure.storage || '')}</p>
        <p style="margin-top: 6px;">${escapeHtml(disclosure.control || '')}</p>
        <p style="margin-top: 6px; color: #92400E;">${escapeHtml(disclosure.identity_notice || '')}</p>
        <p style="margin-top: 6px;"><strong>Disclosure version:</strong> ${escapeHtml(status.consent_version || '')}</p>
      </div>
      ${connectionDetails}
      ${consentCheckbox}
      ${actions.length ? `<div style="display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px;">${actions.join('')}</div>` : ''}
      <div style="margin-top: 10px;">
        <button class="btn btn-sm btn-secondary" type="button" onclick="DrawerManager.close(); SettingsPage.openLinkedInPublishingDrawer()">Open LinkedIn Publishing</button>
      </div>
      <div id="linkedin-profile-panel" style="margin-top: 10px;"></div>
    `;
  }

  static toggleLinkedInConsent(checked) {
    const button = document.getElementById('linkedin-connect-btn');
    if (button) button.disabled = !checked;
  }

  static async connectLinkedIn() {
    if (!this.linkedInStatus) return;
    const checkbox = document.getElementById('linkedin-consent');
    const button = document.getElementById('linkedin-connect-btn');
    const errorBox = document.getElementById('linkedin-action-error');
    if (!checkbox || !checkbox.checked) {
      if (errorBox) {
        errorBox.textContent = 'Review and accept the disclosure before continuing.';
        errorBox.style.display = 'block';
      }
      return;
    }
    if (errorBox) errorBox.style.display = 'none';
    if (button) {
      button.disabled = true;
      button.textContent = 'Redirecting to LinkedIn...';
    }
    try {
      const result = await ApiService.startLinkedInConnect({
        consent_accepted: true,
        consent_version: this.linkedInStatus.consent_version,
      });
      let target;
      try {
        target = new URL(result.authorization_url);
      } catch (urlError) {
        throw new Error('The server returned an invalid LinkedIn authorization URL.');
      }
      if (target.protocol !== 'https:' || target.hostname !== 'www.linkedin.com') {
        throw new Error('The server returned an untrusted LinkedIn authorization URL.');
      }
      window.location.assign(target.toString());
    } catch (err) {
      if (errorBox) {
        errorBox.textContent = err.message;
        errorBox.style.display = 'block';
      }
      if (button) {
        button.disabled = false;
        button.textContent = this.linkedInStatus.state === 'expired'
          ? 'Reauthorize LinkedIn'
          : 'Connect LinkedIn';
      }
      Toast.show(err.message, 'error');
    }
  }

  static async viewLinkedInProfile() {
    const panel = document.getElementById('linkedin-profile-panel');
    if (!panel) return;
    panel.innerHTML = '<p style="font-size: 11px; color: var(--text-muted);">Requesting your own profile from LinkedIn...</p>';
    try {
      const profile = await ApiService.getLinkedInProfile();
      if (!document.body.contains(panel)) return;
      const emailLine = profile.email
        ? `${escapeHtml(profile.email)}${profile.email_verified === true ? ' (LinkedIn reports verified)' : ' (not reported as verified)'}`
        : 'Not returned by LinkedIn';
      const pictureLine = profile.picture_url && String(profile.picture_url).startsWith('https://')
        ? `<a href="${escapeHtml(profile.picture_url)}" target="_blank" rel="noopener noreferrer">Open profile picture URL</a>`
        : 'Not returned by LinkedIn';
      panel.innerHTML = `
        <div style="padding: 10px; border: 1px solid #E2E8F0; border-radius: 8px; background: #FFFFFF; font-size: 11px; line-height: 1.55;">
          <div style="font-weight: 700; margin-bottom: 5px;">Your LinkedIn profile (on demand)</div>
          <div><strong>Name:</strong> ${escapeHtml(profile.name || 'Not returned by LinkedIn')}</div>
          <div><strong>Email:</strong> ${emailLine}</div>
          <div><strong>Locale:</strong> ${escapeHtml(profile.locale || 'Not returned by LinkedIn')}</div>
          <div><strong>Picture:</strong> ${pictureLine}</div>
          <div style="margin-top: 6px; color: var(--text-muted);">${escapeHtml(profile.source)}. Fetched ${escapeHtml(formatDateTime(profile.fetched_at))}. ${profile.persisted ? 'Stored' : 'Not stored in BD_Copilot'}.</div>
          <div style="margin-top: 6px; color: #92400E;">This profile data is not identity verification. LinkedIn states that OIDC does not verify member identities.</div>
        </div>
      `;
    } catch (err) {
      if (!document.body.contains(panel)) return;
      panel.innerHTML = `<p style="font-size: 11px; color: #B91C1C;">${escapeHtml(err.message)}</p>`;
      Toast.show(err.message, 'error');
      if (err.status === 409) this.loadLinkedInIntegration();
    }
  }

  static async disconnectLinkedIn() {
    const confirmed = window.confirm(
      'This deletes the encrypted LinkedIn tokens stored by BD_Copilot for this workspace. ' +
      'LinkedIn is not contacted to revoke the grant; you can also remove the application access in LinkedIn settings. Continue?'
    );
    if (!confirmed) return;
    try {
      const result = await ApiService.disconnectLinkedIn();
      Toast.show(result.message || 'LinkedIn connection deleted locally.', 'success');
      await this.loadLinkedInIntegration();
    } catch (err) {
      Toast.show(err.message, 'error');
    }
  }

  static resetLinkedInPublishingState() {
    this.linkedInStatus = null;
    this.linkedInCallbackHandled = null;
    this.linkedInPublishingStatus = null;
    this.linkedInPublishingProfile = null;
    this.linkedInPublishingHistory = [];
    this.linkedInPublishingBusy = false;
    this.linkedInPublishingDraftKey = null;
    this.linkedInPublishingUnknownOutcome = false;
    this.linkedInPublishingDraft = { content: '', article_url: '', visibility: 'PUBLIC' };
    this.linkedInPublishingLastResult = null;
  }

  static openLinkedInPublishingDrawer() {
    // Keep an uncertain-outcome lock and its idempotency key across drawer
    // reopens. The user must explicitly confirm they checked LinkedIn before a
    // new attempt is allowed.
    DrawerManager.open({
      title: 'LinkedIn Publishing',
      contentHtml: `
        <div id="linkedin-publishing-root">
          <p style="font-size: 11px; color: var(--text-muted);">Loading LinkedIn publishing status...</p>
        </div>
      `,
    });
    this.loadLinkedInPublishing();
  }

  static async loadLinkedInPublishing() {
    const root = document.getElementById('linkedin-publishing-root');
    if (!root) return;
    root.innerHTML = '<p style="font-size: 11px; color: var(--text-muted);">Loading LinkedIn publishing status...</p>';
    try {
      const [status, history] = await Promise.all([
        ApiService.getLinkedInPublishingStatus(),
        ApiService.getLinkedInPublishingHistory().catch(() => ({ items: [] })),
      ]);
      this.linkedInPublishingStatus = status;
      this.linkedInPublishingHistory = Array.isArray(history.items) ? history.items : [];
      this.linkedInPublishingProfile = null;
      if (status.has_connection && AppState.can('integrations.connect_self')) {
        this.linkedInPublishingProfileLoading = true;
        try {
          this.linkedInPublishingProfile = await ApiService.getLinkedInProfile();
        } catch (error) {
          this.linkedInPublishingProfile = null;
        } finally {
          this.linkedInPublishingProfileLoading = false;
        }
      }
      if (!document.body.contains(root)) return;
      this.renderLinkedInPublishing();
    } catch (err) {
      if (!document.body.contains(root)) return;
      root.innerHTML = `
        <p style="font-size: 11px; color: #B91C1C;">Unable to load LinkedIn publishing: ${escapeHtml(err.message)}</p>
        <button class="btn btn-sm btn-secondary" type="button" style="margin-top: 8px;" onclick="SettingsPage.loadLinkedInPublishing()">Retry</button>
      `;
    }
  }

  static linkedInPublishingBadge(state) {
    return {
      available: ['Available', 'badge-connected'],
      product_not_enabled: ['Product not enabled', 'badge-no_benefit'],
      requires_member_authorization: ['Setup required', 'badge-dnd'],
      authorization_expired: ['Expired', 'badge-no_benefit'],
      permission_revoked: ['Permission revoked', 'badge-no_benefit'],
      unavailable: ['Publishing unavailable', 'badge-no_benefit'],
      not_configured: ['Not configured', 'badge-dnd'],
      read_only: ['Read-only', 'badge-dnd'],
    }[state] || ['Unknown', 'badge-dnd'];
  }

  static linkedInPublishingMemberLabel() {
    const profile = this.linkedInPublishingProfile;
    if (profile && profile.name) {
      return profile.email ? `${profile.name} (${profile.email})` : profile.name;
    }
    return 'your connected LinkedIn member account';
  }

  static linkedInPublishingDisclosureHtml(status) {
    const disclosure = status.disclosure || {};
    return `
      <div style="font-size: 11px; color: var(--text-muted); line-height: 1.55; margin-top: 10px;">
        <p>${escapeHtml(disclosure.summary || '')}</p>
        <p style="margin-top: 6px;"><strong>Additional permission:</strong> ${escapeHtml(disclosure.permission || '')}</p>
        <p style="margin-top: 6px;"><strong>Publishing action:</strong> ${escapeHtml(disclosure.action || '')}</p>
        <p style="margin-top: 6px;">${escapeHtml(disclosure.storage || '')}</p>
        <p style="margin-top: 6px;">${escapeHtml(disclosure.control || '')}</p>
        <p style="margin-top: 6px; color: #92400E;">${escapeHtml(disclosure.identity_notice || '')}</p>
        <p style="margin-top: 6px;"><strong>Disclosure version:</strong> ${escapeHtml(status.consent_version || '')}</p>
      </div>
    `;
  }

  static renderLinkedInPublishing() {
    const root = document.getElementById('linkedin-publishing-root');
    const status = this.linkedInPublishingStatus;
    if (!root || !status) return;
    const [badgeLabel, badgeClass] = this.linkedInPublishingBadge(status.state);
    const canUse = AppState.can('integrations.connect_self');
    const permissionGranted = Boolean(status.permission_granted);
    const showComposer = canUse && permissionGranted && [
      'available',
      'unavailable',
    ].includes(status.state);
    const showEnable = canUse && status.can_authorize;
    const reauthorizing = permissionGranted;
    const member = this.linkedInPublishingMemberLabel();
    const draft = this.linkedInPublishingDraft;
    const historyHtml = this.linkedInPublishingHistory.length
      ? this.linkedInPublishingHistory.map((item) => `
          <div class="action-item-row" style="background: #FFFFFF; border: 1px solid var(--border-color); align-items: flex-start;">
            <div>
              <div style="font-weight: 700; font-size: 12px;">${escapeHtml(item.state)}</div>
              <div style="font-size: 10px; color: var(--text-muted);">
                ${escapeHtml(formatDateTime(item.created_at))} &middot;
                ${Number(item.content_length || 0).toLocaleString()} characters &middot;
                ${item.has_article ? `article (${escapeHtml(item.article_url_host || 'host unavailable')})` : 'text only'} &middot;
                ${escapeHtml(item.visibility)}
              </div>
              ${item.post_id ? `<div style="font-size: 10px; color: var(--text-subtle); word-break: break-all;">Post: ${escapeHtml(item.post_id)}</div>` : ''}
              ${item.error_code ? `<div style="font-size: 10px; color: #B91C1C;">Error: ${escapeHtml(item.error_code)}</div>` : ''}
            </div>
          </div>
        `).join('')
      : '<p style="font-size: 11px; color: var(--text-muted);">No publishing attempts recorded for your user in this workspace.</p>';

    const connectionBlock = status.has_connection ? `
      <div class="lead-meta-pill" style="margin-top: 8px;">
        Publishing member: <strong>${escapeHtml(member)}</strong>
      </div>
    ` : `
      <div class="team-permission-note" style="margin-top: 10px;">
        No LinkedIn connection is stored for your user in this workspace.
        ${canUse ? '<button class="btn btn-sm btn-secondary" type="button" style="margin-left: 8px;" onclick="DrawerManager.close(); SettingsPage.openIntegrationsDrawer()">Open LinkedIn Integrations</button>' : ''}
      </div>
    `;

    const enableBlock = showEnable ? `
      <div class="card" style="padding: 12px; margin-top: 12px; background: #F8FAFC;">
        <strong style="font-size: 12px;">${reauthorizing ? 'Reauthorize LinkedIn Publishing' : 'Enable LinkedIn Publishing'}</strong>
        <p style="font-size: 10px; color: var(--text-muted); margin: 4px 0 0;">
          ${reauthorizing
            ? 'A successful reauthorization replaces the current encrypted LinkedIn grants and renews the publishing permission. If it fails, the server checks whether the existing connection is still usable.'
            : 'This is a separate authorization from the profile connection.'}
        </p>
        <label style="display: flex; gap: 8px; align-items: flex-start; font-size: 11px; margin-top: 8px;">
          <input type="checkbox" id="linkedin-publishing-consent" style="margin-top: 2px;" />
          <span>I authorize BD_Copilot to publish on my behalf using w_member_social. I understand this is separate from the profile connection and can be removed locally.</span>
        </label>
        <div id="linkedin-publishing-enable-error" style="display: none; margin-top: 8px; font-size: 11px; color: #B91C1C;"></div>
        <button class="btn btn-sm btn-primary" type="button" style="margin-top: 10px;" onclick="SettingsPage.enableLinkedInPublishing()">Continue to LinkedIn authorization</button>
      </div>
    ` : '';

    const composeBlock = showComposer ? `
      <div class="card" style="padding: 14px; margin-top: 12px;">
        <div style="display: flex; justify-content: space-between; gap: 8px; align-items: flex-start;">
          <div>
            <strong style="font-size: 13px;">Compose a post</strong>
            <div style="font-size: 11px; color: var(--text-muted); margin-top: 3px;">Draft only until you press the final Publish button.</div>
          </div>
          <span class="badge badge-dnd">User reviewed</span>
        </div>
        <div class="form-group" style="margin-top: 10px;">
          <label class="form-label">Post text</label>
          <textarea id="linkedin-publish-content" class="form-textarea" rows="7" maxlength="3000" oninput="SettingsPage.updateLinkedInPublishPreview()" placeholder="Write the exact post you want to publish...">${escapeHtml(draft.content)}</textarea>
          <div style="display: flex; justify-content: space-between; font-size: 10px; color: var(--text-subtle); margin-top: 3px;">
            <span>Plain text only. No automatic links or hashtags.</span>
            <span id="linkedin-publish-count">${draft.content.length} / 3000</span>
          </div>
        </div>
        <div class="form-group">
          <label class="form-label">Article URL (optional)</label>
          <input type="url" id="linkedin-publish-article-url" class="form-input" maxlength="2000" value="${escapeHtml(draft.article_url)}" oninput="SettingsPage.updateLinkedInPublishPreview()" placeholder="https://example.com/article" />
          <p class="workspace-modal-note" style="margin: 5px 0 0; font-size: 10px;">BD_Copilot does not fetch article metadata. LinkedIn may generate its own preview from this URL.</p>
        </div>
        <div class="form-group">
          <label class="form-label">Visibility</label>
          <select id="linkedin-publish-visibility" class="form-select" onchange="SettingsPage.updateLinkedInPublishPreview()">
            <option value="PUBLIC" ${draft.visibility === 'PUBLIC' ? 'selected' : ''}>PUBLIC - anyone on LinkedIn</option>
            <option value="CONNECTIONS" ${draft.visibility === 'CONNECTIONS' ? 'selected' : ''}>CONNECTIONS - first-degree connections only</option>
          </select>
        </div>
        <div class="card" style="padding: 10px; background: #FFFBEB; border-left: 3px solid #F59E0B; margin-bottom: 10px;">
          <div style="font-size: 11px; font-weight: 700; color: #92400E;">Nova draft assistant</div>
          <div style="font-size: 10px; color: #92400E; margin-top: 3px;">Nova creates an editable draft only. It cannot publish, and the provider never receives LinkedIn credentials.</div>
          <div style="display: flex; gap: 6px; margin-top: 7px;">
            <input type="text" id="linkedin-nova-brief" class="form-input" maxlength="2000" placeholder="Brief for Nova: topic, audience, tone..." />
            <button class="btn btn-sm btn-secondary" type="button" id="linkedin-nova-draft-btn" onclick="SettingsPage.generateLinkedInPostDraft()">Draft with Nova</button>
          </div>
        </div>
        <div id="linkedin-publish-preview" style="margin-top: 8px;"></div>
        <div id="linkedin-publish-result" style="margin-top: 10px;"></div>
        <div id="linkedin-publish-uncertain-notice" style="display: ${this.linkedInPublishingUnknownOutcome ? 'block' : 'none'}; margin-top: 10px; padding: 9px; background: #FFFBEB; border-left: 3px solid #F59E0B; font-size: 11px; color: #92400E;">
          <strong>A previous publishing attempt has an uncertain outcome.</strong>
          Check your LinkedIn account before allowing a new attempt. BD_Copilot did not retry automatically.
        </div>
        <label style="display: flex; gap: 8px; align-items: flex-start; font-size: 11px; margin-top: 10px; padding: 8px; background: #F8FAFC; border-radius: 6px;">
          <input type="checkbox" id="linkedin-publish-confirm" ${this.linkedInPublishingUnknownOutcome ? 'disabled' : ''} onchange="SettingsPage.updateLinkedInPublishButton()" style="margin-top: 2px;" />
          <span>I reviewed the post and confirm that BD_Copilot may publish it now as <strong>${escapeHtml(member)}</strong> using one LinkedIn API request.</span>
        </label>
        <div style="display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px;">
          <button class="btn btn-sm btn-primary" type="button" id="linkedin-publish-button" disabled onclick="SettingsPage.publishLinkedInPost()">Publish to LinkedIn</button>
          <button class="btn btn-sm btn-secondary" type="button" onclick="SettingsPage.resetLinkedInPublishingAttempt()" style="display: ${this.linkedInPublishingUnknownOutcome ? 'inline-flex' : 'none'};">I checked LinkedIn; allow a new attempt</button>
        </div>
        ${status.state === 'unavailable' ? `<p style="font-size: 11px; color: #B91C1C; margin-top: 8px;">${escapeHtml(status.message)}</p>` : ''}
      </div>
    ` : '';

    const removalBlock = canUse && status.has_connection && permissionGranted ? `
      <div style="margin-top: 12px;">
        <button class="btn btn-sm btn-secondary" type="button" style="color: #B91C1C;" onclick="SettingsPage.removeLinkedInPublishingPermission()">Remove local publishing permission</button>
        <p style="font-size: 10px; color: var(--text-subtle); margin-top: 4px;">This does not delete the profile connection or revoke the grant in LinkedIn.</p>
      </div>
    ` : '';

    root.innerHTML = `
      <div style="display: flex; justify-content: space-between; gap: 10px; align-items: flex-start;">
        <div>
          <strong style="font-size: 13px;">Your own LinkedIn member account</strong>
          <div style="font-size: 11px; color: var(--text-muted); margin-top: 4px;">${escapeHtml(status.message)}</div>
        </div>
        <span id="linkedin-publishing-badge" class="badge ${badgeClass}">${escapeHtml(badgeLabel)}</span>
      </div>
      ${connectionBlock}
      ${this.linkedInPublishingDisclosureHtml(status)}
      ${enableBlock}
      ${composeBlock}
      ${removalBlock}
      <div class="card" style="margin-top: 14px;">
        <div class="card-header"><h3 class="card-title">Recent publishing attempts</h3></div>
        <div class="card-body">
          <div style="display: flex; flex-direction: column; gap: 8px;">${historyHtml}</div>
        </div>
      </div>
    `;
    this.updateLinkedInPublishPreview();
  }

  static updateLinkedInPublishPreview() {
    const content = document.getElementById('linkedin-publish-content');
    const article = document.getElementById('linkedin-publish-article-url');
    const visibility = document.getElementById('linkedin-publish-visibility');
    if (content) this.linkedInPublishingDraft.content = content.value;
    if (article) this.linkedInPublishingDraft.article_url = article.value;
    if (visibility) this.linkedInPublishingDraft.visibility = visibility.value;
    const draft = this.linkedInPublishingDraft;
    const previewContent = draft.content.trim();
    const articleUrl = safeUrl(draft.article_url.trim());
    const count = document.getElementById('linkedin-publish-count');
    if (count) count.textContent = `${previewContent.length} / 3000`;
    const preview = document.getElementById('linkedin-publish-preview');
    if (preview) {
      preview.innerHTML = `
        <div style="padding: 10px; border: 1px solid #E2E8F0; border-radius: 8px; background: #FFFFFF; font-size: 11px;">
          <div style="font-weight: 700; margin-bottom: 5px;">Exact post preview</div>
          <div style="white-space: pre-wrap; line-height: 1.5;">${escapeHtml(previewContent || 'Nothing written yet.')}</div>
          ${articleUrl ? `<div style="margin-top: 7px; color: var(--text-muted); word-break: break-all;">Article: ${escapeHtml(articleUrl)}</div>` : ''}
          <div style="margin-top: 6px; color: var(--text-subtle);">Visible to: ${escapeHtml(draft.visibility === 'CONNECTIONS' ? 'first-degree connections' : 'anyone on LinkedIn')}</div>
          <div style="margin-top: 6px; color: var(--text-subtle);">Publishing as: ${escapeHtml(this.linkedInPublishingMemberLabel())}</div>
        </div>
      `;
    }
    this.updateLinkedInPublishButton();
  }

  static updateLinkedInPublishButton() {
    const button = document.getElementById('linkedin-publish-button');
    if (!button) return;
    const confirm = document.getElementById('linkedin-publish-confirm');
    const status = this.linkedInPublishingStatus || {};
    const draft = this.linkedInPublishingDraft;
    const contentLength = draft.content.trim().length;
    const valid = contentLength > 0
      && contentLength <= 3000
      && status.can_publish === true
      && !this.linkedInPublishingBusy
      && !this.linkedInPublishingUnknownOutcome
      && confirm && confirm.checked;
    button.disabled = !valid;
    button.textContent = this.linkedInPublishingBusy ? 'Publishing...' : 'Publish to LinkedIn';
  }

  static async enableLinkedInPublishing() {
    const status = this.linkedInPublishingStatus;
    if (!status) return;
    const checkbox = document.getElementById('linkedin-publishing-consent');
    const errorBox = document.getElementById('linkedin-publishing-enable-error');
    if (!checkbox || !checkbox.checked) {
      if (errorBox) {
        errorBox.textContent = 'Accept the publishing disclosure before continuing.';
        errorBox.style.display = 'block';
      }
      return;
    }
    if (errorBox) errorBox.style.display = 'none';
    try {
      const result = await ApiService.authorizeLinkedInPublishing({
        consent_accepted: true,
        consent_version: status.consent_version,
      });
      let target;
      try {
        target = new URL(result.authorization_url);
      } catch (error) {
        throw new Error('The server returned an invalid LinkedIn authorization URL.');
      }
      if (target.protocol !== 'https:' || target.hostname !== 'www.linkedin.com') {
        throw new Error('The server returned an untrusted LinkedIn authorization URL.');
      }
      window.location.assign(target.toString());
    } catch (err) {
      if (errorBox) {
        errorBox.textContent = err.message;
        errorBox.style.display = 'block';
      }
      Toast.show(err.message, 'error');
    }
  }

  static async generateLinkedInPostDraft() {
    const input = document.getElementById('linkedin-nova-brief');
    const button = document.getElementById('linkedin-nova-draft-btn');
    const brief = input ? input.value.trim() : '';
    if (!brief) {
      Toast.show('Enter a short brief for the Nova draft.', 'error');
      return;
    }
    if (button) {
      button.disabled = true;
      button.textContent = 'Drafting...';
    }
    try {
      const draft = await ApiService.generateLinkedInPostDraft({ brief });
      const content = document.getElementById('linkedin-publish-content');
      if (content) content.value = draft.content;
      this.updateLinkedInPublishPreview();
      Toast.show(`Nova draft generated with ${draft.provider_key}. Review and edit it before publishing.`, 'success');
    } catch (err) {
      Toast.show(err.message, 'error');
    } finally {
      if (button) {
        button.disabled = false;
        button.textContent = 'Draft with Nova';
      }
    }
  }

  static newLinkedInPublishingKey() {
    if (window.crypto && window.crypto.randomUUID) {
      return window.crypto.randomUUID();
    }
    return `li-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 14)}`;
  }

  static async publishLinkedInPost() {
    if (this.linkedInPublishingBusy) return;
    const status = this.linkedInPublishingStatus || {};
    const draft = this.linkedInPublishingDraft;
    const content = draft.content.trim();
    if (!status.can_publish) {
      Toast.show(status.message || 'LinkedIn publishing is not available.', 'error');
      return;
    }
    if (!content) {
      Toast.show('Post text cannot be blank.', 'error');
      return;
    }
    if (content.length > 3000) {
      Toast.show('Post text must be at most 3000 characters.', 'error');
      return;
    }
    if (!this.linkedInPublishingDraftKey) {
      this.linkedInPublishingDraftKey = this.newLinkedInPublishingKey();
    }
    this.linkedInPublishingBusy = true;
    this.updateLinkedInPublishButton();
    const resultBox = document.getElementById('linkedin-publish-result');
    if (resultBox) resultBox.innerHTML = '<p style="font-size: 11px; color: var(--text-muted);">Sending one publishing request to LinkedIn...</p>';
    try {
      const result = await ApiService.publishLinkedInPost({
        content,
        article_url: draft.article_url.trim() || null,
        visibility: draft.visibility,
        idempotency_key: this.linkedInPublishingDraftKey,
        confirm_publish: true,
      });
      this.linkedInPublishingLastResult = result;
      this.linkedInPublishingDraft = { content: '', article_url: '', visibility: draft.visibility };
      this.linkedInPublishingDraftKey = null;
      this.linkedInPublishingUnknownOutcome = false;
      Toast.show(result.message || 'LinkedIn confirmed the post.', 'success');
      await this.loadLinkedInPublishing();
      const newResultBox = document.getElementById('linkedin-publish-result');
      if (newResultBox) {
        newResultBox.innerHTML = `
          <div style="padding: 9px; background: #F0FDF4; border-left: 3px solid #10B981; font-size: 11px; color: #166534;">
            ${escapeHtml(result.message || 'Published.')}
            ${result.post_id ? `<div style="margin-top: 4px; word-break: break-all;">Post identifier: ${escapeHtml(result.post_id)}</div>` : ''}
          </div>
        `;
      }
    } catch (err) {
      const detail = err.data && err.data.detail ? err.data.detail : null;
      const code = detail && typeof detail === 'object' ? detail.code : null;
      if (err.status === 504 || code === 'publish_unknown_outcome') {
        this.linkedInPublishingUnknownOutcome = true;
        if (resultBox) {
          resultBox.innerHTML = `
            <div style="padding: 9px; background: #FFFBEB; border-left: 3px solid #F59E0B; font-size: 11px; color: #92400E;">
              <strong>Publication outcome is uncertain.</strong> The request may have reached LinkedIn.
              Check your LinkedIn account before attempting another publish. BD_Copilot did not retry.
            </div>
          `;
        }
        const resetButton = document.querySelector('button[onclick="SettingsPage.resetLinkedInPublishingAttempt()"]');
        if (resetButton) resetButton.style.display = 'inline-flex';
        Toast.show('LinkedIn publishing outcome is uncertain. Check your LinkedIn account.', 'error');
      } else {
        this.linkedInPublishingDraftKey = null;
        if (resultBox) {
          resultBox.innerHTML = `<p style="font-size: 11px; color: #B91C1C;">${escapeHtml(err.message)}</p>`;
        }
        Toast.show(err.message, 'error');
        if (err.status === 409) {
          await this.loadLinkedInPublishing();
        }
      }
    } finally {
      this.linkedInPublishingBusy = false;
      this.updateLinkedInPublishButton();
    }
  }

  static resetLinkedInPublishingAttempt() {
    this.linkedInPublishingUnknownOutcome = false;
    this.linkedInPublishingDraftKey = null;
    const notice = document.getElementById('linkedin-publish-uncertain-notice');
    if (notice) notice.style.display = 'none';
    const resultBox = document.getElementById('linkedin-publish-result');
    if (resultBox) resultBox.innerHTML = '';
    const confirm = document.getElementById('linkedin-publish-confirm');
    if (confirm) {
      confirm.disabled = false;
      confirm.checked = false;
    }
    const button = document.querySelector('button[onclick="SettingsPage.resetLinkedInPublishingAttempt()"]');
    if (button) button.style.display = 'none';
    this.updateLinkedInPublishButton();
  }

  static async removeLinkedInPublishingPermission() {
    const confirmed = window.confirm(
      'This removes BD_Copilot local publishing permission for your user in this workspace. ' +
      'The profile connection remains. LinkedIn is not contacted to revoke the grant. Continue?'
    );
    if (!confirmed) return;
    try {
      const result = await ApiService.removeLinkedInPublishingPermission();
      Toast.show(result.message || 'Local publishing permission removed.', 'success');
      await this.loadLinkedInPublishing();
    } catch (err) {
      Toast.show(err.message, 'error');
    }
  }

  static openImportExportDrawer() {
    const canImport = AppState.can('crm.import');
    const canExport = AppState.can('crm.export');
    DrawerManager.open({
      title: 'Data Import & Export Center',
      contentHtml: `
        <div style="display: flex; flex-direction: column; gap: 16px;">
          ${canImport ? `
            <div class="card" style="padding: 14px;">
              <h4 style="font-size: 13px; font-weight: 700; margin-bottom: 6px;">Import Companies (CSV)</h4>
              <p style="font-size: 11px; color: var(--text-muted); margin-bottom: 8px;">Duplicate checks cover website, LinkedIn URL and company code. Maximum file size is 2 MB.</p>
              <input type="file" id="import-comp-file" accept=".csv" class="form-input" style="font-size: 11px; padding: 4px;" />
              <label style="display: flex; gap: 6px; align-items: center; font-size: 11px; color: var(--text-muted); margin-top: 8px;">
                <input type="checkbox" id="import-allow-duplicates" /> Allow exact duplicates deliberately
              </label>
              <div style="display: flex; gap: 8px; margin-top: 8px;">
                <button class="btn btn-sm btn-secondary" onclick="SettingsPage.handleImport('companies', true)">Preview</button>
                <button class="btn btn-sm btn-primary" onclick="SettingsPage.handleImport('companies', false)">Upload & Import</button>
              </div>
              <div id="import-result-box-companies" style="margin-top: 10px;"></div>
            </div>

            <div class="card" style="padding: 14px;">
              <h4 style="font-size: 13px; font-weight: 700; margin-bottom: 6px;">Import Leads & Contacts (CSV)</h4>
              <p style="font-size: 11px; color: var(--text-muted); margin-bottom: 8px;">Duplicate checks cover LinkedIn URL and email address. Rows with invalid data are reported, not silently linked.</p>
              <input type="file" id="import-lead-file" accept=".csv" class="form-input" style="font-size: 11px; padding: 4px;" />
              <div style="display: flex; gap: 8px; margin-top: 8px;">
                <button class="btn btn-sm btn-secondary" onclick="SettingsPage.handleImport('leads', true)">Preview</button>
                <button class="btn btn-sm btn-primary" onclick="SettingsPage.handleImport('leads', false)">Upload & Import</button>
              </div>
              <div id="import-result-box-leads" style="margin-top: 10px;"></div>
            </div>
          ` : ''}

          ${canExport ? `
            <div class="card" style="padding: 14px;">
              <h4 style="font-size: 13px; font-weight: 700; margin-bottom: 6px;">Export Workspace Data</h4>
              <p style="font-size: 11px; color: var(--text-muted); margin-bottom: 8px;">Exports include only records from the current workspace and are logged as audit events.</p>
              <div style="display: flex; gap: 8px; margin-top: 6px; flex-wrap: wrap;">
                <a href="/api/import-export/export/companies" class="btn btn-sm btn-secondary" download>Export Companies CSV</a>
                <a href="/api/import-export/export/leads" class="btn btn-sm btn-secondary" download>Export Leads CSV</a>
                <a href="/api/import-export/export/reports" class="btn btn-sm btn-secondary" download>Export Report CSV</a>
              </div>
            </div>
          ` : ''}
        </div>
      `,
    });
  }

  static archiveState = {
    entity: 'company',
    page: 1,
    page_size: 25,
    total: 0,
    total_pages: 0,
  };
  static archiveLoadToken = 0;

  static archiveEntityLabel(entity) {
    return {
      company: 'Companies',
      lead: 'Leads',
      opportunity: 'Opportunities',
      task: 'Tasks',
      activity: 'Activities',
      goal: 'Goals',
      signal: 'Signals',
    }[entity] || entity;
  }

  static openArchiveDrawer() {
    if (!AppState.can('crm.delete')) {
      Toast.show('Your role cannot restore archived records.', 'error');
      return;
    }
    DrawerManager.open({
      title: 'Archived records',
      contentHtml: `
        <p style="font-size: 12px; color: var(--text-muted); margin-bottom: 12px;">
          Archived records are excluded from normal CRM lists. Restoring preserves the record ID, history and workspace ownership. Parent records may need to be restored first.
        </p>
        <div style="display: flex; gap: 10px; align-items: end; margin-bottom: 12px;">
          <div class="form-group" style="margin: 0; min-width: 180px;">
            <label class="form-label">Record type</label>
            <select id="archive-entity" class="form-select" onchange="SettingsPage.changeArchiveEntity(this.value)">
              ${['company', 'lead', 'opportunity', 'task', 'activity', 'goal', 'signal'].map((entity) => `<option value="${entity}" ${SettingsPage.archiveState.entity === entity ? 'selected' : ''}>${SettingsPage.archiveEntityLabel(entity)}</option>`).join('')}
            </select>
          </div>
          <button class="btn btn-secondary" type="button" onclick="SettingsPage.loadArchivedRecords()">Refresh</button>
        </div>
        <div id="archive-record-list">
          <p style="font-size: 12px; color: var(--text-muted);">Loading archived records...</p>
        </div>
      `,
    });
    SettingsPage.loadArchivedRecords();
  }

  static changeArchiveEntity(entity) {
    SettingsPage.archiveState.entity = entity;
    SettingsPage.archiveState.page = 1;
    SettingsPage.loadArchivedRecords();
  }

  static async fetchArchived(entity, page, pageSize) {
    if (entity === 'company') {
      return ApiService.getCompanies({ archived_only: 'true', page, page_size: pageSize });
    }
    if (entity === 'lead') {
      return ApiService.getLeads({ archived_only: 'true', page, page_size: pageSize });
    }
    if (entity === 'opportunity') {
      return ApiService.getOpportunities({ archived_only: 'true', page, page_size: pageSize });
    }
    if (entity === 'task') {
      return ApiService.getTasks({ archived_only: 'true', page, page_size: pageSize });
    }
    if (entity === 'activity') {
      return ApiService.getActivities({ archived_only: 'true', page, page_size: pageSize });
    }
    if (entity === 'signal') {
      return ApiService.getSignals({ archived_only: 'true', page, page_size: pageSize });
    }
    const goals = await ApiService.getGoals({ include_archived: 'true', workspace_only: 'true' });
    const archived = goals.filter((goal) => goal.status === 'archived');
    const total = archived.length;
    return {
      items: archived.slice((page - 1) * pageSize, page * pageSize),
      total,
      page,
      page_size: pageSize,
      total_pages: total ? Math.ceil(total / pageSize) : 0,
    };
  }

  static archiveName(entity, item) {
    if (entity === 'company') return item.company_name || `Company #${item.id}`;
    if (entity === 'lead') {
      return (
        item.full_name ||
        [item.first_name, item.last_name].filter(Boolean).join(' ') ||
        `Lead #${item.id}`
      );
    }
    return (
      item.title ||
      item.description ||
      item.full_name ||
      item.company_name ||
      `${SettingsPage.archiveEntityLabel(entity).replace(/s$/, '')} #${item.id}`
    );
  }

  static async loadArchivedRecords() {
    const box = document.getElementById('archive-record-list');
    if (!box) return;
    const loadToken = ++SettingsPage.archiveLoadToken;
    const { entity, page, page_size: pageSize } = SettingsPage.archiveState;
    box.innerHTML = '<p style="font-size: 12px; color: var(--text-muted);">Loading archived records...</p>';
    try {
      const result = await SettingsPage.fetchArchived(entity, page, pageSize);
      if (loadToken !== SettingsPage.archiveLoadToken) return;
      const items = ApiService.items(result);
      SettingsPage.archiveState = {
        entity,
        page: result.page || page,
        page_size: result.page_size || pageSize,
        total: result.total || 0,
        total_pages: result.total_pages || 0,
      };
      if (!items.length) {
        box.innerHTML = '<p style="font-size: 12px; color: var(--text-muted);">No archived records of this type.</p>';
        return;
      }
      box.innerHTML = `
        <div class="team-table-scroll">
          <table class="data-table">
            <thead><tr><th>Record</th><th>Archived</th><th style="text-align: right;">Action</th></tr></thead>
            <tbody>
              ${items.map((item) => `
                <tr>
                  <td><strong>${escapeHtml(SettingsPage.archiveName(entity, item))}</strong><div style="font-size: 10px; color: var(--text-muted);">#${item.id}</div></td>
                  <td style="font-size: 11px; color: var(--text-muted);">${escapeHtml(formatDateTime(item.archived_at || item.deleted_at || item.updated_at || null))}</td>
                  <td style="text-align: right;"><button class="btn btn-sm btn-secondary" type="button" onclick="SettingsPage.confirmRestoreArchived('${escapeHtml(entity)}', ${item.id})">Restore</button></td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
        ${PaginationComponent.render(SettingsPage.archiveState, 'SettingsPage.goToArchivePage', 'SettingsPage.changeArchivePageSize')}
      `;
    } catch (error) {
      if (loadToken !== SettingsPage.archiveLoadToken) return;
      box.innerHTML = `<p style="font-size: 12px; color: #DC2626;">${escapeHtml(error.message || 'Unable to load archived records.')}</p>`;
    }
  }

  static goToArchivePage(page) {
    SettingsPage.archiveState.page = Math.max(1, Number(page || 1));
    SettingsPage.loadArchivedRecords();
  }

  static changeArchivePageSize(size) {
    SettingsPage.archiveState.page_size = Number(size || 25);
    SettingsPage.archiveState.page = 1;
    SettingsPage.loadArchivedRecords();
  }

  static confirmRestoreArchived(entity, recordId) {
    const label = SettingsPage.archiveEntityLabel(entity).replace(/s$/, '');
    ModalManager.open({
      title: `Restore ${label}`,
      contentHtml: `
        <p style="font-size: 12px; color: var(--text-muted); line-height: 1.5;">
          Restore ${escapeHtml(label)} #${recordId}? Existing IDs and audit history are preserved.
          ${entity === 'company' ? 'Linked leads remain archived and must be restored individually.' : ''}
        </p>
        <div style="display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px;">
          <button class="btn btn-secondary" type="button" onclick="ModalManager.close()">Cancel</button>
          <button class="btn btn-primary" type="button" onclick="SettingsPage.restoreArchived('${escapeHtml(entity)}', ${recordId})">Restore record</button>
        </div>
      `,
    });
  }

  static async restoreArchived(entity, recordId) {
    const calls = {
      company: (id) => ApiService.restoreCompany(id),
      lead: (id) => ApiService.restoreLead(id),
      opportunity: (id) => ApiService.restoreOpportunity(id),
      task: (id) => ApiService.restoreTask(id),
      activity: (id) => ApiService.restoreActivity(id),
      goal: (id) => ApiService.restoreGoal(id),
      signal: (id) => ApiService.restoreSignal(id),
    };
    try {
      await calls[entity](recordId);
      ModalManager.close();
      Toast.show('Record restored.', 'success');
      await SettingsPage.loadArchivedRecords();
      await SettingsPage.render(App.workspaceContainer());
    } catch (error) {
      if (!showVersionConflict(error, () => SettingsPage.loadArchivedRecords())) {
        Toast.show(error.message || 'Unable to restore the record.', 'error');
      }
    }
  }

  static openDataPrivacyDrawer() {
    DrawerManager.open({
      title: 'Data & Privacy',
      contentHtml: '<div id="data-privacy-root"><p style="font-size: 11px; color: var(--text-muted);">Loading data lifecycle status...</p></div>',
    });
    SettingsPage.loadDataPrivacy();
  }

  static async loadDataPrivacy() {
    const root = document.getElementById('data-privacy-root');
    if (!root) return;
    try {
      const [exports, accountPreview] = await Promise.all([
        ApiService.getExports(),
        ApiService.getAccountDeletionPreview(),
      ]);
      let workspacePreview = null;
      if (AppState.role === 'Owner') {
        try {
          workspacePreview = await ApiService.getWorkspaceDeletionPreview();
        } catch (error) {
          workspacePreview = null;
        }
      }
      if (!document.body.contains(root)) return;
      root.innerHTML = SettingsPage.renderDataPrivacy(exports, accountPreview, workspacePreview);
    } catch (error) {
      if (!document.body.contains(root)) return;
      root.innerHTML = `<p style="font-size: 12px; color: #B91C1C;">${escapeHtml(error.message || 'Unable to load data lifecycle status.')}</p>`;
    }
  }

  static exportStatusBadge(item) {
    const labels = {
      completed: 'Ready',
      processing: 'Processing',
      failed: 'Failed',
      cancelled: 'Cancelled',
      expired: 'Expired',
    };
    return `<span class="badge badge-${item.status === 'completed' ? 'connected' : 'dnd'}">${escapeHtml(labels[item.status] || item.status)}</span>`;
  }

  static renderDataPrivacy(exports, accountPreview, workspacePreview) {
    const rows = Array.isArray(exports) ? exports : [];
    const exportRows = rows.length ? rows.map((item) => `
      <div class="data-export-row" data-export-scope="${escapeHtml(item.scope)}" style="display:flex; justify-content:space-between; gap:10px; align-items:flex-start; padding:8px 0; border-bottom:1px solid var(--border-color);">
        <div style="min-width:0;">
          <div style="font-size:11px; font-weight:700; word-break:break-all;">${escapeHtml(item.scope === 'workspace' ? 'Workspace export' : 'Account export')} · ${escapeHtml(item.export_id)}</div>
          <div style="font-size:10px; color:var(--text-muted); margin-top:3px;">Created ${escapeHtml(formatDateTime(item.created_at))}${item.expires_at ? ` · Expires ${escapeHtml(formatDateTime(item.expires_at))}` : ''}</div>
          <div style="font-size:10px; color:var(--text-muted); margin-top:2px;">${escapeHtml(JSON.stringify(item.counts || {}))}</div>
        </div>
        <div style="display:flex; flex-direction:column; gap:5px; align-items:flex-end;">
          ${SettingsPage.exportStatusBadge(item)}
          ${item.status === 'completed' ? `<button type="button" class="btn btn-sm btn-primary" onclick="SettingsPage.downloadExport('${escapeHtml(item.export_id)}')">Download</button>` : ''}
          ${item.status !== 'cancelled' && item.status !== 'expired' ? `<button type="button" class="btn btn-sm btn-secondary" onclick="SettingsPage.cancelExport('${escapeHtml(item.export_id)}')">Cancel</button>` : ''}
        </div>
      </div>
    `).join('') : '<p style="font-size:11px; color:var(--text-muted);">No exports requested yet.</p>';

    const accountRequest = accountPreview.pending_request;
    const workspaceRequest = workspacePreview && workspacePreview.pending_request;
    const workspaceDeleteEnabled = workspacePreview ? workspacePreview.deletion_enabled : false;
    const accountDeleteEnabled = accountPreview.deletion_enabled;
    const ownerWorkspaceSection = AppState.role === 'Owner' && workspacePreview ? `
      <div class="card" style="padding:14px; margin-top:14px;">
        <h4 style="font-size:13px; font-weight:700; margin-bottom:6px;">Workspace export & deletion</h4>
        <p style="font-size:11px; color:var(--text-muted); line-height:1.5;">Complete exports include workspace CRM records, history and safe integration metadata. They never include credentials or tokens. The Owner is the only role allowed to request them. Data is a point-in-time logical copy.</p>
        <div style="display:flex; gap:8px; flex-wrap:wrap; margin-top:8px;">
          <button type="button" class="btn btn-sm btn-primary" onclick="SettingsPage.createWorkspaceExport()">Create workspace export</button>
        </div>
        <div style="margin-top:12px; padding:10px; background:#FFFBEB; border-left:3px solid #F59E0B; font-size:11px; color:#92400E; line-height:1.5;">
          <strong>Deletion is staged.</strong> A request immediately restricts the workspace but permanent execution is disabled until an operator configures a grace period and approves execution. Backups are separate and are never deleted by this workflow.
        </div>
        ${workspaceRequest ? `<p style="font-size:11px; color:var(--text-muted); margin-top:8px;">Pending request ${escapeHtml(workspaceRequest.request_id)} · grace until ${workspaceRequest.grace_until ? escapeHtml(formatDateTime(workspaceRequest.grace_until)) : 'not configured'}.</p>` : ''}
        ${workspacePreview.active_hold ? `<p style="font-size:11px; color:#92400E; margin-top:8px;">An active preservation hold blocks deletion.</p>` : ''}
        ${workspacePreview.processing_export ? `<p style="font-size:11px; color:#92400E; margin-top:8px;">An export is processing; wait for it to finish.</p>` : ''}
        ${!workspaceRequest && !workspacePreview.active_hold ? `
          <div style="margin-top:12px; border-top:1px solid var(--border-color); padding-top:10px;">
            <div style="font-size:11px; font-weight:700;">Request workspace deletion</div>
            <p style="font-size:10px; color:var(--text-muted); margin:4px 0 8px;">Permanent execution remains unavailable until configured. CRM data is not deleted by this request.</p>
            <div class="form-group"><label class="form-label">Workspace name</label><input id="data-delete-workspace-confirm" class="form-input" type="text" autocomplete="off" /></div>
            <div class="form-group"><label class="form-label">Current password</label><input id="data-delete-workspace-password" class="form-input" type="password" autocomplete="current-password" /></div>
            <div class="form-group"><label class="form-label">Reason (optional)</label><input id="data-delete-workspace-reason" class="form-input" type="text" maxlength="500" /></div>
            <button type="button" class="btn btn-sm btn-secondary" onclick="SettingsPage.requestWorkspaceDeletion()">Request deletion</button>
          </div>
        ` : ''}
        ${workspaceRequest ? `<button type="button" class="btn btn-sm btn-secondary" style="margin-top:10px;" onclick="SettingsPage.cancelWorkspaceDeletion()">Cancel pending deletion</button>` : ''}
      </div>
    ` : '';
    return `
      <div style="display:flex; flex-direction:column; gap:4px;">
        <p style="font-size:11px; color:var(--text-muted); line-height:1.5;">Exports are encrypted at rest, available only to the original requester, rechecked at download time, and expire automatically. Downloads are not cacheable.</p>
        <div class="card" style="padding:14px; margin-top:8px;">
          <h4 style="font-size:13px; font-weight:700; margin-bottom:6px;">Your export history</h4>
          ${exportRows}
          <div style="display:flex; gap:8px; flex-wrap:wrap; margin-top:10px;">
            <button type="button" class="btn btn-sm btn-primary" onclick="SettingsPage.createAccountExport()">Create account export</button>
          </div>
        </div>
        <div class="card" style="padding:14px; margin-top:10px;">
          <h4 style="font-size:13px; font-weight:700; margin-bottom:6px;">Account deletion</h4>
          <p style="font-size:11px; color:var(--text-muted); line-height:1.5;">Account erasure removes personal identifiers, sessions, account tokens and personal integrations. It preserves shared CRM records and pseudonymous audit attribution. Ownership of every workspace must be transferred first.</p>
          ${accountPreview.active_hold ? `<p style="font-size:11px; color:#92400E;">An active preservation hold blocks account deletion.</p>` : ''}
          ${accountPreview.owner_memberships && accountPreview.owner_memberships.length ? `<p style="font-size:11px; color:#92400E;">Transfer ownership of these workspaces first: ${accountPreview.owner_memberships.map((item) => escapeHtml(item.workspace_name || String(item.workspace_id))).join(', ')}</p>` : ''}
          ${accountPreview.pending_request ? `<p style="font-size:11px; color:var(--text-muted);">Pending request ${escapeHtml(accountPreview.pending_request.request_id)} · grace until ${accountPreview.pending_request.grace_until ? escapeHtml(formatDateTime(accountPreview.pending_request.grace_until)) : 'not configured'}.</p>` : ''}
          ${!accountPreview.pending_request && !accountPreview.active_hold && !(accountPreview.owner_memberships || []).length ? `
            <div class="form-group"><label class="form-label">Confirm account email</label><input id="data-delete-account-email" class="form-input" type="email" autocomplete="email" /></div>
            <div class="form-group"><label class="form-label">Current password</label><input id="data-delete-account-password" class="form-input" type="password" autocomplete="current-password" /></div>
            <div class="form-group"><label class="form-label">Reason (optional)</label><input id="data-delete-account-reason" class="form-input" type="text" maxlength="500" /></div>
            <button type="button" class="btn btn-sm btn-secondary" onclick="SettingsPage.requestAccountDeletion()">Request account deletion</button>
            <p style="font-size:10px; color:var(--text-muted); margin-top:6px;">Permanent execution is ${accountDeleteEnabled ? 'enabled by deployment policy' : 'disabled until an operator configures a grace period and approval policy'}.</p>
          ` : ''}
        </div>
        ${ownerWorkspaceSection}
      </div>
    `;
  }

  static async createWorkspaceExport() {
    try {
      const result = await ApiService.requestWorkspaceExport();
      Toast.show(`Workspace export ${result.status}.`, 'success');
      await SettingsPage.loadDataPrivacy();
    } catch (error) {
      Toast.show(error.message || 'Unable to create workspace export.', 'error');
    }
  }

  static async createAccountExport() {
    try {
      const result = await ApiService.requestAccountExport();
      Toast.show(`Account export ${result.status}.`, 'success');
      await SettingsPage.loadDataPrivacy();
    } catch (error) {
      Toast.show(error.message || 'Unable to create account export.', 'error');
    }
  }

  static async downloadExport(exportId) {
    try {
      const { blob, filename } = await ApiService.downloadExport(exportId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = filename || 'bd_copilot_export.zip';
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      Toast.show('Encrypted export decrypted for download.', 'success');
    } catch (error) {
      Toast.show(error.message || 'Unable to download export.', 'error');
    }
  }

  static async cancelExport(exportId) {
    if (!window.confirm('Cancel this export and delete its encrypted artifact?')) return;
    try {
      await ApiService.cancelExport(exportId);
      Toast.show('Export cancelled.', 'success');
      await SettingsPage.loadDataPrivacy();
    } catch (error) {
      Toast.show(error.message || 'Unable to cancel export.', 'error');
    }
  }

  static async requestWorkspaceDeletion() {
    const confirmName = document.getElementById('data-delete-workspace-confirm')?.value || '';
    const password = document.getElementById('data-delete-workspace-password')?.value || '';
    const reason = document.getElementById('data-delete-workspace-reason')?.value || '';
    if (!window.confirm('Request deletion of this workspace? Access will be restricted immediately. Permanent deletion still requires an operator-approved grace period.')) return;
    try {
      await ApiService.requestWorkspaceDeletion({
        current_password: password,
        confirm_workspace_name: confirmName,
        reason,
      });
      Toast.show('Workspace deletion request recorded. Access is restricted.', 'success');
      setTimeout(() => window.location.reload(), 1200);
    } catch (error) {
      Toast.show(error.message || 'Unable to request workspace deletion.', 'error');
    }
  }

  static async cancelWorkspaceDeletion() {
    if (!window.confirm('Cancel the pending workspace deletion request and restore access?')) return;
    try {
      await ApiService.cancelWorkspaceDeletion(AppState.workspaceId);
      Toast.show('Workspace deletion request cancelled.', 'success');
      setTimeout(() => window.location.reload(), 1000);
    } catch (error) {
      Toast.show(error.message || 'Unable to cancel workspace deletion.', 'error');
    }
  }

  static async requestAccountDeletion() {
    const email = document.getElementById('data-delete-account-email')?.value || '';
    const password = document.getElementById('data-delete-account-password')?.value || '';
    const reason = document.getElementById('data-delete-account-reason')?.value || '';
    if (!window.confirm('Request permanent erasure of your account? Shared workspace CRM records will not be deleted. You will be signed out.')) return;
    try {
      await ApiService.requestAccountDeletion({
        current_password: password,
        confirm_email: email,
        reason,
      });
      Toast.show('Account deletion request recorded. You have been signed out.', 'success');
      setTimeout(() => window.location.reload(), 1200);
    } catch (error) {
      Toast.show(error.message || 'Unable to request account deletion.', 'error');
    }
  }

  static async handleImport(type, preview = false) {
    if (!AppState.can('crm.import')) {
      Toast.show('Your role cannot import records.', 'error');
      return;
    }
    const fileInput = document.getElementById(type === 'companies' ? 'import-comp-file' : 'import-lead-file');
    const resultBox = document.getElementById(`import-result-box-${type}`);
    if (!fileInput || !fileInput.files[0]) {
      Toast.show('Please select a CSV file first.', 'error');
      return;
    }
    const allowDuplicates = Boolean(document.getElementById('import-allow-duplicates')?.checked);
    if (resultBox) resultBox.innerHTML = '<p style="font-size: 11px; color: var(--text-muted);">Reading and validating CSV...</p>';

    try {
      const res = await ApiService.importFile(type, fileInput.files[0], {
        preview,
        allowDuplicates,
      });
      const summary = preview
        ? `Preview: ${res.would_import_count || 0} ready, ${res.skipped_duplicates_count || 0} duplicate(s), ${res.failed_count || 0} failed row(s).`
        : `Import ${res.success ? 'complete' : 'finished with issues'}: ${res.imported_count || 0} imported, ${res.skipped_duplicates_count || 0} duplicate(s), ${res.failed_count || 0} failed row(s).`;
      if (resultBox) {
        const rowErrors = (res.row_errors || []).map((item) => `Row ${item.row}: ${(item.errors || []).join('; ')}`);
        const rowWarnings = (res.row_warnings || []).map((item) => `Row ${item.row}: ${item.message}`);
        resultBox.innerHTML = `
          <div style="padding: 10px; border: 1px solid var(--border-color); border-left: 4px solid ${res.success ? '#10B981' : '#DC2626'}; background: #FFFFFF; font-size: 11px;">
            <strong>${escapeHtml(summary)}</strong>
            ${res.errors && res.errors.length ? `<div style="margin-top: 6px; color: #B91C1C;">${res.errors.map((error) => `<div>${escapeHtml(error)}</div>`).join('')}</div>` : ''}
            ${rowWarnings.length ? `<div style="margin-top: 6px; color: #92400E;">${rowWarnings.map((warning) => `<div>${escapeHtml(warning)}</div>`).join('')}</div>` : ''}
            ${rowErrors.length ? `<div style="margin-top: 6px; color: #B91C1C;">${rowErrors.map((error) => `<div>${escapeHtml(error)}</div>`).join('')}</div>` : ''}
          </div>
        `;
      }
      if (res.success) {
        Toast.show(preview ? 'CSV preview completed with no row errors.' : 'Import completed.', 'success');
      } else {
        Toast.show('Import validation reported row errors. Review the result details.', 'error');
      }
      if (!preview && res.success) {
        await SettingsPage.render(App.workspaceContainer());
      }
    } catch (e) {
      if (resultBox) {
        resultBox.innerHTML = `<p style="font-size: 11px; color: #DC2626;">${escapeHtml(e.message || 'Import failed.')}</p>`;
      }
      Toast.show(e.message || 'Import failed.', 'error');
    }
  }
}

window.SettingsPage = SettingsPage;
