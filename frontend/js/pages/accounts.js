// Page 3: Accounts / Account Workspace
class AccountsPage {
  static selectedCompanyId = 1;
  static currentTab = 'overview';

  static async render(container, params = {}) {
    if (params.id) {
      this.selectedCompanyId = parseInt(params.id);
    }

    NovaCopilotComponent.setContext('accounts', this.selectedCompanyId);

    container.innerHTML = `
      <div style="padding: 40px; text-align: center; color: var(--text-muted);">
        <svg style="animation: spin 1s linear infinite;" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        <p style="margin-top: 10px; font-size: 13px;">Loading Account Workspace...</p>
      </div>
    `;

    try {
      const companies = await ApiService.getCompanies();
      if (!companies.length) {
        this.renderEmpty(container);
        return;
      }
      let selected = companies.find(c => c.id === this.selectedCompanyId);
      if (!selected) {
        selected = companies[0];
        this.selectedCompanyId = selected.id;
      }

      const detail = await ApiService.getCompanyDetail(this.selectedCompanyId);
      NovaCopilotComponent.setContext('accounts', detail.id);
      this.renderSplitView(container, companies, detail);
    } catch (err) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load Accounts</h3>
          <p style="font-size: 12px; margin-top: 6px;">${escapeHtml(err.message)}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="AccountsPage.render(App.workspaceContainer())">Retry</button>
        </div>
      `;
    }
  }

  static renderEmpty(container) {
    container.innerHTML = `
      <div class="page-header-block">
        <h1 class="page-main-title">Accounts</h1>
        <p class="page-subtitle">Manage target studios and their decision makers.</p>
      </div>
      <div class="card">
        <div class="card-body team-empty-state">
          <h3>No accounts in this workspace</h3>
          <p>Create a target studio or import a permitted CSV to begin.</p>
          ${AppState.canCreateCrm
            ? '<button class="btn btn-primary" type="button" style="margin-top: 14px;" onclick="AccountsPage.openNewAccountModal()">Create account</button>'
            : '<p style="margin-top: 12px; font-size: 11px;">Your role is read-only in this workspace.</p>'}
        </div>
      </div>
    `;
  }

  static healthLabel(score) {
    if (score === null || score === undefined || score === '') {
      return { label: 'Not assessed', color: '#64748B' };
    }
    const value = Number(score);
    if (Number.isNaN(value)) return { label: 'Not assessed', color: '#64748B' };
    if (value >= 80) return { label: 'Excellent', color: '#10B981' };
    if (value >= 60) return { label: 'Good', color: '#2563EB' };
    if (value >= 40) return { label: 'At risk', color: '#D97706' };
    return { label: 'Needs attention', color: '#DC2626' };
  }

  static avatarMarkup(name, url, className) {
    const safe = safeUrl(url);
    if (safe) return `<img src="${escapeHtml(safe)}" class="${className}" alt="" />`;
    return `<span class="${className} avatar-initials" aria-hidden="true">${escapeHtml(initialsFor(name))}</span>`;
  }

  static normalizeStage(stage) {
    return String(stage || '').toLowerCase().replace(/[\s-]+/g, '_');
  }

  static renderSplitView(container, companies, company) {
    const health = this.healthLabel(company.account_health_score);
    const hasHealth = company.account_health_score !== null && company.account_health_score !== undefined && company.account_health_score !== '';
    const healthScore = hasHealth ? Number(company.account_health_score) : null;
    const locationParts = [company.city, company.country].filter(Boolean);
    const locationText = locationParts.length ? locationParts.join(', ') : 'Location not recorded';
    this.currentCompany = company;
    container.innerHTML = `
      <div class="split-workspace-layout">
        <!-- Left Master Account List -->
        <div class="master-list-panel">
          <div class="master-list-header">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
              <h3 class="master-list-title" style="margin: 0;">All Accounts</h3>
              ${AppState.canCreateCrm
                ? '<button class="btn btn-sm btn-primary" onclick="AccountsPage.openNewAccountModal()">+ New</button>'
                : ''}
            </div>
            <input type="text" class="master-search-input" placeholder="Search accounts..." oninput="AccountsPage.filterAccountsList(this.value)" />
          </div>

          <div class="master-items-scroll" id="accounts-list-scroll">
            ${companies.map(c => `
              <div class="master-item-row ${c.id === company.id ? 'selected' : ''}" onclick="AccountsPage.selectAccount(${c.id})">
                <div class="company-logo-badge" style="width: 38px; height: 38px; font-size: 13px;">
                  ${escapeHtml((c.company_code || c.company_name || '?').substring(0, 3).toLowerCase())}
                </div>
                <div class="master-item-info">
                  <div class="master-item-name">${escapeHtml(c.company_name)}</div>
                  <div class="master-item-sub">${escapeHtml([c.city, c.country].filter(Boolean).join(', ') || 'Location not recorded')} • <span style="color: ${c.priority === 'High' ? '#DC2626' : '#D97706'}; font-weight: 700;">${escapeHtml(c.priority || 'No priority')}</span></div>
                </div>
              </div>
            `).join('')}
          </div>
        </div>

        <!-- Right Account Workspace Center -->
        <div class="detail-workspace-panel">
          <!-- Company Header Card -->
          <div class="lead-header-card">
            <div style="margin-bottom: 12px;">
              <a href="#mission-control" style="font-size: 11px; font-weight: 700; color: var(--text-muted); display: flex; align-items: center; gap: 4px;">
                <span>← Back to Accounts</span>
              </a>
            </div>

            <div class="company-header-card" style="padding: 0; border: none; box-shadow: none;">
              <div class="company-profile-summary">
                <div class="company-logo-badge">
                  ${escapeHtml((company.company_code || 'acct').substring(0, 3).toLowerCase())}
                </div>
                <div class="company-identity-info">
                  <div class="company-title-row">
                    <span class="company-name-heading">${escapeHtml(company.company_name)}</span>
                    ${company.priority ? `<span class="badge badge-high-priority">${escapeHtml(company.priority)} Priority</span>` : '<span class="badge badge-dnd">No priority recorded</span>'}
                  </div>

                  <div style="display: flex; align-items: center; gap: 10px; font-size: 12px; color: var(--text-muted); margin: 2px 0;">
                    <span>Company Code:</span>
                    ${AppState.can('crm.update')
                      ? `<span class="company-code-badge" title="Click to edit company code" onclick="AccountsPage.editCompanyCodeModal(${company.id})">
                          ${escapeHtml(company.company_code || 'SET CODE')} ✎
                        </span>`
                      : `<span class="company-code-badge" title="Your role cannot edit company codes">${escapeHtml(company.company_code || 'NO CODE')}</span>`}
                    <span>•</span>
                    <span>${escapeHtml(company.industry || 'Industry not recorded')}</span>
                  </div>

                  <div class="company-meta-links">
                    <span>📍 ${escapeHtml(locationText)}</span>
                    ${safeUrl(company.website)
                      ? `<a href="${escapeHtml(safeUrl(company.website))}" target="_blank" rel="noopener noreferrer">🌐 ${escapeHtml(company.website.replace('https://', '').replace('http://', ''))}</a>`
                      : '<span>🌐 No website recorded</span>'}
                    ${safeUrl(company.linkedin_url)
                      ? `<a href="${escapeHtml(safeUrl(company.linkedin_url))}" target="_blank" rel="noopener noreferrer">💼 LinkedIn</a>`
                      : '<span>💼 No LinkedIn URL</span>'}
                  </div>
                </div>
              </div>

              <!-- Account Health Score Radial -->
              <div class="health-score-badge">
                <div class="health-circle" style="--score-pct: ${hasHealth ? healthScore : 0}; background: conic-gradient(${health.color} calc(var(--score-pct) * 1%), #E2E8F0 0);">
                  <span class="health-score-val">${hasHealth ? `${healthScore}%` : '—'}</span>
                </div>
                <div>
                  <div style="font-size: 12px; font-weight: 700; color: ${health.color};">${escapeHtml(health.label)}</div>
                  <div style="color: var(--text-muted); font-size: 12px;">${hasHealth ? 'Stored score' : 'No score recorded'}</div>
                  <a href="javascript:void(0)" onclick="Toast.show('Account health is a stored workspace value. It is not calculated from CRM activity or externally verified.', 'info')" style="font-size: 11px; font-weight: 600;">View details →</a>
                </div>
              </div>
            </div>

            <!-- Workspace Tabs -->
            <div class="tabs-nav" style="margin-top: 16px; margin-bottom: 0;">
              <button class="tab-btn ${this.currentTab === 'overview' ? 'active' : ''}" onclick="AccountsPage.setSubTab('overview')">Overview</button>
              <button class="tab-btn ${this.currentTab === 'decision_makers' ? 'active' : ''}" onclick="AccountsPage.setSubTab('decision_makers')">Decision Makers <span class="tab-count">${company.decision_makers.length}</span></button>
              <button class="tab-btn ${this.currentTab === 'opportunities' ? 'active' : ''}" onclick="AccountsPage.setSubTab('opportunities')">Opportunities <span class="tab-count">${company.opportunities.length}</span></button>
              <button class="tab-btn ${this.currentTab === 'timeline' ? 'active' : ''}" onclick="AccountsPage.setSubTab('timeline')">Activity Timeline</button>
              <button class="tab-btn ${this.currentTab === 'notes' ? 'active' : ''}" onclick="AccountsPage.setSubTab('notes')">Notes</button>
            </div>
          </div>

          <!-- Dynamic Tab Content -->
          <div id="account-tab-content">
            ${this.renderTabContent(company)}
          </div>
        </div>
      </div>
    `;
  }

  static renderTabContent(company) {
    if (this.currentTab === 'decision_makers') {
      return `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Decision Makers at ${escapeHtml(company.company_name)}</h3>
            ${AppState.canCreateCrm
              ? `<button class="btn btn-sm btn-primary" onclick="RelationshipsPage.openNewLeadModal(${company.id})">+ Add Contact</button>`
              : ''}
          </div>
          <div class="card-body" style="padding: 0;">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Designation</th>
                  <th>Department</th>
                  <th>LinkedIn</th>
                  <th>Stage</th>
                </tr>
              </thead>
              <tbody>
                ${company.decision_makers.map(dm => `
                  <tr onclick="window.location.hash='#relationships?id=${dm.id}'" style="cursor: pointer;">
                    <td>
                      <div class="dm-profile-cell">
                        ${this.avatarMarkup(dm.full_name, dm.avatar, 'dm-avatar-sm')}
                        <span class="dm-name-link">${escapeHtml(dm.full_name)}</span>
                      </div>
                    </td>
                    <td>${escapeHtml(dm.designation)}</td>
                    <td>${escapeHtml(dm.department || 'Not recorded')}</td>
                    <td>${safeUrl(dm.linkedin_url)
                      ? `<a href="${escapeHtml(safeUrl(dm.linkedin_url))}" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()">View Profile</a>`
                      : '<span style="color: var(--text-subtle); font-size: 11px;">Not recorded</span>'}</td>
                    <td><span class="badge badge-${this.normalizeStage(dm.relationship_stage)}">${escapeHtml(dm.relationship_stage || 'Not recorded')}</span></td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>
      `;
    }

    if (this.currentTab === 'opportunities') {
      return `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Active Opportunities</h3>
            ${AppState.canCreateCrm
              ? `<button class="btn btn-sm btn-primary" onclick="AccountsPage.openAddOpportunityModal(${company.id})">+ Add Opportunity</button>`
              : ''}
          </div>
          <div class="card-body">
            ${company.opportunities.length === 0
              ? '<p style="color: var(--text-muted); font-size: 13px;">No opportunities recorded for this account.</p>'
              : `<div style="display: flex; flex-direction: column; gap: 12px;">
                  ${company.opportunities.map(o => `
                    <div class="top-opp-card">
                      <div class="top-opp-left">
                        <div class="top-opp-rank">$</div>
                        <div>
                          <div class="top-opp-title">${escapeHtml(o.title)}</div>
                          <div class="top-opp-brief">${escapeHtml(o.opportunity_type)} (${escapeHtml(o.subtype || 'General')}) • Value: ${escapeHtml(formatMoney(o.estimated_value))} • Stage: <strong>${escapeHtml(o.stage || 'Not recorded')}</strong>${o.probability === null || o.probability === undefined ? ' • Probability: not assessed' : ` (Prob: ${Number(o.probability)}%)`}</div>
                        </div>
                      </div>
                      <span class="badge badge-active">${escapeHtml(o.status || 'Status not recorded')}</span>
                    </div>
                  `).join('')}
                </div>`}
          </div>
        </div>
      `;
    }

    if (this.currentTab === 'timeline') {
      const activities = company.activities || [];
      return `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Activity Timeline</h3>
          </div>
          <div class="card-body">
            ${activities.length === 0
              ? '<p style="color: var(--text-muted); font-size: 13px;">No activities recorded for this account.</p>'
              : `<div class="activity-timeline">
                  ${activities.map((activity) => `
                    <div class="timeline-event-item">
                      <div class="timeline-event-dot"><span style="font-size: 9px; color: var(--primary);">●</span></div>
                      <div class="timeline-event-card">
                        <div class="timeline-event-top">
                          <span class="timeline-event-title">${escapeHtml(activity.subject || activity.activity_type)}</span>
                          <span class="timeline-event-time">${escapeHtml(formatDateTime(activity.activity_date))}</span>
                        </div>
                        <p class="timeline-event-desc">${escapeHtml(activity.description)}</p>
                      </div>
                    </div>
                  `).join('')}
                </div>`}
          </div>
        </div>
      `;
    }

    if (this.currentTab === 'notes') {
      return `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Account Notes</h3>
          </div>
          <div class="card-body">
            <p style="font-size: 13px; line-height: 1.6; color: var(--text-main); white-space: pre-wrap;">
              ${escapeHtml(company.company_description || company.ai_summary || 'No account description or notes recorded.')}
            </p>
          </div>
        </div>
      `;
    }

    // Default Overview Tab
    return `
      <!-- Company Summary Card -->
      <div class="card" style="background: linear-gradient(135deg, rgba(99, 102, 241, 0.03) 0%, rgba(139, 92, 246, 0.03) 100%); margin-bottom: 16px;">
        <div class="card-body">
          <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px;">
            <strong style="font-size: 13px;">Company Summary</strong>
            <span style="font-size: 11px; color: var(--text-subtle);">Stored account record</span>
          </div>
          <p style="font-size: 13px; color: var(--text-muted); line-height: 1.5;">
            ${company.ai_summary
              ? escapeHtml(company.ai_summary)
              : company.company_description
                ? escapeHtml(company.company_description)
                : 'No company summary has been recorded. Add notes or permitted research to this account.'}
          </p>
        </div>
      </div>

      <!-- 2-Column Fit Assessment & Top Opportunities -->
      <div class="account-overview-grid">
        <!-- Business Fit Assessment -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Business Fit Assessment</h3>
          </div>
          <div class="card-body" style="padding: 0;">
            ${company.assessment_note ? `<p style="font-size: 11px; color: var(--text-muted); padding: 10px 14px 0; margin: 0;">${escapeHtml(company.assessment_note)}</p>` : ''}
            <table class="fit-matrix-table">
              <thead>
                <tr>
                  <th>Service</th>
                  <th>Recorded Evidence</th>
                </tr>
              </thead>
              <tbody>
                ${company.fit_matrix.length === 0
                  ? '<tr><td colspan="2" style="text-align: center; color: var(--text-muted); font-size: 12px; padding: 20px;">Insufficient CRM evidence for a service assessment.</td></tr>'
                  : company.fit_matrix.map(row => `
                    <tr>
                      <td>
                        <div class="fit-service-name">${escapeHtml(row.service)}</div>
                        <div style="font-size: 10px; color: var(--text-subtle);">${escapeHtml(row.rationale || '')}</div>
                      </td>
                      <td style="text-align: right; white-space: nowrap;">
                        <span class="fit-score-val">${Number(row.opportunity_count || 0)} opp.</span>
                        <div style="font-size: 10px; color: var(--text-subtle);">${Number(row.open_opportunity_count || 0)} active</div>
                      </td>
                    </tr>
                  `).join('')}
              </tbody>
            </table>
          </div>
        </div>

        <!-- Top Opportunity Areas -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Top Recorded Opportunities</h3>
            <a href="javascript:void(0)" onclick="AccountsPage.setSubTab('opportunities')" style="font-size: 11px; font-weight: 700;">View All Opportunities →</a>
          </div>
          <div class="card-body">
            <div class="top-opps-list">
              ${company.top_opportunity_areas.length === 0
                ? '<p style="color: var(--text-muted); font-size: 12px; padding: 10px 0;">No opportunities recorded for this account.</p>'
                : company.top_opportunity_areas.map(opp => `
                  <div class="top-opp-card">
                    <div class="top-opp-left">
                      <div class="top-opp-rank">${escapeHtml(opp.rank)}</div>
                      <div>
                        <div class="top-opp-title">${escapeHtml(opp.title)}</div>
                        <div class="top-opp-brief">${escapeHtml(opp.brief || '')} • ${escapeHtml(formatMoney(opp.estimated_value))}</div>
                      </div>
                    </div>
                    <span class="top-opp-fit-badge">${escapeHtml(opp.status || 'No status')}</span>
                  </div>
                `).join('')}
            </div>
          </div>
        </div>
      </div>

      <!-- Key Decision Makers Table Preview -->
      <div class="card" style="margin-top: 16px;">
        <div class="card-header">
          <h3 class="card-title">Key Decision Makers</h3>
          <a href="javascript:void(0)" onclick="AccountsPage.setSubTab('decision_makers')" style="font-size: 11px; font-weight: 700;">View All Decision Makers →</a>
        </div>
        <div class="card-body" style="padding: 0;">
          <table class="data-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Designation</th>
                <th>Department</th>
                <th>LinkedIn</th>
                <th>Stage</th>
              </tr>
            </thead>
            <tbody>
              ${company.decision_makers.slice(0, 4).map(dm => `
                <tr onclick="window.location.hash='#relationships?id=${dm.id}'" style="cursor: pointer;">
                  <td>
                    <div class="dm-profile-cell">
                      ${this.avatarMarkup(dm.full_name, dm.avatar, 'dm-avatar-sm')}
                      <span class="dm-name-link">${escapeHtml(dm.full_name)}</span>
                    </div>
                  </td>
                  <td>${escapeHtml(dm.designation)}</td>
                  <td>${escapeHtml(dm.department || 'Not recorded')}</td>
                  <td>${safeUrl(dm.linkedin_url)
                    ? `<a href="${escapeHtml(safeUrl(dm.linkedin_url))}" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()">Profile</a>`
                    : '<span style="color: var(--text-subtle); font-size: 11px;">—</span>'}</td>
                  <td><span class="badge badge-${this.normalizeStage(dm.relationship_stage)}">${escapeHtml(dm.relationship_stage || 'Not recorded')}</span></td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>

      <!-- Key Account Metadata -->
      <div class="card" style="margin-top: 16px;">
        <div class="card-header">
          <h3 class="card-title">Key Account Information</h3>
        </div>
        <div class="card-body">
          <div class="account-info-grid">
            <div class="account-info-item">
              <span class="info-item-label">Founded</span>
              <span class="info-item-val">${escapeHtml(company.founded_year || '—')}</span>
            </div>
            <div class="account-info-item">
              <span class="info-item-label">Company Size</span>
              <span class="info-item-val">${escapeHtml(company.company_size || '—')}</span>
            </div>
            <div class="account-info-item">
              <span class="info-item-label">Headquarters</span>
              <span class="info-item-val">${escapeHtml(company.headquarters || [company.city, company.country].filter(Boolean).join(', ') || '—')}</span>
            </div>
            <div class="account-info-item">
              <span class="info-item-label">Primary Industry</span>
              <span class="info-item-val">${escapeHtml(company.industry || '—')}</span>
            </div>
            <div class="account-info-item">
              <span class="info-item-label">Outsourcing Model</span>
              <span class="info-item-val">${escapeHtml(company.outsourcing_model || '—')}</span>
            </div>
            <div class="account-info-item">
              <span class="info-item-label">Preferred Regions</span>
              <span class="info-item-val">${escapeHtml(company.preferred_regions || '—')}</span>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  static selectAccount(companyId) {
    this.selectedCompanyId = companyId;
    this.render(App.workspaceContainer(), { id: companyId });
  }

  static filterAccountsList(query) {
    const needle = String(query || '').trim().toLowerCase();
    document.querySelectorAll('#accounts-list-scroll .master-item-row').forEach((row) => {
      row.style.display = !needle || row.textContent.toLowerCase().includes(needle) ? '' : 'none';
    });
  }

  static setSubTab(tab) {
    this.currentTab = tab;
    this.render(App.workspaceContainer(), { id: this.selectedCompanyId });
  }

  static editCompanyCodeModal(companyId) {
    const company = this.currentCompany && this.currentCompany.id === companyId ? this.currentCompany : null;
    const currentCode = company ? company.company_code || '' : '';
    ModalManager.open({
      title: 'Edit Company Code',
      contentHtml: `
        <form onsubmit="event.preventDefault(); AccountsPage.handleSaveCompanyCode(${companyId});">
          <p style="font-size: 12px; color: var(--text-muted); margin-bottom: 12px;">
            The Company Code is used for internal tracking and short referencing (e.g. CSA, ETC001, FS01).
          </p>
          <div class="form-group">
            <label class="form-label">Company Code</label>
            <input type="text" id="edit-comp-code-input" class="form-input" value="${escapeHtml(currentCode)}" required />
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Update Code</button>
          </div>
        </form>
      `
    });
  }

  static async handleSaveCompanyCode(companyId) {
    if (!AppState.can('crm.update')) {
      Toast.show('Your role cannot edit company codes.', 'error');
      return;
    }
    const code = document.getElementById('edit-comp-code-input').value.trim();
    try {
      await ApiService.updateCompany(companyId, { company_code: code });
      ModalManager.close();
      Toast.show(`Company Code updated to "${code}"!`, 'success');
      this.render(App.workspaceContainer(), { id: companyId });
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }

  static openAddOpportunityModal(companyId) {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot create opportunities.', 'error');
      return;
    }
    ModalManager.open({
      title: 'Add New Business Opportunity',
      contentHtml: `
        <form onsubmit="event.preventDefault(); AccountsPage.handleSaveOpportunity(${companyId});">
          <div class="form-group">
            <label class="form-label">Opportunity Title</label>
            <input type="text" id="opp-title" class="form-input" placeholder="e.g. Commercial Campaign - Q3" required />
          </div>
          <div class="form-group">
            <label class="form-label">Opportunity Type</label>
            <select id="opp-type" class="form-select">
              <option value="Commercial VFX">Commercial VFX</option>
              <option value="3D Asset Creation">3D Asset Creation</option>
              <option value="AI Production">AI Production</option>
              <option value="Paint & Roto">Paint & Roto</option>
              <option value="Animation">Animation</option>
              <option value="VR/XR">VR/XR</option>
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">Subtype / Workflow</label>
            <select id="opp-subtype" class="form-select">
              <option value="Paint & Roto / Compositing">Paint & Roto / Compositing</option>
              <option value="3D Asset">3D Asset</option>
              <option value="AI Commercial">AI Commercial</option>
              <option value="AI Product Film">AI Product Film</option>
              <option value="AI 2D Animation">AI 2D Animation</option>
              <option value="AI Hybrid Production">AI Hybrid Production</option>
            </select>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Estimated Value ($ USD)</label>
              <input type="number" id="opp-val" class="form-input" value="25000" required />
            </div>
            <div class="form-group">
              <label class="form-label">Stage</label>
              <select id="opp-stage" class="form-select">
                <option value="Qualification">Qualification</option>
                <option value="In Discussion">In Discussion</option>
                <option value="Proposal Sent">Proposal Sent</option>
                <option value="Pilot/Test">Pilot/Test</option>
              </select>
            </div>
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Save Opportunity</button>
          </div>
        </form>
      `
    });
  }

  static async handleSaveOpportunity(companyId) {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot create opportunities.', 'error');
      return;
    }
    const title = document.getElementById('opp-title').value;
    const oppType = document.getElementById('opp-type').value;
    const subtype = document.getElementById('opp-subtype').value;
    const val = parseFloat(document.getElementById('opp-val').value) || 0;
    const stage = document.getElementById('opp-stage').value;

    try {
      await ApiService.createOpportunity({
        company_id: companyId,
        title,
        opportunity_type: oppType,
        subtype,
        estimated_value: val,
        stage,
        status: 'Active'
      });
      ModalManager.close();
      Toast.show('Opportunity created successfully!', 'success');
      this.render(App.workspaceContainer(), { id: companyId });
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }

  static openNewAccountModal() {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot create accounts.', 'error');
      return;
    }
    ModalManager.open({
      title: 'Add Target Creative Studio / Account',
      contentHtml: `
        <form onsubmit="event.preventDefault(); AccountsPage.handleSaveNewAccount();">
          <div class="form-group">
            <label class="form-label">Studio / Company Name</label>
            <input type="text" id="new-comp-name" class="form-input" required />
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Company Code (e.g. CSA)</label>
              <input type="text" id="new-comp-code" class="form-input" placeholder="Editable code" />
            </div>
            <div class="form-group">
              <label class="form-label">Country</label>
              <select id="new-comp-country" class="form-select">
                <option value="">Not specified</option>
                <option value="United Kingdom">United Kingdom</option>
                <option value="United States">United States</option>
                <option value="Canada">Canada</option>
                <option value="Australia">Australia</option>
                <option value="United Arab Emirates">United Arab Emirates</option>
              </select>
            </div>
          </div>
          <div class="form-group">
            <label class="form-label">Website</label>
            <input type="url" id="new-comp-website" class="form-input" placeholder="https://..." />
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Create Account</button>
          </div>
        </form>
      `
    });
  }

  static async handleSaveNewAccount() {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot create accounts.', 'error');
      return;
    }
    const name = document.getElementById('new-comp-name').value;
    const code = document.getElementById('new-comp-code').value;
    const country = document.getElementById('new-comp-country').value;
    const website = document.getElementById('new-comp-website').value;

    try {
      const comp = await ApiService.createCompany({
        company_name: name,
        company_code: code || null,
        country: country || null,
        website: website || null,
      });
      ModalManager.close();
      Toast.show(`Account "${name}" created!`, 'success');
      this.selectedCompanyId = comp.id;
      this.render(App.workspaceContainer(), { id: comp.id });
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }
}

window.AccountsPage = AccountsPage;
