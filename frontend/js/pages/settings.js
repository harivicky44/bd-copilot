// Workspace settings, personal profile, goals and honest integration status.
class SettingsPage {
  static currentSettings = null;

  static async render(container) {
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

    const cards = [
      this.settingsCard({
        icon: '👤',
        title: 'Profile',
        description: 'Manage your own name, email, designation and timezone preferences.',
        action: 'Edit profile',
        onclick: 'SettingsPage.openProfileDrawer()',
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
        description: 'Nova currently produces deterministic draft templates. No external model provider is connected.',
        action: 'View Nova status',
        onclick: 'SettingsPage.openNovaAIDrawer()',
      }),
      this.settingsCard({
        icon: '🔌',
        title: 'Integrations',
        description: 'Read the real connection state for the database, Google Sheets and LinkedIn.',
        action: 'View connections',
        onclick: 'SettingsPage.openIntegrationsDrawer()',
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
            <input type="email" id="prof-email" class="form-input" value="${escapeHtml(profile.email || '')}" required />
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
    const email = document.getElementById('prof-email').value.trim();
    const designation = document.getElementById('prof-desig').value.trim();
    const timezone = document.getElementById('prof-tz').value;

    try {
      const result = await ApiService.updateProfile({ name, email, designation, timezone });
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
          await ApiService.updateGoal(parseInt(input.dataset.goalId, 10), { target_value: value });
        }
      }
      DrawerManager.close();
      Toast.show('Business goals updated.', 'success');
      await SettingsPage.render(App.workspaceContainer());
    } catch (error) {
      Toast.show(error.message || 'Unable to update goals.', 'error');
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
              <div style="font-size: 11px; color: var(--text-muted);">OpenAI, Anthropic and Gemini adapters are not configured</div>
            </div>
            <span class="badge badge-dnd">Not connected</span>
          </div>
          <div class="service-check-row">
            <div>
              <strong>Provider / model selection</strong>
              <div style="font-size: 11px; color: var(--text-muted);">Workspace AI settings are not implemented in this slice</div>
            </div>
            <span class="badge badge-no_benefit">Unavailable</span>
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
      `,
    });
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

          <div class="service-check-row">
            <div>
              <strong>Google Sheets</strong>
              <div style="font-size: 11px; color: var(--text-muted);">OAuth sync is not configured; no spreadsheet is connected</div>
            </div>
            <span class="badge badge-dnd">Not connected</span>
          </div>

          <div class="service-check-row">
            <div>
              <strong>LinkedIn</strong>
              <div style="font-size: 11px; color: var(--text-muted);">No official API access granted. Manual CRM entry only; no extension or scraping.</div>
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
          A connection is shown only after its OAuth flow and a real API check succeed. No credentials are stored in this frontend.
        </p>
      `,
    });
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
              <button class="btn btn-sm btn-primary" style="margin-top: 8px;" onclick="SettingsPage.handleImport('companies')">Upload & Import</button>
            </div>

            <div class="card" style="padding: 14px;">
              <h4 style="font-size: 13px; font-weight: 700; margin-bottom: 6px;">Import Leads & Contacts (CSV)</h4>
              <p style="font-size: 11px; color: var(--text-muted); margin-bottom: 8px;">Duplicate checks cover LinkedIn URL and email address. Rows with invalid data are reported, not silently linked.</p>
              <input type="file" id="import-lead-file" accept=".csv" class="form-input" style="font-size: 11px; padding: 4px;" />
              <button class="btn btn-sm btn-primary" style="margin-top: 8px;" onclick="SettingsPage.handleImport('leads')">Upload & Import</button>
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

  static async handleImport(type) {
    if (!AppState.can('crm.import')) {
      Toast.show('Your role cannot import records.', 'error');
      return;
    }
    const fileInput = document.getElementById(type === 'companies' ? 'import-comp-file' : 'import-lead-file');
    if (!fileInput || !fileInput.files[0]) {
      Toast.show('Please select a CSV file first.', 'error');
      return;
    }

    try {
      const res = await ApiService.importFile(type, fileInput.files[0]);
      const errors = res.errors && res.errors.length ? ` ${res.errors.length} row error(s) reported.` : '';
      const warnings = res.warnings && res.warnings.length ? ` ${res.warnings.length} possible duplicate warning(s).` : '';
      Toast.show(`Import complete. Imported: ${res.imported_count}, skipped duplicates: ${res.skipped_duplicates_count}.${errors}${warnings}`, 'success');
      DrawerManager.close();
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }
}

window.SettingsPage = SettingsPage;
