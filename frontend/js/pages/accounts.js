// Page 3: Accounts / Account Workspace
class AccountsPage {
  static selectedCompanyId = 1;
  static currentTab = 'overview';
  static filters = {
    search: '',
    owner_id: '',
    priority: '',
    relationship_status: '',
    sort_by: 'updated_at',
    sort_dir: 'desc',
  };
  static searchTimer = null;
  static pendingCompanyPayload = null;
  static pendingCompanyUpdate = null;
  static pagination = { page: 1, page_size: 25, total: 0, total_pages: 0 };
  static workspaceId = null;
  static renderToken = 0;

  static async render(container, params = {}) {
    const renderToken = ++this.renderToken;
    if (this.workspaceId !== AppState.workspaceId) {
      this.workspaceId = AppState.workspaceId;
      this.pagination = { page: 1, page_size: 25, total: 0, total_pages: 0 };
    }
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
      const query = {
        sort_by: this.filters.sort_by,
        sort_dir: this.filters.sort_dir,
        page: this.pagination.page,
        page_size: this.pagination.page_size,
      };
      if (this.filters.search) query.search = this.filters.search;
      if (this.filters.owner_id) query.owner_id = this.filters.owner_id;
      if (this.filters.priority) query.priority = this.filters.priority;
      if (this.filters.relationship_status) query.relationship_status = this.filters.relationship_status;
      const result = await ApiService.getCompanies(query);
      if (renderToken !== this.renderToken) return;
      const companies = ApiService.items(result);
      if (!Array.isArray(result)) {
        this.pagination = {
          page: result.page,
          page_size: result.page_size,
          total: result.total,
          total_pages: result.total_pages,
        };
      } else {
        this.pagination = {
          page: 1,
          page_size: companies.length || 25,
          total: companies.length,
          total_pages: companies.length ? 1 : 0,
        };
      }
      if (
        this.pagination.total_pages > 0 &&
        this.pagination.page > this.pagination.total_pages
      ) {
        this.pagination.page = this.pagination.total_pages;
        this.render(container, { id: this.selectedCompanyId });
        return;
      }

      if (!this.pagination.total) {
        this.renderEmpty(container);
        return;
      }
      if (!companies.length) {
        this.renderFilterEmpty(container, this.pagination.total);
        return;
      }
      let selected = companies.find(c => c.id === this.selectedCompanyId);
      if (!selected) {
        selected = companies[0];
        this.selectedCompanyId = selected.id;
      }

      const detail = await ApiService.getCompanyDetail(this.selectedCompanyId);
      if (renderToken !== this.renderToken) return;
      NovaCopilotComponent.setContext('accounts', detail.id);
      this.renderSplitView(container, companies, detail);
    } catch (err) {
      if (renderToken !== this.renderToken) return;
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load Accounts</h3>
          <p style="font-size: 12px; margin-top: 6px;">${escapeHtml(err.message)}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="AccountsPage.render(App.workspaceContainer())">Retry</button>
        </div>
      `;
    }
  }

  static renderFilterEmpty(container, total) {
    container.innerHTML = `
      <div class="page-header-block">
        <h1 class="page-main-title">Accounts</h1>
        <p class="page-subtitle">${total} account${total === 1 ? '' : 's'} in this workspace.</p>
      </div>
      <div class="card">
        <div class="card-body team-empty-state">
          <h3>No accounts match the current filters</h3>
          <p>Try another search, owner, priority or relationship status.</p>
          <button class="btn btn-primary" type="button" style="margin-top: 14px;" onclick="AccountsPage.clearFilters()">Clear filters</button>
        </div>
      </div>
    `;
  }

  static goToPage(page) {
    this.pagination.page = Math.max(1, Number(page || 1));
    this.render(App.workspaceContainer(), { id: this.selectedCompanyId });
  }

  static changePageSize(size) {
    this.pagination.page_size = Number(size || 25);
    this.pagination.page = 1;
    this.render(App.workspaceContainer(), { id: this.selectedCompanyId });
  }

  static resetPage() {
    this.pagination.page = 1;
  }

  static clearFilters() {
    this.filters = {
      search: '',
      owner_id: '',
      priority: '',
      relationship_status: '',
      sort_by: 'updated_at',
      sort_dir: 'desc',
    };
    this.resetPage();
    this.render(App.workspaceContainer(), { id: this.selectedCompanyId });
  }

  static ownerOptions(selectedId) {
    return [
      '<option value="">All owners</option>',
      ...AppState.activeMembers.map((member) => `
        <option value="${member.user_id}" ${Number(selectedId) === member.user_id ? 'selected' : ''}>${escapeHtml(member.name)}</option>
      `),
    ].join('');
  }

  static ownerSelectOptions(selectedId) {
    const canAssign = AppState.can('crm.assign');
    const currentUserId = AppState.user ? AppState.user.id : null;
    const members = AppState.activeMembers.filter(
      (member) => canAssign || member.user_id === currentUserId
    );
    if (!members.length && currentUserId) {
      return `<option value="${currentUserId}" selected>${escapeHtml(AppState.user.name || 'Current user')}</option>`;
    }
    return members.map((member) => `
      <option value="${member.user_id}" ${Number(selectedId) === member.user_id ? 'selected' : ''}>${escapeHtml(member.name)}</option>
    `).join('');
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

  static sourceBadge(company, field) {
    const source = company.provenance ? company.provenance[field] : null;
    if (!source) return '';
    return `<span style="display: block; font-size: 9px; color: var(--text-subtle); margin-top: 2px;">${escapeHtml(provenanceLabel(source))}</span>`;
  }

  static normalizeStage(stage) {
    return String(stage || '').toLowerCase().replace(/[\s-]+/g, '_');
  }

  static auditHistory(events) {
    if (!events.length) {
      return '<p style="color: var(--text-muted); font-size: 13px;">No audit history recorded for this account yet.</p>';
    }
    return `
      <div class="activity-timeline">
        ${events.map((event) => {
          const changes = event.metadata && event.metadata.changes ? event.metadata.changes : {};
          const label = String(event.action || '').replace(/[._]/g, ' ');
          const details = [];
          if (changes.owner_id) {
            details.push(`Owner: ${AppState.memberName(changes.owner_id.from)} → ${AppState.memberName(changes.owner_id.to)}`);
          }
          if (changes.relationship_status) {
            details.push(`Status: ${changes.relationship_status.from || 'Not recorded'} → ${changes.relationship_status.to || 'Not recorded'}`);
          }
          if (!details.length) {
            const changedFields = Object.keys(changes);
            details.push(changedFields.length ? `Changed: ${changedFields.join(', ')}` : 'Recorded lifecycle event.');
          }
          return `
            <div class="timeline-event-item">
              <div class="timeline-event-dot"><span style="font-size: 9px; color: var(--primary);">●</span></div>
              <div class="timeline-event-card">
                <div class="timeline-event-top">
                  <span class="timeline-event-title">${escapeHtml(label)}</span>
                  <span class="timeline-event-time">${escapeHtml(formatDateTime(event.created_at))} • ${escapeHtml(event.actor_name || AppState.memberName(event.actor_user_id))}</span>
                </div>
                <p class="timeline-event-desc">${escapeHtml(details.join(' • '))}</p>
              </div>
            </div>
          `;
        }).join('')}
      </div>
    `;
  }

  static openEditActivityModal(activityId) {
    ApiService.getActivityDetail(activityId).then((activity) => {
      if (!AppState.canEditRecord(activity)) {
        Toast.show('You cannot edit this activity.', 'error');
        return;
      }
      this.currentActivityVersion = activity.version;
      ModalManager.open({
        title: 'Edit Activity',
        contentHtml: `
          <form onsubmit="event.preventDefault(); AccountsPage.saveActivityEdit(${activityId});">
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
              <div class="form-group"><label class="form-label">Activity Type</label>
                <select id="account-activity-type" class="form-select">${['Call', 'Meeting', 'Email Sent', 'Email Reply', 'LinkedIn Message', 'LinkedIn Reply', 'Proposal', 'Follow-up', 'Note', 'Other'].map((type) => `<option value="${type}" ${activity.activity_type === type ? 'selected' : ''}>${type}</option>`).join('')}</select>
              </div>
              <div class="form-group"><label class="form-label">Channel</label>
                <select id="account-activity-channel" class="form-select"><option value="">Not recorded</option>${['LinkedIn', 'Email', 'Meeting', 'Phone', 'System'].map((channel) => `<option value="${channel}" ${activity.channel === channel ? 'selected' : ''}>${channel}</option>`).join('')}</select>
              </div>
            </div>
            <div class="form-group"><label class="form-label">Subject</label><input id="account-activity-subject" class="form-input" value="${escapeHtml(activity.subject || '')}" /></div>
            <div class="form-group"><label class="form-label">Description</label><textarea id="account-activity-description" class="form-textarea" rows="4" required>${escapeHtml(activity.description)}</textarea></div>
            <div class="form-group"><label class="form-label">Activity Date</label><input id="account-activity-date" type="datetime-local" class="form-input" value="${formatDateTimeInput(activity.activity_date)}" /></div>
            <div style="text-align: right;"><button class="btn btn-primary" type="submit">Save Activity</button></div>
          </form>
        `,
      });
    }).catch((error) => Toast.show(error.message || 'Unable to load activity.', 'error'));
  }

  static async saveActivityEdit(activityId) {
    const payload = {
      activity_type: document.getElementById('account-activity-type').value,
      channel: document.getElementById('account-activity-channel').value || null,
      subject: document.getElementById('account-activity-subject').value.trim() || null,
      description: document.getElementById('account-activity-description').value.trim(),
      activity_date: document.getElementById('account-activity-date').value
        ? zonedDateTimeToUtcISO(document.getElementById('account-activity-date').value)
        : null,
      expected_version: this.currentActivityVersion,
    };
    try {
      await ApiService.updateActivity(activityId, payload);
      ModalManager.close();
      Toast.show('Activity updated.', 'success');
      this.render(App.workspaceContainer(), { id: this.selectedCompanyId });
    } catch (error) {
      if (!showVersionConflict(error, () => this.render(App.workspaceContainer(), { id: this.selectedCompanyId }))) {
        Toast.show(error.message || 'Unable to update activity.', 'error');
      }
    }
  }

  static openDeleteActivityModal(activityId) {
    if (!AppState.can('crm.delete')) return;
    ModalManager.open({
      title: 'Archive Activity',
      contentHtml: `
        <p style="font-size: 13px; color: var(--text-muted);">The activity will be archived from active timelines. Its audit record is retained.</p>
        <div style="display: flex; justify-content: flex-end; gap: 8px;">
          <button class="btn btn-secondary" onclick="ModalManager.close()">Cancel</button>
          <button class="btn btn-primary" style="background:#DC2626;" onclick="AccountsPage.confirmDeleteActivity(${activityId})">Archive Activity</button>
        </div>
      `,
    });
  }

  static async confirmDeleteActivity(activityId) {
    try {
      await ApiService.deleteActivity(activityId);
      ModalManager.close();
      Toast.show('Activity archived.', 'success');
      this.render(App.workspaceContainer(), { id: this.selectedCompanyId });
    } catch (error) {
      Toast.show(error.message || 'Unable to archive activity.', 'error');
    }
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
            <input type="text" class="master-search-input" placeholder="Search accounts..." value="${escapeHtml(this.filters.search)}" oninput="AccountsPage.onSearchInput(this.value)" />
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 8px;">
              <select class="form-select" style="font-size: 11px;" onchange="AccountsPage.onOwnerFilterChange(this.value)">
                ${this.ownerOptions(this.filters.owner_id)}
              </select>
              <select class="form-select" style="font-size: 11px;" onchange="AccountsPage.onStatusFilterChange(this.value)">
                <option value="">All statuses</option>
                ${['Active', 'Prospect', 'Nurturing', 'Inactive', 'Follow-up', 'In Conversation'].map((status) => `
                  <option value="${status}" ${this.filters.relationship_status === status ? 'selected' : ''}>${status}</option>
                `).join('')}
              </select>
              <select class="form-select" style="font-size: 11px;" onchange="AccountsPage.onPriorityFilterChange(this.value)">
                <option value="">All priorities</option>
                ${['High', 'Medium', 'Low'].map((priority) => `
                  <option value="${priority}" ${this.filters.priority === priority ? 'selected' : ''}>${priority}</option>
                `).join('')}
              </select>
              <select class="form-select" style="font-size: 11px;" onchange="AccountsPage.onSortChange(this.value)">
                <option value="updated_at:desc" ${this.filters.sort_by === 'updated_at' && this.filters.sort_dir === 'desc' ? 'selected' : ''}>Recently updated</option>
                <option value="company_name:asc" ${this.filters.sort_by === 'company_name' && this.filters.sort_dir === 'asc' ? 'selected' : ''}>Name A–Z</option>
                <option value="created_at:desc" ${this.filters.sort_by === 'created_at' && this.filters.sort_dir === 'desc' ? 'selected' : ''}>Newest</option>
                <option value="priority:asc" ${this.filters.sort_by === 'priority' && this.filters.sort_dir === 'asc' ? 'selected' : ''}>Priority</option>
              </select>
            </div>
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
          ${PaginationComponent.render(this.pagination, 'AccountsPage.goToPage', 'AccountsPage.changePageSize')}
        </div>

        <!-- Right Account Workspace Center -->
        <div class="detail-workspace-panel">
          <!-- Company Header Card -->
          <div class="lead-header-card">
            <div style="display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 12px;">
              <a href="#mission-control" style="font-size: 11px; font-weight: 700; color: var(--text-muted); display: flex; align-items: center; gap: 4px;">
                <span>← Back to Accounts</span>
              </a>
              <div style="display: flex; gap: 8px;">
                ${AppState.canEditRecord(company)
                  ? `<button class="btn btn-sm btn-secondary" onclick="AccountsPage.openEditCompanyModal(${company.id})">Edit</button>`
                  : ''}
                ${AppState.can('crm.delete')
                  ? `<button class="btn btn-sm btn-secondary" style="color: #DC2626;" onclick="AccountsPage.openDeleteCompanyModal(${company.id})">Delete</button>`
                  : ''}
              </div>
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
                    ${AppState.canEditRecord(company)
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
                    <span>👤 Owner: <strong style="color: var(--text-main);">${escapeHtml(company.owner_name || AppState.memberName(company.owner_id))}</strong></span>
                    ${AppState.can('crm.assign')
                      ? `<button class="btn btn-sm btn-ghost" style="padding: 1px 6px; font-size: 10px;" onclick="AccountsPage.openAssignCompanyModal(${company.id})">Change</button>`
                      : ''}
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
              <button class="tab-btn ${this.currentTab === 'history' ? 'active' : ''}" onclick="AccountsPage.setSubTab('history')">History</button>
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
                    <div class="top-opp-card" style="cursor: pointer;" onclick="window.location.hash='#opportunities?id=${o.id}'">
                      <div class="top-opp-left">
                        <div class="top-opp-rank">◆</div>
                        <div>
                          <div class="top-opp-title">${escapeHtml(o.title)}</div>
                          <div class="top-opp-brief">${escapeHtml(o.opportunity_type)} (${escapeHtml(o.subtype || 'General')}) • ${escapeHtml(formatDealValue(o.estimated_value, o.currency))} • Stage: <strong>${escapeHtml(o.stage || 'Not recorded')}</strong>${o.probability === null || o.probability === undefined ? ' • Probability: not assessed' : ` (Prob: ${Number(o.probability)}%)`}</div>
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
                          <span class="timeline-event-time">${escapeHtml(formatDateTime(activity.activity_date))} • ${escapeHtml(AppState.memberName(activity.created_by_user_id))}</span>
                        </div>
                        <p class="timeline-event-desc">${escapeHtml(activity.description)}</p>
                        <div style="display: flex; gap: 6px; margin-top: 6px;">
                          ${AppState.canEditRecord(activity)
                            ? `<button class="btn btn-sm btn-ghost" style="font-size: 10px; padding: 2px 6px;" onclick="AccountsPage.openEditActivityModal(${activity.id})">Edit</button>`
                            : ''}
                          ${AppState.can('crm.delete')
                            ? `<button class="btn btn-sm btn-ghost" style="font-size: 10px; padding: 2px 6px; color: #DC2626;" onclick="AccountsPage.openDeleteActivityModal(${activity.id})">Delete</button>`
                            : ''}
                        </div>
                      </div>
                    </div>
                  `).join('')}
                </div>`}
          </div>
        </div>
      `;
    }

    if (this.currentTab === 'notes') {
      const notes = (company.activities || []).filter((activity) => activity.activity_type === 'Note');
      return `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Account Notes</h3>
            <div style="display: flex; gap: 8px;">
              ${AppState.canEditRecord(company)
                ? `<button class="btn btn-sm btn-secondary" onclick="AccountsPage.openEditCompanyModal(${company.id})">Edit Description</button>`
                : ''}
              ${AppState.canCreateCrm
                ? `<button class="btn btn-sm btn-primary" onclick="AccountsPage.openAddCompanyNoteModal(${company.id})">+ Add Note</button>`
                : ''}
            </div>
          </div>
          <div class="card-body">
            <p style="font-size: 13px; line-height: 1.6; color: var(--text-main); white-space: pre-wrap;">
              ${escapeHtml(company.company_description || company.ai_summary || 'No account description recorded.')}
            </p>
          </div>
        </div>
        <div class="card" style="margin-top: 16px;">
          <div class="card-header"><h3 class="card-title">Persistent Note History</h3></div>
          <div class="card-body">
            ${notes.length === 0
              ? '<p style="color: var(--text-muted); font-size: 13px;">No persistent notes recorded yet.</p>'
              : notes.map((note) => `
                <div class="timeline-event-card" style="margin-bottom: 10px;">
                  <div class="timeline-event-top">
                    <span class="timeline-event-title">Note</span>
                    <span class="timeline-event-time">${escapeHtml(formatDateTime(note.activity_date))} • ${escapeHtml(AppState.memberName(note.created_by_user_id))}</span>
                  </div>
                  <p class="timeline-event-desc" style="white-space: pre-wrap;">${escapeHtml(note.description)}</p>
                </div>
              `).join('')}
          </div>
        </div>
      `;
    }

    if (this.currentTab === 'history') {
      return `
        <div class="card">
          <div class="card-header"><h3 class="card-title">Account History</h3></div>
          <div class="card-body">
            <div class="lead-meta-pill" style="margin-bottom: 6px;">Created by: <strong>${escapeHtml(company.created_by_name || (company.created_by_user_id ? AppState.memberName(company.created_by_user_id) : 'Not recorded'))}</strong></div>
            <div class="lead-meta-pill" style="margin-bottom: 6px;">Current owner: <strong>${escapeHtml(company.owner_name || AppState.memberName(company.owner_id))}</strong></div>
            <div class="lead-meta-pill" style="margin-bottom: 14px;">Record source: <strong>${escapeHtml(provenanceLabel(company.provenance ? company.provenance[''] : null))}</strong></div>
            ${this.auditHistory(company.audit_events || [])}
          </div>
        </div>
      `;
    }

    // Default Overview Tab
    const linkedinUrl = safeUrl(company.linkedin_url);
    const linkedinSource = company.provenance ? company.provenance['linkedin_url'] : null;
    const linkedinSourceLabel = linkedinSource
      ? provenanceLabel(linkedinSource)
      : 'Source not recorded';
    return `
      <div class="card" style="margin-bottom: 16px;">
        <div class="card-header">
          <h3 class="card-title">LinkedIn Company Page Reference</h3>
          <span class="badge badge-dnd">${escapeHtml(linkedinSourceLabel)}</span>
        </div>
        <div class="card-body">
          ${linkedinUrl ? `
            <div style="display: flex; gap: 8px; flex-wrap: wrap; align-items: center;">
              <a class="btn btn-sm btn-secondary" href="${escapeHtml(linkedinUrl)}" target="_blank" rel="noopener noreferrer" title="Open LinkedIn company page in a new tab">
                Open LinkedIn company page <span aria-hidden="true">&nearr;</span>
              </a>
              <button class="btn btn-sm btn-secondary" type="button" data-linkedin-url="${escapeHtml(linkedinUrl)}" onclick="copyLinkedInUrl(this.dataset.linkedinUrl)">Copy URL</button>
              ${AppState.canEditRecord(company)
                ? `<button class="btn btn-sm btn-ghost" type="button" onclick="AccountsPage.openEditCompanyModal(${company.id})">Edit URL</button>`
                : ''}
            </div>
            <p style="font-size: 12px; color: var(--text-muted); margin: 10px 0 0; word-break: break-all;">${escapeHtml(company.linkedin_url)}</p>
            <p style="font-size: 11px; color: var(--text-subtle); margin: 8px 0 0;">
              Source: <strong>${escapeHtml(linkedinSourceLabel)}</strong> &middot; External site; opens in a new browser tab.
              BD_Copilot did not fetch or verify this LinkedIn page.
            </p>
          ` : `
            <p style="font-size: 12px; color: var(--text-muted); margin: 0;">
              No LinkedIn company page URL is recorded for this account.
            </p>
            <p style="font-size: 11px; color: var(--text-subtle); margin: 6px 0 0;">
              A user may add a company page URL in the account form. It is stored as a reference only.
            </p>
            ${AppState.canEditRecord(company)
              ? `<button class="btn btn-sm btn-secondary" style="margin-top: 10px;" type="button" onclick="AccountsPage.openEditCompanyModal(${company.id})">Add LinkedIn URL</button>`
              : ''}
          `}
        </div>
      </div>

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
                        <div style="font-size: 10px; color: var(--text-subtle);">${row.pipeline_mixed_currency ? 'Mixed / unrecorded currencies' : escapeHtml(formatDealValue(row.pipeline_value, row.pipeline_currency))}</div>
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
                        <div class="top-opp-brief">${escapeHtml(opp.brief || '')} • ${escapeHtml(formatDealValue(opp.estimated_value, opp.currency))}</div>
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
              ${this.sourceBadge(company, 'founded_year')}
            </div>
            <div class="account-info-item">
              <span class="info-item-label">Company Size</span>
              <span class="info-item-val">${escapeHtml(company.company_size || '—')}</span>
              ${this.sourceBadge(company, 'company_size')}
            </div>
            <div class="account-info-item">
              <span class="info-item-label">Headquarters</span>
              <span class="info-item-val">${escapeHtml(company.headquarters || [company.city, company.country].filter(Boolean).join(', ') || '—')}</span>
              ${this.sourceBadge(company, 'country')}
            </div>
            <div class="account-info-item">
              <span class="info-item-label">Primary Industry</span>
              <span class="info-item-val">${escapeHtml(company.industry || '—')}</span>
              ${this.sourceBadge(company, 'industry')}
            </div>
            <div class="account-info-item">
              <span class="info-item-label">Outsourcing Model</span>
              <span class="info-item-val">${escapeHtml(company.outsourcing_model || '—')}</span>
              ${this.sourceBadge(company, 'outsourcing_model')}
            </div>
            <div class="account-info-item">
              <span class="info-item-label">Preferred Regions</span>
              <span class="info-item-val">${escapeHtml(company.preferred_regions || '—')}</span>
              ${this.sourceBadge(company, 'preferred_regions')}
            </div>
            <div class="account-info-item">
              <span class="info-item-label">Record Source</span>
              <span class="info-item-val">${escapeHtml(provenanceLabel(company.provenance ? company.provenance[''] : null))}</span>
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

  static onSearchInput(value) {
    this.filters.search = String(value || '').trim();
    this.resetPage();
    window.clearTimeout(this.searchTimer);
    this.searchTimer = window.setTimeout(() => {
      this.render(App.workspaceContainer(), { id: this.selectedCompanyId });
    }, 300);
  }

  static onOwnerFilterChange(value) {
    this.filters.owner_id = value;
    this.resetPage();
    this.render(App.workspaceContainer(), { id: this.selectedCompanyId });
  }

  static onStatusFilterChange(value) {
    this.filters.relationship_status = value;
    this.resetPage();
    this.render(App.workspaceContainer(), { id: this.selectedCompanyId });
  }

  static onPriorityFilterChange(value) {
    this.filters.priority = value;
    this.resetPage();
    this.render(App.workspaceContainer(), { id: this.selectedCompanyId });
  }

  static onSortChange(value) {
    const [sortBy, sortDir] = String(value || 'updated_at:desc').split(':');
    this.filters.sort_by = sortBy;
    this.filters.sort_dir = sortDir;
    this.resetPage();
    this.render(App.workspaceContainer(), { id: this.selectedCompanyId });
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
    if (!AppState.canEditRecord(this.currentCompany)) {
      Toast.show('Your role cannot edit this company.', 'error');
      return;
    }
    const code = document.getElementById('edit-comp-code-input').value.trim();
    try {
      await ApiService.updateCompany(companyId, {
        company_code: code,
        ...expectedVersion(this.currentCompany),
      });
      ModalManager.close();
      Toast.show(`Company Code updated to "${code}"!`, 'success');
      this.render(App.workspaceContainer(), { id: companyId });
    } catch (e) {
      if (showVersionConflict(e, () => this.render(App.workspaceContainer(), { id: companyId }))) return;
      Toast.show(e.message, 'error');
    }
  }

  static openEditCompanyModal(companyId) {
    const company = this.currentCompany && this.currentCompany.id === companyId ? this.currentCompany : null;
    if (!company || !AppState.canEditRecord(company)) {
      Toast.show('You cannot edit this company.', 'error');
      return;
    }
    ModalManager.open({
      title: `Edit ${company.company_name}`,
      contentHtml: `
        <form onsubmit="event.preventDefault(); AccountsPage.handleSaveCompanyEdit();">
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Company Name</label>
              <input type="text" id="edit-comp-name" class="form-input" value="${escapeHtml(company.company_name)}" required />
            </div>
            <div class="form-group">
              <label class="form-label">Company Code</label>
              <input type="text" id="edit-comp-code" class="form-input" value="${escapeHtml(company.company_code || '')}" />
            </div>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Website</label>
              <input type="url" id="edit-comp-website" class="form-input" value="${escapeHtml(company.website || '')}" />
            </div>
            <div class="form-group">
              <label class="form-label">LinkedIn Company URL</label>
              <input type="url" id="edit-comp-linkedin" class="form-input" value="${escapeHtml(company.linkedin_url || '')}" placeholder="https://www.linkedin.com/company/..." />
              <p class="workspace-modal-note" style="margin: 6px 0 0; font-size: 11px;">
                Company page URLs only. Clear the field to remove the stored reference. It is not fetched or verified by BD_Copilot.
              </p>
            </div>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">City</label>
              <input type="text" id="edit-comp-city" class="form-input" value="${escapeHtml(company.city || '')}" />
            </div>
            <div class="form-group">
              <label class="form-label">Country</label>
              <input type="text" id="edit-comp-country" class="form-input" value="${escapeHtml(company.country || '')}" />
            </div>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Industry</label>
              <input type="text" id="edit-comp-industry" class="form-input" value="${escapeHtml(company.industry || '')}" />
            </div>
            <div class="form-group">
              <label class="form-label">Company Size</label>
              <input type="text" id="edit-comp-size" class="form-input" value="${escapeHtml(company.company_size || '')}" />
            </div>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Estimated Revenue</label>
              <input type="text" id="edit-comp-revenue" class="form-input" value="${escapeHtml(company.estimated_revenue || '')}" />
            </div>
            <div class="form-group">
              <label class="form-label">Ownership</label>
              <input type="text" id="edit-comp-ownership" class="form-input" value="${escapeHtml(company.ownership || '')}" />
            </div>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Target Tier</label>
              <select id="edit-comp-tier" class="form-select">
                <option value="">Not recorded</option>
                ${['Tier 1', 'Tier 2', 'Tier 3'].map((tier) => `<option value="${tier}" ${company.target_tier === tier ? 'selected' : ''}>${tier}</option>`).join('')}
              </select>
            </div>
            <div class="form-group">
              <label class="form-label">Priority</label>
              <select id="edit-comp-priority" class="form-select">
                <option value="">Not recorded</option>
                ${['High', 'Medium', 'Low'].map((priority) => `<option value="${priority}" ${company.priority === priority ? 'selected' : ''}>${priority}</option>`).join('')}
              </select>
            </div>
            <div class="form-group">
              <label class="form-label">Relationship Status</label>
              <select id="edit-comp-status" class="form-select">
                <option value="">Not recorded</option>
                ${['Active', 'Prospect', 'Nurturing', 'Inactive', 'Follow-up', 'In Conversation'].map((status) => `<option value="${status}" ${company.relationship_status === status ? 'selected' : ''}>${status}</option>`).join('')}
              </select>
            </div>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Founded Year</label>
              <input type="text" id="edit-comp-founded" class="form-input" value="${escapeHtml(company.founded_year || '')}" />
            </div>
            <div class="form-group">
              <label class="form-label">Outsourcing Model</label>
              <input type="text" id="edit-comp-outsourcing" class="form-input" value="${escapeHtml(company.outsourcing_model || '')}" />
            </div>
            <div class="form-group">
              <label class="form-label">Stored Health Score</label>
              <input type="number" id="edit-comp-health" class="form-input" min="0" max="100" value="${company.account_health_score === null || company.account_health_score === undefined ? '' : company.account_health_score}" />
            </div>
          </div>
          <div class="form-group">
            <label class="form-label">Preferred Regions</label>
            <input type="text" id="edit-comp-regions" class="form-input" value="${escapeHtml(company.preferred_regions || '')}" />
          </div>
          ${AppState.can('crm.assign')
            ? `<div class="form-group">
                <label class="form-label">Responsible Owner</label>
                <select id="edit-comp-owner" class="form-select">${this.ownerSelectOptions(company.owner_id)}</select>
              </div>`
            : ''}
          <div class="form-group">
            <label class="form-label">Company Description / Notes</label>
            <textarea id="edit-comp-description" class="form-textarea" rows="4">${escapeHtml(company.company_description || '')}</textarea>
          </div>
          <div class="form-group">
            <label class="form-label">Stored AI / Research Summary</label>
            <textarea id="edit-comp-ai-summary" class="form-textarea" rows="3">${escapeHtml(company.ai_summary || '')}</textarea>
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Save Changes</button>
          </div>
        </form>
      `,
    });
  }

  static async handleSaveCompanyEdit(allowDuplicate = false) {
    const company = this.currentCompany;
    if (!company || !AppState.canEditRecord(company)) {
      Toast.show('You cannot edit this company.', 'error');
      return;
    }
    let payload = this.pendingCompanyUpdate;
    if (!payload) {
      const value = (id) => {
        const element = document.getElementById(id);
        return element ? element.value.trim() : '';
      };
      const healthRaw = value('edit-comp-health');
      payload = {
        company_name: value('edit-comp-name'),
        company_code: value('edit-comp-code') || null,
        website: value('edit-comp-website') || null,
        linkedin_url: value('edit-comp-linkedin') || null,
        city: value('edit-comp-city') || null,
        country: value('edit-comp-country') || null,
        industry: value('edit-comp-industry') || null,
        company_size: value('edit-comp-size') || null,
        estimated_revenue: value('edit-comp-revenue') || null,
        ownership: value('edit-comp-ownership') || null,
        target_tier: value('edit-comp-tier') || null,
        priority: value('edit-comp-priority') || null,
        relationship_status: value('edit-comp-status') || null,
        founded_year: value('edit-comp-founded') || null,
        outsourcing_model: value('edit-comp-outsourcing') || null,
        account_health_score: healthRaw === '' ? null : parseInt(healthRaw, 10),
        preferred_regions: value('edit-comp-regions') || null,
        company_description: value('edit-comp-description') || null,
        ai_summary: value('edit-comp-ai-summary') || null,
      };
      const ownerField = document.getElementById('edit-comp-owner');
      if (ownerField && ownerField.value) payload.owner_id = parseInt(ownerField.value, 10);
    }

    if (!allowDuplicate) {
      try {
        const check = await ApiService.checkCompanyDuplicates({
          company_name: payload.company_name,
          website: payload.website || '',
          company_code: payload.company_code || '',
          linkedin_url: payload.linkedin_url || '',
          exclude_id: company.id,
        });
        if (check.exact_matches.length) {
          this.pendingCompanyUpdate = payload;
          RelationshipsPage.showDuplicateWarning(
            'Company',
            check,
            'AccountsPage.handleSaveCompanyEdit(true)'
          );
          return;
        }
      } catch (error) {
        Toast.show(error.message || 'Unable to check for duplicate companies.', 'error');
        return;
      }
    }

    try {
      await ApiService.updateCompany(company.id, {
        ...payload,
        allow_duplicate: allowDuplicate,
        ...expectedVersion(company),
      });
      this.pendingCompanyUpdate = null;
      ModalManager.close();
      Toast.show('Company updated.', 'success');
      this.render(App.workspaceContainer(), { id: company.id });
    } catch (error) {
      if (!showVersionConflict(error, () => this.render(App.workspaceContainer(), { id: company.id }))) {
        Toast.show(error.message || 'Unable to update the company.', 'error');
      }
    }
  }

  static openAssignCompanyModal(companyId) {
    if (!AppState.can('crm.assign')) {
      Toast.show('Your role cannot reassign companies.', 'error');
      return;
    }
    const company = this.currentCompany && this.currentCompany.id === companyId ? this.currentCompany : null;
    ModalManager.open({
      title: 'Reassign Company Owner',
      contentHtml: `
        <form onsubmit="event.preventDefault(); AccountsPage.handleAssignCompany(${companyId});">
          <div class="form-group">
            <label class="form-label">Responsible Owner</label>
            <select id="assign-comp-owner" class="form-select">${this.ownerSelectOptions(company ? company.owner_id : null)}</select>
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Save Owner</button>
          </div>
        </form>
      `,
    });
  }

  static async handleAssignCompany(companyId) {
    if (!AppState.can('crm.assign')) {
      Toast.show('Your role cannot reassign companies.', 'error');
      return;
    }
    const ownerId = parseInt(document.getElementById('assign-comp-owner').value, 10);
    try {
      await ApiService.updateCompany(companyId, {
        owner_id: ownerId,
        ...expectedVersion(this.currentCompany),
      });
      ModalManager.close();
      Toast.show('Company owner updated.', 'success');
      this.render(App.workspaceContainer(), { id: companyId });
    } catch (error) {
      if (!showVersionConflict(error, () => this.render(App.workspaceContainer(), { id: companyId }))) {
        Toast.show(error.message || 'Unable to reassign the company.', 'error');
      }
    }
  }

  static async openDeleteCompanyModal(companyId) {
    if (!AppState.can('crm.delete')) {
      Toast.show('Your role cannot delete companies.', 'error');
      return;
    }
    try {
      const impact = await ApiService.getCompanyDeletionImpact(companyId);
      const counts = Object.entries(impact.counts || {})
        .map(([key, count]) => `<li>${escapeHtml(key)}: <strong>${count}</strong></li>`)
        .join('');
      ModalManager.open({
        title: 'Delete Company — Impact Review',
        contentHtml: `
          <p style="font-size: 13px; color: var(--text-muted);">
            This company will be archived (soft-deleted), not permanently destroyed.
            Linked activities, tasks, opportunities, signals and audit history remain stored.
          </p>
          <ul style="font-size: 13px; line-height: 1.7; margin: 12px 0;">${counts || '<li>No linked records.</li>'}</ul>
          <p style="font-size: 12px; color: #B45309; background: #FFFBEB; padding: 10px; border-radius: 8px;">
            ${impact.requires_confirmation ? 'Confirmation is required because related records exist. Linked active leads will also be archived; historical records are preserved.' : 'This record has no linked records.'}
          </p>
          <div style="display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px;">
            <button type="button" class="btn btn-secondary" onclick="ModalManager.close()">Cancel</button>
            <button type="button" class="btn btn-primary" style="background: #DC2626;" onclick="AccountsPage.confirmDeleteCompany(${companyId})">Archive Company</button>
          </div>
        `,
      });
    } catch (error) {
      Toast.show(error.message || 'Unable to load deletion impact.', 'error');
    }
  }

  static async confirmDeleteCompany(companyId) {
    try {
      await ApiService.deleteCompany(companyId, true);
      ModalManager.close();
      Toast.show('Company archived. Historical records were preserved.', 'success');
      this.selectedCompanyId = null;
      this.render(App.workspaceContainer());
    } catch (error) {
      Toast.show(error.message || 'Unable to delete the company.', 'error');
    }
  }

  static openAddCompanyNoteModal(companyId) {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot add notes.', 'error');
      return;
    }
    ModalManager.open({
      title: 'Add Persistent Account Note',
      contentHtml: `
        <form onsubmit="event.preventDefault(); AccountsPage.handleAddCompanyNote(${companyId});">
          <div class="form-group">
            <label class="form-label">Note</label>
            <textarea id="new-company-note" class="form-textarea" rows="5" required></textarea>
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Save Note</button>
          </div>
        </form>
      `,
    });
  }

  static async handleAddCompanyNote(companyId) {
    const text = document.getElementById('new-company-note').value.trim();
    if (!text) {
      Toast.show('Note text is required.', 'error');
      return;
    }
    try {
      await ApiService.addCompanyNote(companyId, text);
      ModalManager.close();
      Toast.show('Note saved.', 'success');
      this.currentTab = 'notes';
      this.render(App.workspaceContainer(), { id: companyId });
    } catch (error) {
      Toast.show(error.message || 'Unable to save the note.', 'error');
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
              <label class="form-label">Estimated Value</label>
              <input type="number" id="opp-val" class="form-input" min="0" step="0.01" placeholder="Leave blank if unknown" />
            </div>
            <div class="form-group">
              <label class="form-label">Currency</label>
              <select id="opp-currency" class="form-select">
                <option value="">Not recorded</option>
                ${['USD', 'GBP', 'EUR', 'CAD', 'AUD', 'AED', 'INR', 'JPY', 'NZD', 'SGD'].map((currency) => `<option value="${currency}">${currency}</option>`).join('')}
              </select>
            </div>
          </div>
          <div class="form-group">
            <label class="form-label">Stage</label>
            <select id="opp-stage" class="form-select">
              <option value="">Not recorded</option>
              <option value="Qualification">Qualification</option>
              <option value="Discovery">Discovery</option>
              <option value="In Discussion">In Discussion</option>
              <option value="Proposal Sent">Proposal Sent</option>
              <option value="Pilot/Test">Pilot/Test</option>
            </select>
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
    const valueRaw = document.getElementById('opp-val').value.trim();
    const val = valueRaw === '' ? null : parseFloat(valueRaw);
    const currency = document.getElementById('opp-currency').value || null;
    const stage = document.getElementById('opp-stage').value || null;
    if (val !== null && !currency) {
      Toast.show('Select a currency when entering an opportunity value.', 'error');
      return;
    }
    if (val === null && currency) {
      Toast.show('Clear the currency when clearing the opportunity value.', 'error');
      return;
    }

    try {
      await ApiService.createOpportunity({
        company_id: companyId,
        title,
        opportunity_type: oppType,
        subtype,
        estimated_value: val,
        currency,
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
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Website</label>
              <input type="url" id="new-comp-website" class="form-input" placeholder="https://..." />
            </div>
            <div class="form-group">
              <label class="form-label">LinkedIn Company URL</label>
              <input type="url" id="new-comp-linkedin" class="form-input" placeholder="https://www.linkedin.com/company/..." />
              <p class="workspace-modal-note" style="margin: 6px 0 0; font-size: 11px;">Company page URL only. Not fetched or verified.</p>
            </div>
          </div>
          ${AppState.can('crm.assign')
            ? `<div class="form-group">
                <label class="form-label">Responsible Owner</label>
                <select id="new-comp-owner" class="form-select">${this.ownerSelectOptions(null)}</select>
              </div>`
            : ''}
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Create Account</button>
          </div>
        </form>
      `
    });
  }

  static async handleSaveNewAccount(allowDuplicate = false) {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot create accounts.', 'error');
      return;
    }

    let payload = this.pendingCompanyPayload;
    if (!payload) {
      payload = {
        company_name: document.getElementById('new-comp-name').value.trim(),
        company_code: document.getElementById('new-comp-code').value.trim() || null,
        country: document.getElementById('new-comp-country').value || null,
        website: document.getElementById('new-comp-website').value.trim() || null,
        linkedin_url: document.getElementById('new-comp-linkedin').value.trim() || null,
      };
      const ownerField = document.getElementById('new-comp-owner');
      if (ownerField && ownerField.value) payload.owner_id = parseInt(ownerField.value, 10);
    }

    if (!allowDuplicate) {
      try {
        const check = await ApiService.checkCompanyDuplicates({
          company_name: payload.company_name,
          website: payload.website || '',
          company_code: payload.company_code || '',
          linkedin_url: payload.linkedin_url || '',
        });
        if (check.exact_matches.length || check.possible_matches.length) {
          this.pendingCompanyPayload = payload;
          RelationshipsPage.showDuplicateWarning(
            'Company',
            check,
            'AccountsPage.handleSaveNewAccount(true)'
          );
          return;
        }
      } catch (error) {
        Toast.show(error.message || 'Unable to check for duplicate companies.', 'error');
        return;
      }
    }

    try {
      const comp = await ApiService.createCompany({
        ...payload,
        allow_duplicate: allowDuplicate,
      });
      this.pendingCompanyPayload = null;
      ModalManager.close();
      Toast.show(`Account "${payload.company_name}" created!`, 'success');
      this.selectedCompanyId = comp.id;
      this.render(App.workspaceContainer(), { id: comp.id });
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }
}

window.AccountsPage = AccountsPage;
