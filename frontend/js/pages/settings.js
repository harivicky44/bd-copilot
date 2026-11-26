// Page 6: Workspace Settings
class SettingsPage {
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
      this.renderContent(container, data);
    } catch (err) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load Settings</h3>
          <p style="font-size: 12px; margin-top: 6px;">${err.message}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="SettingsPage.render(document.getElementById('main-workspace'))">Retry</button>
        </div>
      `;
    }
  }

  static renderContent(container, settings) {
    container.innerHTML = `
      <div class="page-header-block">
        <h1 class="page-main-title">Workspace Settings</h1>
        <p class="page-subtitle">Configure business development targets, service portfolio, AI preferences, and data connections.</p>
      </div>

      <div class="settings-cards-grid">
        <!-- 1. Profile -->
        <div class="settings-card" onclick="SettingsPage.openProfileDrawer()">
          <div class="settings-card-top">
            <div class="settings-card-icon">👤</div>
            <div class="settings-card-info">
              <h3>Profile</h3>
              <p>Manage your account name, email, designation, and timezone preferences.</p>
            </div>
          </div>
          <div class="settings-card-action">
            <span>Edit Profile</span>
            <span>→</span>
          </div>
        </div>

        <!-- 2. Business Goals -->
        <div class="settings-card" onclick="SettingsPage.openGoalsDrawer()">
          <div class="settings-card-top">
            <div class="settings-card-icon">🎯</div>
            <div class="settings-card-info">
              <h3>Business Goals</h3>
              <p>Configure monthly revenue target ($20k), intro calls, pilot tests, and reply targets.</p>
            </div>
          </div>
          <div class="settings-card-action">
            <span>Configure Goals</span>
            <span>→</span>
          </div>
        </div>

        <!-- 3. Target Markets -->
        <div class="settings-card" onclick="SettingsPage.openMarketsDrawer()">
          <div class="settings-card-top">
            <div class="settings-card-icon">🌍</div>
            <div class="settings-card-info">
              <h3>Target Markets</h3>
              <p>Configure priority geographic focus: United Kingdom, USA, Canada, Australia, UAE.</p>
            </div>
          </div>
          <div class="settings-card-action">
            <span>Manage Markets</span>
            <span>→</span>
          </div>
        </div>

        <!-- 4. Service Portfolio -->
        <div class="settings-card" onclick="SettingsPage.openServicesDrawer()">
          <div class="settings-card-top">
            <div class="settings-card-icon">🎬</div>
            <div class="settings-card-info">
              <h3>Service Portfolio</h3>
              <p>Configure Commercial VFX, 3D Assets, AI Production, Animation, and VR/XR offerings.</p>
            </div>
          </div>
          <div class="settings-card-action">
            <span>Edit Services</span>
            <span>→</span>
          </div>
        </div>

        <!-- 5. Pipeline Stages -->
        <div class="settings-card" onclick="SettingsPage.openStagesDrawer()">
          <div class="settings-card-top">
            <div class="settings-card-icon">📊</div>
            <div class="settings-card-info">
              <h3>Pipeline Stages</h3>
              <p>Customize CRM relationship stages, stage badges, and progression order.</p>
            </div>
          </div>
          <div class="settings-card-action">
            <span>Customize Stages</span>
            <span>→</span>
          </div>
        </div>

        <!-- 6. Nova AI Preferences -->
        <div class="settings-card" onclick="SettingsPage.openNovaAIDrawer()">
          <div class="settings-card-top">
            <div class="settings-card-icon">🤖</div>
            <div class="settings-card-info">
              <h3>Nova AI Copilot</h3>
              <p>Configure tone of voice, reasoning style, outreach drafting rules, and anti-hallucination parameters.</p>
            </div>
          </div>
          <div class="settings-card-action">
            <span>Configure AI</span>
            <span>→</span>
          </div>
        </div>

        <!-- 7. Integrations -->
        <div class="settings-card" onclick="SettingsPage.openIntegrationsDrawer()">
          <div class="settings-card-top">
            <div class="settings-card-icon">🔌</div>
            <div class="settings-card-info">
              <h3>Integrations</h3>
              <p>PostgreSQL primary database, Google Sheets sync, and LinkedIn Chrome extension readiness.</p>
            </div>
          </div>
          <div class="settings-card-action">
            <span>View Connections</span>
            <span>→</span>
          </div>
        </div>

        <!-- 8. Data Import & Export -->
        <div class="settings-card" onclick="SettingsPage.openImportExportDrawer()">
          <div class="settings-card-top">
            <div class="settings-card-icon">📁</div>
            <div class="settings-card-info">
              <h3>Data Import & Export</h3>
              <p>Import CSV/Excel leads and companies with duplicate detection; export database records.</p>
            </div>
          </div>
          <div class="settings-card-action">
            <span>Import / Export</span>
            <span>→</span>
          </div>
        </div>
      </div>
    `;
  }

  static openProfileDrawer() {
    DrawerManager.open({
      title: 'User Profile & Preferences',
      contentHtml: `
        <form onsubmit="event.preventDefault(); SettingsPage.handleSaveProfile();">
          <div class="form-group">
            <label class="form-label">Full Name</label>
            <input type="text" id="prof-name" class="form-input" value="Demo Owner" required />
          </div>
          <div class="form-group">
            <label class="form-label">Email Address</label>
            <input type="email" id="prof-email" class="form-input" value="demo.owner@example.test" required />
          </div>
          <div class="form-group">
            <label class="form-label">Designation</label>
            <input type="text" id="prof-desig" class="form-input" value="BD Director" required />
          </div>
          <div class="form-group">
            <label class="form-label">Timezone</label>
            <select id="prof-tz" class="form-select">
              <option value="Europe/London">Europe / London (GMT)</option>
              <option value="America/New_York" selected>America / New York (EST)</option>
              <option value="America/Los_Angeles">America / Los Angeles (PST)</option>
            </select>
          </div>
          <div style="text-align: right; margin-top: 20px;">
            <button type="submit" class="btn btn-primary">Save Profile</button>
          </div>
        </form>
      `
    });
  }

  static async handleSaveProfile() {
    const name = document.getElementById('prof-name').value;
    const email = document.getElementById('prof-email').value;
    const designation = document.getElementById('prof-desig').value;
    const timezone = document.getElementById('prof-tz').value;

    try {
      await ApiService.updateProfile({ name, email, designation, timezone });
      DrawerManager.close();
      Toast.show('Profile updated successfully!', 'success');
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }

  static openGoalsDrawer() {
    DrawerManager.open({
      title: 'Configure Business Goals',
      contentHtml: `
        <div style="display: flex; flex-direction: column; gap: 16px;">
          <p style="font-size: 12px; color: var(--text-muted);">
            Goals are dynamically calculated across Mission Control and Performance Reports.
          </p>

          <div class="form-group">
            <label class="form-label">Monthly Revenue Target ($ USD)</label>
            <input type="number" id="goal-rev-input" class="form-input" value="20000" />
          </div>
          <div class="form-group">
            <label class="form-label">Weekly Intro Calls Target</label>
            <input type="number" id="goal-intro-input" class="form-input" value="4" />
          </div>
          <div class="form-group">
            <label class="form-label">Monthly Test Projects Target</label>
            <input type="number" id="goal-test-input" class="form-input" value="1" />
          </div>
          <div class="form-group">
            <label class="form-label">Target Response Rate (%)</label>
            <input type="number" id="goal-reply-input" class="form-input" value="40" />
          </div>
          <div style="text-align: right;">
            <button class="btn btn-primary" onclick="SettingsPage.handleSaveGoals()">Save Goals</button>
          </div>
        </div>
      `
    });
  }

  static async handleSaveGoals() {
    const rev = parseFloat(document.getElementById('goal-rev-input').value) || 20000;
    try {
      await ApiService.updateGoal(3, { target_value: rev });
      DrawerManager.close();
      Toast.show('Business Goals updated!', 'success');
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }

  static openMarketsDrawer() {
    DrawerManager.open({
      title: 'Target Markets & Regions',
      contentHtml: `
        <div style="display: flex; flex-direction: column; gap: 14px;">
          <p style="font-size: 12px; color: var(--text-muted);">Configured active markets for outreach ranking and radar signals:</p>
          <div class="market-tags-grid">
            <div class="market-tag-item">🇬🇧 United Kingdom</div>
            <div class="market-tag-item">🇺🇸 United States</div>
            <div class="market-tag-item">🇨🇦 Canada</div>
            <div class="market-tag-item">🇦🇺 Australia</div>
            <div class="market-tag-item">🇦🇪 UAE</div>
          </div>
        </div>
      `
    });
  }

  static openServicesDrawer() {
    DrawerManager.open({
      title: 'VFX & Creative Service Portfolio',
      contentHtml: `
        <div class="service-checklist">
          <div class="service-check-row">
            <div>
              <strong>Commercial VFX</strong>
              <div style="font-size: 11px; color: var(--text-muted);">Compositing, Roto, Paint & Clean-up</div>
            </div>
            <span class="badge badge-active">Active</span>
          </div>
          <div class="service-check-row">
            <div>
              <strong>3D Asset Creation</strong>
              <div style="font-size: 11px; color: var(--text-muted);">2D Asset, 3D Asset, LookDev & Texturing</div>
            </div>
            <span class="badge badge-active">Active</span>
          </div>
          <div class="service-check-row">
            <div>
              <strong>AI Production</strong>
              <div style="font-size: 11px; color: var(--text-muted);">AI Commercials, AI Product Films, Hybrid Production</div>
            </div>
            <span class="badge badge-active">Active</span>
          </div>
          <div class="service-check-row">
            <div>
              <strong>Animation & VR/XR</strong>
              <div style="font-size: 11px; color: var(--text-muted);">2D Cel Animation, Character Animation & Real-Time Assets</div>
            </div>
            <span class="badge badge-active">Active</span>
          </div>
        </div>
      `
    });
  }

  static openStagesDrawer() {
    DrawerManager.open({
      title: 'CRM Pipeline Stages',
      contentHtml: `
        <div style="display: flex; flex-direction: column; gap: 8px;">
          <div class="action-item-row" style="background: #FFFFFF;"><span>1. Connected</span><span class="badge badge-connected">Connected</span></div>
          <div class="action-item-row" style="background: #FFFFFF;"><span>2. In Conversation</span><span class="badge badge-in-conversation">In Conversation</span></div>
          <div class="action-item-row" style="background: #FFFFFF;"><span>3. Follow-up</span><span class="badge badge-follow-up">Follow-up</span></div>
          <div class="action-item-row" style="background: #FFFFFF;"><span>4. Prospects</span><span class="badge badge-prospects">Prospects</span></div>
          <div class="action-item-row" style="background: #FFFFFF;"><span>5. Connection Pending</span><span class="badge badge-connection_pending">Pending</span></div>
          <div class="action-item-row" style="background: #FFFFFF;"><span>6. DND / No Benefit</span><span class="badge badge-dnd">DND</span></div>
        </div>
      `
    });
  }

  static openNovaAIDrawer() {
    DrawerManager.open({
      title: 'Nova AI Copilot Preferences',
      contentHtml: `
        <div style="display: flex; flex-direction: column; gap: 14px;">
          <div class="form-group">
            <label class="form-label">AI Persona & Tone</label>
            <select class="form-select">
              <option selected>Executive, Professional & Consultative</option>
              <option>Casual & High Energy</option>
              <option>Direct & Technical</option>
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">Anti-Hallucination Policy</label>
            <div style="font-size: 12px; color: var(--text-muted); padding: 10px; background: #F8FAFC; border-radius: var(--radius-md); border: 1px solid var(--border-light);">
              Strictly enabled. Nova references only verified PostgreSQL database entities, signals, and interaction history.
            </div>
          </div>
        </div>
      `
    });
  }

  static openIntegrationsDrawer() {
    DrawerManager.open({
      title: 'Database & Service Integrations',
      contentHtml: `
        <div style="display: flex; flex-direction: column; gap: 12px;">
          <div class="service-check-row">
            <div>
              <strong>PostgreSQL Database</strong>
              <div style="font-size: 11px; color: var(--text-muted);">Primary production source of truth</div>
            </div>
            <span class="badge badge-active">Connected</span>
          </div>

          <div class="service-check-row">
            <div>
              <strong>Google Sheets Sync API</strong>
              <div style="font-size: 11px; color: var(--text-muted);">Import/Export bidirectional sync endpoint</div>
            </div>
            <span class="badge badge-in-conversation">API Ready</span>
          </div>

          <div class="service-check-row">
            <div>
              <strong>LinkedIn Chrome Extension</strong>
              <div style="font-size: 11px; color: var(--text-muted);">Backend endpoints prepared for 1-click lead capture</div>
            </div>
            <span class="badge badge-in-conversation">Endpoints Active</span>
          </div>
        </div>
      `
    });
  }

  static openImportExportDrawer() {
    DrawerManager.open({
      title: 'Data Import & Export Center',
      contentHtml: `
        <div style="display: flex; flex-direction: column; gap: 16px;">
          <div class="card" style="padding: 14px;">
            <h4 style="font-size: 13px; font-weight: 700; margin-bottom: 6px;">Import Companies (CSV)</h4>
            <p style="font-size: 11px; color: var(--text-muted); margin-bottom: 8px;">
              Automatic duplicate checking on Website, LinkedIn URL, and Company Code.
            </p>
            <input type="file" id="import-comp-file" accept=".csv" class="form-input" style="font-size: 11px; padding: 4px;" />
            <button class="btn btn-sm btn-primary" style="margin-top: 8px;" onclick="SettingsPage.handleImport('companies')">Upload & Import</button>
          </div>

          <div class="card" style="padding: 14px;">
            <h4 style="font-size: 13px; font-weight: 700; margin-bottom: 6px;">Import Leads & Contacts (CSV)</h4>
            <p style="font-size: 11px; color: var(--text-muted); margin-bottom: 8px;">
              Automatic duplicate checking on LinkedIn URL and Email address.
            </p>
            <input type="file" id="import-lead-file" accept=".csv" class="form-input" style="font-size: 11px; padding: 4px;" />
            <button class="btn btn-sm btn-primary" style="margin-top: 8px;" onclick="SettingsPage.handleImport('leads')">Upload & Import</button>
          </div>

          <div class="card" style="padding: 14px;">
            <h4 style="font-size: 13px; font-weight: 700; margin-bottom: 6px;">Export Full Database</h4>
            <div style="display: flex; gap: 8px; margin-top: 6px;">
              <a href="/api/import-export/export/companies" class="btn btn-sm btn-secondary" download>Export Companies CSV</a>
              <a href="/api/import-export/export/leads" class="btn btn-sm btn-secondary" download>Export Leads CSV</a>
            </div>
          </div>
        </div>
      `
    });
  }

  static async handleImport(type) {
    const fileInput = document.getElementById(type === 'companies' ? 'import-comp-file' : 'import-lead-file');
    if (!fileInput || !fileInput.files[0]) {
      Toast.show('Please select a CSV file first', 'error');
      return;
    }

    try {
      const res = await ApiService.importFile(type, fileInput.files[0]);
      Toast.show(`Import complete! Imported: ${res.imported_count}, Skipped Duplicates: ${res.skipped_duplicates_count}`, 'success');
      DrawerManager.close();
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }
}

window.SettingsPage = SettingsPage;
