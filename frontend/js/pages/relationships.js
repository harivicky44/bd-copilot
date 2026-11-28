// Page 2: Relationships / Lead Workspace
class RelationshipsPage {
  static selectedLeadId = 1;
  static currentTab = 'overview';
  static activeFilterStage = 'all';
  static filters = {
    search: '',
    stage: 'all',
    owner_id: '',
    sort_by: 'updated_at',
    sort_dir: 'desc',
  };
  static searchTimer = null;
  static pendingLeadPayload = null;
  static pendingLeadUpdate = null;
  static pagination = { page: 1, page_size: 25, total: 0, total_pages: 0 };
  static workspaceId = null;

  static async render(container, params = {}) {
    if (this.workspaceId !== AppState.workspaceId) {
      this.workspaceId = AppState.workspaceId;
      this.pagination = { page: 1, page_size: 25, total: 0, total_pages: 0 };
    }
    if (params.id) {
      this.selectedLeadId = parseInt(params.id, 10);
    }
    if (params.stage) {
      this.filters.stage = params.stage;
      this.activeFilterStage = params.stage;
    }

    container.innerHTML = `
      <div style="padding: 40px; text-align: center; color: var(--text-muted);">
        <svg style="animation: spin 1s linear infinite;" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        <p style="margin-top: 10px; font-size: 13px;">Loading Relationship Workspace...</p>
      </div>
    `;

    try {
      const query = {
        sort_by: this.filters.sort_by,
        sort_dir: this.filters.sort_dir,
        page: this.pagination.page,
        page_size: this.pagination.page_size,
      };
      if (this.filters.stage !== 'all') query.stage = this.filters.stage;
      if (this.filters.search) query.search = this.filters.search;
      if (this.filters.owner_id) query.owner_id = this.filters.owner_id;
      const [summary, leadResult, companyResult] = await Promise.all([
        ApiService.getLeadSummary(),
        ApiService.getLeads(query),
        ApiService.getCompanies({ page: 1, page_size: 100 }),
      ]);
      const leads = ApiService.items(leadResult);
      const companies = ApiService.items(companyResult);
      if (!Array.isArray(leadResult)) {
        this.pagination = {
          page: leadResult.page,
          page_size: leadResult.page_size,
          total: leadResult.total,
          total_pages: leadResult.total_pages,
        };
      } else {
        this.pagination = {
          page: 1,
          page_size: leads.length || 25,
          total: leads.length,
          total_pages: leads.length ? 1 : 0,
        };
      }
      if (
        this.pagination.total_pages > 0 &&
        this.pagination.page > this.pagination.total_pages
      ) {
        this.pagination.page = this.pagination.total_pages;
        this.render(container, { id: this.selectedLeadId });
        return;
      }

      if (!summary.total) {
        this.renderEmpty(container, 'No leads in this workspace', 'Add a decision maker to start tracking relationships, activities and opportunities.');
        return;
      }

      if (!leads.length) {
        this.renderStageEmpty(container, summary);
        return;
      }

      let selectedLead = leads.find((lead) => lead.id === this.selectedLeadId);
      if (!selectedLead) {
        selectedLead = leads[0];
        this.selectedLeadId = selectedLead.id;
      }

      const detail = await ApiService.getLeadDetail(this.selectedLeadId);
      NovaCopilotComponent.setContext('relationships', detail.id);
      this.companies = companies;
      this.renderSplitView(container, leads, summary, detail, companies);
    } catch (err) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load Leads</h3>
          <p style="font-size: 12px; margin-top: 6px;">${escapeHtml(err.message)}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="RelationshipsPage.render(App.workspaceContainer())">Retry</button>
        </div>
      `;
    }
  }

  static normalizeStage(stage) {
    return String(stage || '').toLowerCase().replace(/[\s-]+/g, '_');
  }

  static filterByStage(leads) {
    if (this.activeFilterStage === 'all') return leads;
    return leads.filter((lead) => this.normalizeStage(lead.relationship_stage) === this.activeFilterStage);
  }

  static stageCount(leads, stage) {
    return leads.filter((lead) => this.normalizeStage(lead.relationship_stage) === stage).length;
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

  static renderEmpty(container, title, message) {
    container.innerHTML = `
      <div class="page-header-block">
        <h1 class="page-main-title">Relationships</h1>
        <p class="page-subtitle">Track decision makers through the workspace pipeline.</p>
      </div>
      <div class="card">
        <div class="card-body team-empty-state">
          <h3>${escapeHtml(title)}</h3>
          <p>${escapeHtml(message)}</p>
          ${AppState.canCreateCrm
            ? '<button class="btn btn-primary" type="button" style="margin-top: 14px;" onclick="RelationshipsPage.openNewLeadModal()">Add decision maker</button>'
            : '<p style="margin-top: 12px; font-size: 11px;">Your role is read-only in this workspace.</p>'}
        </div>
      </div>
    `;
  }

  static renderStageEmpty(container, summary) {
    const total = Number(summary.total || 0);
    container.innerHTML = `
      <div class="page-header-block">
        <h1 class="page-main-title">Relationships</h1>
        <p class="page-subtitle">${total} lead${total === 1 ? '' : 's'} in this workspace.</p>
      </div>
      <div class="card">
        <div class="card-body team-empty-state">
          <h3>No leads match the current filters</h3>
          <p>Try a different stage, owner or search term. All filters run against the active workspace only.</p>
          <button class="btn btn-primary" type="button" style="margin-top: 14px;" onclick="RelationshipsPage.clearFilters()">Clear filters</button>
        </div>
      </div>
    `;
  }

  static goToPage(page) {
    this.pagination.page = Math.max(1, Number(page || 1));
    this.render(App.workspaceContainer(), { id: this.selectedLeadId });
  }

  static changePageSize(size) {
    this.pagination.page_size = Number(size || 25);
    this.pagination.page = 1;
    this.render(App.workspaceContainer(), { id: this.selectedLeadId });
  }

  static resetPage() {
    this.pagination.page = 1;
  }

  static clearFilters() {
    this.filters = {
      search: '',
      stage: 'all',
      owner_id: '',
      sort_by: 'updated_at',
      sort_dir: 'desc',
    };
    this.activeFilterStage = 'all';
    this.resetPage();
    this.render(App.workspaceContainer());
  }

  static renderSplitView(container, leads, summary, lead, companies) {
    this.currentLead = lead;
    container.innerHTML = `
      <div class="split-workspace-layout">
        <!-- Left Master Lead List -->
        <div class="master-list-panel">
          <div class="master-list-header">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
              <h3 class="master-list-title" style="margin: 0;">All Leads</h3>
              ${AppState.canCreateCrm
                ? '<button class="btn btn-sm btn-primary" onclick="RelationshipsPage.openNewLeadModal()">+ New</button>'
                : ''}
            </div>
            <input type="text" class="master-search-input" id="lead-master-search" placeholder="Search leads..." value="${escapeHtml(this.filters.search)}" oninput="RelationshipsPage.onSearchInput(this.value)" />
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 8px;">
              <select class="form-select" style="font-size: 11px;" onchange="RelationshipsPage.onOwnerFilterChange(this.value)">
                ${this.ownerOptions(this.filters.owner_id)}
              </select>
              <select class="form-select" style="font-size: 11px;" onchange="RelationshipsPage.onSortChange(this.value)">
                <option value="updated_at:desc" ${this.filters.sort_by === 'updated_at' && this.filters.sort_dir === 'desc' ? 'selected' : ''}>Recently updated</option>
                <option value="created_at:desc" ${this.filters.sort_by === 'created_at' && this.filters.sort_dir === 'desc' ? 'selected' : ''}>Newest</option>
                <option value="full_name:asc" ${this.filters.sort_by === 'full_name' && this.filters.sort_dir === 'asc' ? 'selected' : ''}>Name A–Z</option>
                <option value="next_follow_up_at:asc" ${this.filters.sort_by === 'next_follow_up_at' && this.filters.sort_dir === 'asc' ? 'selected' : ''}>Next follow-up</option>
                <option value="priority:asc" ${this.filters.sort_by === 'priority' && this.filters.sort_dir === 'asc' ? 'selected' : ''}>Priority</option>
              </select>
            </div>
          </div>

          <div class="master-filter-pills">
            <button class="filter-pill-btn ${this.activeFilterStage === 'all' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('all')">All (${Number(summary.total || 0)})</button>
            <button class="filter-pill-btn ${this.activeFilterStage === 'in_conversation' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('in_conversation')">In Conversation (${Number(summary.stage_counts?.in_conversation || 0)})</button>
            <button class="filter-pill-btn ${this.activeFilterStage === 'follow_up' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('follow_up')">Follow-up (${Number(summary.stage_counts?.follow_up || 0)})</button>
            <button class="filter-pill-btn ${this.activeFilterStage === 'connected' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('connected')">Connected (${Number(summary.stage_counts?.connected || 0)})</button>
            <button class="filter-pill-btn ${this.activeFilterStage === 'connection_pending' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('connection_pending')">Pending (${Number(summary.stage_counts?.connection_pending || 0)})</button>
          </div>

          <div class="master-items-scroll" id="leads-list-scroll">
            ${leads.length === 0
              ? '<div class="team-empty-state" style="padding: 24px 12px;"><h3>No leads in this stage</h3><p>Choose another pipeline filter.</p></div>'
              : leads.map(l => `
                <div class="master-item-row ${l.id === lead.id ? 'selected' : ''}" onclick="RelationshipsPage.selectLead(${l.id})">
                  ${this.avatarMarkup(l.full_name, l.avatar, 'master-item-avatar')}
                  <div class="master-item-info">
                    <div class="master-item-name">${escapeHtml(l.full_name)}</div>
                    <div class="master-item-sub">${escapeHtml(l.company_name || 'No company')}</div>
                    <div style="margin-top: 2px;">
                      <span class="badge badge-${this.normalizeStage(l.relationship_stage || 'unknown')}">${escapeHtml(l.relationship_stage || 'Not recorded')}</span>
                    </div>
                  </div>
                  <div class="master-item-time">${escapeHtml(l.last_activity_at ? formatDate(l.last_activity_at) : formatDate(l.updated_at))}</div>
                </div>
              `).join('')}
          </div>
          ${PaginationComponent.render(this.pagination, 'RelationshipsPage.goToPage', 'RelationshipsPage.changePageSize')}
        </div>

        <!-- Right Relationship Workspace Center -->
        <div class="detail-workspace-panel">
          <!-- Back Link & Header Card -->
          <div class="lead-header-card">
            <div style="display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 12px;">
              <a href="#mission-control" style="font-size: 11px; font-weight: 700; color: var(--text-muted); display: flex; align-items: center; gap: 4px;">
                <span>← Back to Leads</span>
              </a>
              <div style="display: flex; gap: 8px;">
                ${AppState.canEditRecord(lead)
                  ? `<button class="btn btn-sm btn-secondary" onclick="RelationshipsPage.openEditLeadModal(${lead.id})">Edit</button>`
                  : ''}
                ${AppState.can('crm.delete')
                  ? `<button class="btn btn-sm btn-secondary" style="color: #DC2626;" onclick="RelationshipsPage.openDeleteLeadModal(${lead.id})">Delete</button>`
                  : ''}
              </div>
            </div>

            <div class="lead-header-top">
              <div class="lead-profile-summary">
                ${this.avatarMarkup(lead.full_name, lead.avatar, 'lead-avatar-lg')}
                <div class="lead-identity-info">
                  <div class="lead-name-row">
                    <span class="lead-title-name">${escapeHtml(lead.full_name)}</span>
                    ${lead.priority ? `<span class="badge badge-high-priority">${escapeHtml(lead.priority)}</span>` : '<span class="badge badge-dnd">No priority recorded</span>'}
                  </div>
                  <div class="lead-role-company">
                    <span>${escapeHtml(lead.designation)}</span>
                    <span>•</span>
                    <a href="#accounts?id=${lead.company_id}" style="font-weight: 700;">${escapeHtml(lead.company_name || 'Account')}</a>
                    <span>•</span>
                    <span>${escapeHtml(lead.location || 'Location not recorded')}</span>
                  </div>

                  <div class="lead-quick-channels">
                    ${safeUrl(lead.linkedin_url)
                      ? `<a class="lead-channel-icon-btn" title="Open LinkedIn profile (user-initiated)" href="${escapeHtml(safeUrl(lead.linkedin_url))}" target="_blank" rel="noopener noreferrer">
                          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M16 8a6 6 0 0 1 6 6v7h-4v-7a2 2 0 0 0-2-2 2 2 0 0 0-2 2v7h-4v-7a6 6 0 0 1 6-6z"></path><rect x="2" y="9" width="4" height="12"></rect><circle cx="4" cy="4" r="2"></circle></svg>
                        </a>`
                      : '<span class="lead-channel-icon-btn is-disabled" title="No LinkedIn URL recorded">in</span>'}
                    ${AppState.can('ai.use')
                      ? `<button class="lead-channel-icon-btn" title="Draft an email with Nova" onclick="RelationshipsPage.openEmailModal()">
                          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"></path><polyline points="22,6 12,13 2,6"></polyline></svg>
                        </button>`
                      : ''}
                    ${lead.email
                      ? `<a class="lead-channel-icon-btn" title="Send email from your own email client" href="mailto:${escapeHtml(lead.email)}">
                          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"></path><polyline points="22,6 12,13 2,6"></polyline></svg>
                        </a>`
                      : ''}
                    ${lead.phone
                      ? `<a class="lead-channel-icon-btn" title="Call ${escapeHtml(lead.phone)}" href="tel:${escapeHtml(lead.phone)}"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"></path></svg></a>`
                      : ''}
                    ${AppState.can('ai.use')
                      ? `<button class="btn btn-sm btn-secondary" onclick="RelationshipsPage.scheduleMeetingModal(${lead.id})">
                          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>
                          <span>Draft Agenda</span>
                        </button>`
                      : ''}
                  </div>
                </div>
              </div>

              <!-- Status Control Box -->
              <div class="lead-status-control-box">
                <div style="display: flex; align-items: center; justify-content: flex-end; gap: 8px;">
                  <span style="font-size: 11px; color: var(--text-muted); font-weight: 600;">Current Stage</span>
                  ${AppState.canEditRecord(lead) ? '' : '<span class="badge badge-no_benefit" style="font-size: 9px;">Read-only</span>'}
                  <select class="form-select" style="width: 150px; font-size: 12px; font-weight: 700;"
                          ${AppState.canEditRecord(lead) ? `onchange="RelationshipsPage.updateLeadStage(${lead.id}, this.value)"` : 'disabled title="Your role cannot edit this record."'}>
                    ${['Connected', 'In Conversation', 'Follow-up', 'Prospects', 'Future Prospects', 'Connection Pending', 'DND', 'No Benefit'].map((stage) => `
                      <option value="${stage}" ${lead.relationship_stage === stage ? 'selected' : ''}>${stage}</option>
                    `).join('')}
                  </select>
                </div>
                <div class="lead-meta-pill">Owner: <strong style="color: var(--text-main);">${escapeHtml(lead.owner_name || AppState.memberName(lead.owner_id))}</strong>
                  ${AppState.can('crm.assign')
                    ? `<button class="btn btn-sm btn-ghost" style="margin-left: 6px; padding: 1px 6px; font-size: 10px;" onclick="RelationshipsPage.openAssignLeadModal(${lead.id})">Change</button>`
                    : ''}
                </div>
                <div class="lead-meta-pill">Created by: <strong style="color: var(--text-main);">${escapeHtml(lead.created_by_name || (lead.created_by_user_id ? AppState.memberName(lead.created_by_user_id) : 'Not recorded'))}</strong></div>
                <div class="lead-meta-pill">Lead ID: <strong>LEAD-${String(lead.id).padStart(5, '0')}</strong></div>
              </div>
            </div>

            <!-- Workspace Tabs -->
            <div class="tabs-nav" style="margin-top: 16px; margin-bottom: 0;">
              <button class="tab-btn ${this.currentTab === 'overview' ? 'active' : ''}" onclick="RelationshipsPage.setSubTab('overview')">Overview</button>
              <button class="tab-btn ${this.currentTab === 'timeline' ? 'active' : ''}" onclick="RelationshipsPage.setSubTab('timeline')">Timeline</button>
              <button class="tab-btn ${this.currentTab === 'tasks' ? 'active' : ''}" onclick="RelationshipsPage.setSubTab('tasks')">Tasks <span class="tab-count">${lead.tasks.length}</span></button>
              <button class="tab-btn ${this.currentTab === 'notes' ? 'active' : ''}" onclick="RelationshipsPage.setSubTab('notes')">Notes</button>
              <button class="tab-btn ${this.currentTab === 'history' ? 'active' : ''}" onclick="RelationshipsPage.setSubTab('history')">History</button>
              <button class="tab-btn ${this.currentTab === 'files' ? 'active' : ''}" onclick="RelationshipsPage.setSubTab('files')">Files</button>
              <button class="tab-btn ${this.currentTab === 'opportunities' ? 'active' : ''}" onclick="RelationshipsPage.setSubTab('opportunities')">Opportunities <span class="tab-count">${lead.opportunities.length}</span></button>
            </div>
          </div>

          <!-- Dynamic Tab Content -->
          <div id="relationship-tab-content">
            ${this.renderTabContent(lead)}
          </div>
        </div>
      </div>
    `;
  }

  static avatarMarkup(name, url, className) {
    const safe = safeUrl(url);
    if (safe) {
      return `<img src="${escapeHtml(safe)}" class="${className}" alt="" />`;
    }
    return `<span class="${className} avatar-initials" aria-hidden="true">${escapeHtml(initialsFor(name))}</span>`;
  }

  static activityTimeline(activities, emptyMessage) {
    if (!activities || activities.length === 0) {
      return `<p style="color: var(--text-muted); font-size: 13px;">${escapeHtml(emptyMessage)}</p>`;
    }
    return `
      <div class="activity-timeline">
        ${activities.map((activity) => `
          <div class="timeline-event-item">
            <div class="timeline-event-dot">
              <span style="font-size: 9px; color: var(--primary);">●</span>
            </div>
            <div class="timeline-event-card">
              <div class="timeline-event-top">
                <span class="timeline-event-title">${escapeHtml(activity.subject || activity.activity_type)}</span>
                <span class="timeline-event-time">${escapeHtml(formatDateTime(activity.activity_date))} • ${escapeHtml(AppState.memberName(activity.created_by_user_id))}</span>
              </div>
              <p class="timeline-event-desc">${escapeHtml(activity.description)}</p>
              <div style="display: flex; gap: 6px; margin-top: 6px;">
                ${AppState.canEditRecord(activity)
                  ? `<button class="btn btn-sm btn-ghost" style="font-size: 10px; padding: 2px 6px;" onclick="RelationshipsPage.openEditActivityModal(${activity.id})">Edit</button>`
                  : ''}
                ${AppState.can('crm.delete')
                  ? `<button class="btn btn-sm btn-ghost" style="font-size: 10px; padding: 2px 6px; color: #DC2626;" onclick="RelationshipsPage.openDeleteActivityModal(${activity.id})">Delete</button>`
                  : ''}
              </div>
            </div>
          </div>
        `).join('')}
      </div>
    `;
  }

  static openEditActivityModal(activityId) {
    if (!AppState.can('crm.update') && AppState.role !== 'Member') {
      Toast.show('Your role cannot edit activities.', 'error');
      return;
    }
    ApiService.getActivityDetail(activityId).then((activity) => {
      if (!AppState.canEditRecord(activity)) {
        Toast.show('You cannot edit this activity.', 'error');
        return;
      }
      this.currentActivityVersion = activity.version;
      ModalManager.open({
        title: 'Edit Activity',
        contentHtml: `
          <form onsubmit="event.preventDefault(); RelationshipsPage.saveActivityEdit(${activityId});">
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
              <div class="form-group"><label class="form-label">Activity Type</label>
                <select id="activity-edit-type" class="form-select">${['Call', 'Meeting', 'Email Sent', 'Email Reply', 'LinkedIn Message', 'LinkedIn Reply', 'Proposal', 'Follow-up', 'Note', 'Other'].map((type) => `<option value="${type}" ${activity.activity_type === type ? 'selected' : ''}>${type}</option>`).join('')}</select>
              </div>
              <div class="form-group"><label class="form-label">Channel</label>
                <select id="activity-edit-channel" class="form-select"><option value="">Not recorded</option>${['LinkedIn', 'Email', 'Meeting', 'Phone', 'System'].map((channel) => `<option value="${channel}" ${activity.channel === channel ? 'selected' : ''}>${channel}</option>`).join('')}</select>
              </div>
            </div>
            <div class="form-group"><label class="form-label">Subject</label><input id="activity-edit-subject" class="form-input" value="${escapeHtml(activity.subject || '')}" /></div>
            <div class="form-group"><label class="form-label">Description</label><textarea id="activity-edit-description" class="form-textarea" rows="4" required>${escapeHtml(activity.description)}</textarea></div>
            <div class="form-group"><label class="form-label">Activity Date</label><input id="activity-edit-date" type="datetime-local" class="form-input" value="${formatDateTimeInput(activity.activity_date)}" /></div>
            <div style="text-align: right;"><button class="btn btn-primary" type="submit">Save Activity</button></div>
          </form>
        `,
      });
    }).catch((error) => Toast.show(error.message || 'Unable to load activity.', 'error'));
  }

  static async saveActivityEdit(activityId) {
    const payload = {
      activity_type: document.getElementById('activity-edit-type').value,
      channel: document.getElementById('activity-edit-channel').value || null,
      subject: document.getElementById('activity-edit-subject').value.trim() || null,
      description: document.getElementById('activity-edit-description').value.trim(),
      activity_date: document.getElementById('activity-edit-date').value
        ? zonedDateTimeToUtcISO(document.getElementById('activity-edit-date').value)
        : null,
      expected_version: this.currentActivityVersion,
    };
    try {
      await ApiService.updateActivity(activityId, payload);
      ModalManager.close();
      Toast.show('Activity updated.', 'success');
      this.render(App.workspaceContainer(), { id: this.selectedLeadId });
    } catch (error) {
      if (!showVersionConflict(error, () => this.render(App.workspaceContainer(), { id: this.selectedLeadId }))) {
        Toast.show(error.message || 'Unable to update activity.', 'error');
      }
    }
  }

  static openDeleteActivityModal(activityId) {
    if (!AppState.can('crm.delete')) {
      Toast.show('Your role cannot delete activities.', 'error');
      return;
    }
    ModalManager.open({
      title: 'Archive Activity',
      contentHtml: `
        <p style="font-size: 13px; color: var(--text-muted);">The activity will be archived from active timelines. Its audit record is retained.</p>
        <div style="display: flex; justify-content: flex-end; gap: 8px;">
          <button class="btn btn-secondary" onclick="ModalManager.close()">Cancel</button>
          <button class="btn btn-primary" style="background:#DC2626;" onclick="RelationshipsPage.confirmDeleteActivity(${activityId})">Archive Activity</button>
        </div>
      `,
    });
  }

  static async confirmDeleteActivity(activityId) {
    try {
      await ApiService.deleteActivity(activityId);
      ModalManager.close();
      Toast.show('Activity archived.', 'success');
      this.render(App.workspaceContainer(), { id: this.selectedLeadId });
    } catch (error) {
      Toast.show(error.message || 'Unable to archive activity.', 'error');
    }
  }

  static auditHistory(events) {
    if (!events.length) {
      return '<p style="color: var(--text-muted); font-size: 13px;">No audit history recorded for this relationship yet.</p>';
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
          if (changes.relationship_stage) {
            details.push(`Stage: ${changes.relationship_stage.from || 'Not recorded'} → ${changes.relationship_stage.to || 'Not recorded'}`);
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

  static renderTabContent(lead) {
    if (this.currentTab === 'tasks') {
      return `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Tasks for ${escapeHtml(lead.full_name)}</h3>
            ${AppState.canCreateCrm
              ? `<button class="btn btn-sm btn-primary" onclick="RelationshipsPage.openLeadTaskModal(${lead.id}, ${lead.company_id})">+ Add Task</button>`
              : ''}
          </div>
          <div class="card-body">
            <div style="display: flex; flex-direction: column; gap: 10px;">
              ${lead.tasks.length === 0 ? '<p style="color: var(--text-muted); font-size: 13px;">No tasks recorded for this contact.</p>' : lead.tasks.map(t => `
                <div class="action-item-row" style="background: #FFFFFF; border: 1px solid var(--border-color);">
                  <div>
                    <div style="font-weight: 700; font-size: 13px;">${escapeHtml(t.title)}</div>
                    <div style="font-size: 11px; color: var(--text-muted);">
                      ${escapeHtml(t.description || 'No notes')} •
                      ${t.due_date ? `Due ${escapeHtml(formatDate(t.due_date))}` : 'No due date'} •
                      ${escapeHtml(t.status || 'Pending')}
                    </div>
                  </div>
                  <span class="badge badge-high-priority">${escapeHtml(t.priority || 'No priority')}</span>
                </div>
              `).join('')}
            </div>
          </div>
        </div>
      `;
    }

    if (this.currentTab === 'notes') {
      const notes = (lead.recent_activities || []).filter((activity) => activity.activity_type === 'Note');
      return `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Relationship Notes</h3>
            <div style="display: flex; gap: 8px;">
              ${AppState.canEditRecord(lead)
                ? `<button class="btn btn-sm btn-secondary" onclick="RelationshipsPage.openNotesModal(${lead.id})">Edit Notes</button>`
                : ''}
              ${AppState.canCreateCrm
                ? `<button class="btn btn-sm btn-primary" onclick="RelationshipsPage.openAddLeadNoteModal(${lead.id})">+ Add Note</button>`
                : ''}
            </div>
          </div>
          <div class="card-body">
            <p style="font-size: 13px; line-height: 1.6; color: var(--text-main); white-space: pre-wrap;">${escapeHtml(lead.notes || 'No relationship summary recorded.')}</p>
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
          <div class="card-header"><h3 class="card-title">Relationship History</h3></div>
          <div class="card-body">
            <div class="lead-meta-pill" style="margin-bottom: 6px;">Created by: <strong>${escapeHtml(lead.created_by_name || (lead.created_by_user_id ? AppState.memberName(lead.created_by_user_id) : 'Not recorded'))}</strong></div>
            <div class="lead-meta-pill" style="margin-bottom: 6px;">Current owner: <strong>${escapeHtml(lead.owner_name || AppState.memberName(lead.owner_id))}</strong></div>
            <div class="lead-meta-pill" style="margin-bottom: 14px;">Record source: <strong>${escapeHtml(provenanceLabel(lead.provenance ? lead.provenance[''] : null))}</strong></div>
            ${this.auditHistory(lead.audit_events || [])}
          </div>
        </div>
      `;
    }

    if (this.currentTab === 'files') {
      return `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Files</h3>
          </div>
          <div class="card-body team-empty-state">
            <h3>File storage is not connected</h3>
            <p>No document or file integration is configured. Relationship files cannot be uploaded or listed in this slice.</p>
          </div>
        </div>
      `;
    }

    if (this.currentTab === 'timeline') {
      return `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Activity Timeline</h3>
            ${AppState.canCreateCrm
              ? `<button class="btn btn-sm btn-ghost" onclick="RelationshipsPage.logActivityModal(${lead.id}, ${lead.company_id})">+ Log Activity</button>`
              : ''}
          </div>
          <div class="card-body">
            ${this.activityTimeline(lead.recent_activities, 'No activities recorded for this contact.')}
          </div>
        </div>
      `;
    }

    if (this.currentTab === 'opportunities') {
      return `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Linked Opportunities</h3>
            ${AppState.canCreateCrm
              ? `<button class="btn btn-sm btn-primary" onclick="AccountsPage.openAddOpportunityModal(${lead.company_id})">+ Add Opportunity</button>`
              : ''}
          </div>
          <div class="card-body">
            ${lead.opportunities.length === 0
              ? '<p style="color: var(--text-muted); font-size: 13px;">No opportunities are linked to this company yet.</p>'
              : `<div style="display: flex; flex-direction: column; gap: 12px;">
                  ${lead.opportunities.map(o => `
                    <div class="top-opp-card" style="cursor: pointer;" onclick="window.location.hash='#opportunities?id=${o.id}'">
                      <div class="top-opp-left">
                        <div class="top-opp-rank">◆</div>
                        <div>
                          <div class="top-opp-title">${escapeHtml(o.title)}</div>
                          <div class="top-opp-brief">${escapeHtml(o.opportunity_type)} • ${escapeHtml(formatDealValue(o.estimated_value, o.currency))} • Stage: ${escapeHtml(o.stage || 'Not recorded')}</div>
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

    // Default Overview Tab
    const summary = lead.ai_relationship_summary;
    const linkedinUrl = safeUrl(lead.linkedin_url);
    const linkedinSource = lead.provenance ? lead.provenance['linkedin_url'] : null;
    const linkedinSourceLabel = linkedinSource
      ? provenanceLabel(linkedinSource)
      : 'Source not recorded';
    return `
      <div class="card" style="margin-bottom: 16px;">
        <div class="card-header">
          <h3 class="card-title">LinkedIn Profile Reference</h3>
          <span class="badge badge-dnd">${escapeHtml(linkedinSourceLabel)}</span>
        </div>
        <div class="card-body">
          ${linkedinUrl ? `
            <div style="display: flex; gap: 8px; flex-wrap: wrap; align-items: center;">
              <a class="btn btn-sm btn-secondary" href="${escapeHtml(linkedinUrl)}" target="_blank" rel="noopener noreferrer" title="Open LinkedIn profile in a new tab">
                Open LinkedIn profile <span aria-hidden="true">&nearr;</span>
              </a>
              <button class="btn btn-sm btn-secondary" type="button" data-linkedin-url="${escapeHtml(linkedinUrl)}" onclick="copyLinkedInUrl(this.dataset.linkedinUrl)">Copy URL</button>
              ${AppState.canEditRecord(lead)
                ? `<button class="btn btn-sm btn-ghost" type="button" onclick="RelationshipsPage.openEditLeadModal(${lead.id})">Edit URL</button>`
                : ''}
            </div>
            <p style="font-size: 12px; color: var(--text-muted); margin: 10px 0 0; word-break: break-all;">${escapeHtml(lead.linkedin_url)}</p>
            <p style="font-size: 11px; color: var(--text-subtle); margin: 8px 0 0;">
              Source: <strong>${escapeHtml(linkedinSourceLabel)}</strong> &middot; External site; opens in a new browser tab.
              BD_Copilot did not fetch or verify this LinkedIn page.
            </p>
          ` : `
            <p style="font-size: 12px; color: var(--text-muted); margin: 0;">
              No LinkedIn profile URL is recorded for this contact.
            </p>
            <p style="font-size: 11px; color: var(--text-subtle); margin: 6px 0 0;">
              A user may add a personal profile URL in the lead form. It is stored as a reference only.
            </p>
            ${AppState.canEditRecord(lead)
              ? `<button class="btn btn-sm btn-secondary" style="margin-top: 10px;" type="button" onclick="RelationshipsPage.openEditLeadModal(${lead.id})">Add LinkedIn URL</button>`
              : ''}
          `}
        </div>
      </div>

      <div class="card" style="margin-bottom: 16px; background: linear-gradient(135deg, rgba(99, 102, 241, 0.03) 0%, rgba(139, 92, 246, 0.03) 100%);">
        <div class="card-body">
          <div style="display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 8px;">
            <strong style="font-size: 13px;">Relationship Summary</strong>
            ${summary ? '<span class="badge badge-in-conversation" style="font-size: 9px;">AI-generated draft • review required</span>' : ''}
          </div>
          <p style="font-size: 13px; color: var(--text-muted); line-height: 1.55;">
            ${summary
              ? escapeHtml(summary)
              : 'No narrative summary is stored for this contact. Record activities and notes to build relationship context. Nova drafts only from workspace CRM data and never verifies external facts.'}
          </p>
          ${AppState.can('ai.use')
            ? `<button class="btn btn-sm btn-secondary" style="margin-top: 12px;" type="button" onclick="NovaCopilotComponent.triggerAction('follow_up')">Draft follow-up with Nova</button>`
            : ''}
        </div>
      </div>

      <!-- Recent Activity Feed -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">Recent Activity</h3>
          ${AppState.canCreateCrm
            ? `<button class="btn btn-sm btn-ghost" onclick="RelationshipsPage.logActivityModal(${lead.id}, ${lead.company_id})">+ Log Activity</button>`
            : ''}
        </div>
        <div class="card-body">
          ${this.activityTimeline(lead.recent_activities, 'No activities recorded for this contact.')}
        </div>
      </div>
    `;
  }

  static selectLead(leadId) {
    this.selectedLeadId = leadId;
    this.render(App.workspaceContainer(), { id: leadId });
  }

  static onSearchInput(value) {
    this.filters.search = String(value || '').trim();
    this.resetPage();
    window.clearTimeout(this.searchTimer);
    this.searchTimer = window.setTimeout(() => {
      this.render(App.workspaceContainer(), { id: this.selectedLeadId });
    }, 300);
  }

  static onOwnerFilterChange(value) {
    this.filters.owner_id = value;
    this.resetPage();
    this.render(App.workspaceContainer(), { id: this.selectedLeadId });
  }

  static onSortChange(value) {
    const [sortBy, sortDir] = String(value || 'updated_at:desc').split(':');
    this.filters.sort_by = sortBy;
    this.filters.sort_dir = sortDir;
    this.resetPage();
    this.render(App.workspaceContainer(), { id: this.selectedLeadId });
  }

  static setStageFilter(stage) {
    this.activeFilterStage = stage;
    this.filters.stage = stage;
    this.resetPage();
    this.render(App.workspaceContainer(), { id: this.selectedLeadId });
  }

  static setSubTab(tab) {
    this.currentTab = tab;
    this.render(App.workspaceContainer(), { id: this.selectedLeadId });
  }

  static async updateLeadStage(leadId, newStage) {
    if (!AppState.canWriteCrm) {
      Toast.show('Your role is read-only in this workspace.', 'error');
      return;
    }
    try {
      await ApiService.updateLead(leadId, {
        relationship_stage: newStage,
        ...expectedVersion(this.currentLead),
      });
      Toast.show(`Stage updated to ${newStage}`, 'success');
      this.render(App.workspaceContainer(), { id: leadId });
    } catch (e) {
      if (!showVersionConflict(e, () => this.render(App.workspaceContainer(), { id: leadId }))) {
        Toast.show(e.message, 'error');
      }
    }
  }

  static logActivityModal(leadId, companyId) {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot log activities in this workspace.', 'error');
      return;
    }
    ModalManager.open({
      title: 'Log New Communication / Activity',
      contentHtml: `
        <form onsubmit="event.preventDefault(); RelationshipsPage.handleSaveActivity(${leadId}, ${companyId});">
          <div class="form-group">
            <label class="form-label">Activity Type</label>
            <select id="act-type" class="form-select">
              <option value="LinkedIn Message">LinkedIn Message</option>
              <option value="LinkedIn Reply">LinkedIn Reply</option>
              <option value="Email Sent">Email Sent</option>
              <option value="Email Reply">Email Reply</option>
              <option value="Meeting">Meeting</option>
              <option value="Call">Call</option>
              <option value="Proposal">Proposal</option>
              <option value="Follow-up">Follow-up</option>
              <option value="Note">Note</option>
              <option value="File Shared">File Shared</option>
              <option value="Other">Other</option>
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">Subject</label>
            <input type="text" id="act-subject" class="form-input" placeholder="e.g. Sent rate card breakdown" required />
          </div>
          <div class="form-group">
            <label class="form-label">Description / Transcript</label>
            <textarea id="act-desc" class="form-textarea" rows="4" placeholder="Enter key points or message content..." required></textarea>
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Save Activity</button>
          </div>
        </form>
      `
    });
  }

  static async handleSaveActivity(leadId, companyId) {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot log activities in this workspace.', 'error');
      return;
    }
    const actType = document.getElementById('act-type').value;
    const subject = document.getElementById('act-subject').value;
    const desc = document.getElementById('act-desc').value;
    const channel = actType.includes('Email')
      ? 'Email'
      : (actType === 'Call' ? 'Phone' : (actType === 'Meeting' ? 'Meeting' : (actType === 'Note' ? 'System' : 'LinkedIn')));

    try {
      await ApiService.logActivity({
        lead_id: leadId,
        company_id: companyId,
        activity_type: actType,
        subject,
        description: desc,
        channel
      });
      ModalManager.close();
      Toast.show('Activity logged!', 'success');
      this.render(App.workspaceContainer(), { id: leadId });
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }

  static async openNewLeadModal(companyId = null) {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot create leads in this workspace.', 'error');
      return;
    }
    let companies = [];
    try {
      companies = await ApiService.getCompanies();
    } catch (error) {
      Toast.show(error.message || 'Unable to load workspace accounts.', 'error');
      return;
    }
    if (!companies.length) {
      Toast.show('Create an account before adding a decision maker.', 'error');
      return;
    }
    const options = companies.map((company) => `
      <option value="${company.id}" ${companyId === company.id ? 'selected' : ''}>${escapeHtml(company.company_name)}</option>
    `).join('');

    ModalManager.open({
      title: 'Add New Decision Maker / Lead',
      contentHtml: `
        <form onsubmit="event.preventDefault(); RelationshipsPage.handleSaveNewLead();">
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">First Name</label>
              <input type="text" id="lead-fn" class="form-input" required />
            </div>
            <div class="form-group">
              <label class="form-label">Last Name</label>
              <input type="text" id="lead-ln" class="form-input" required />
            </div>
          </div>
          <div class="form-group">
            <label class="form-label">Account</label>
            <select id="lead-comp-id" class="form-select" required>${options}</select>
          </div>
          <div class="form-group">
            <label class="form-label">Job Title / Designation</label>
            <input type="text" id="lead-desig" class="form-input" placeholder="e.g. Executive Producer" required />
          </div>
          <div class="form-group">
            <label class="form-label">LinkedIn Profile URL</label>
            <input type="url" id="lead-linkedin" class="form-input" placeholder="https://www.linkedin.com/in/..." />
            <p class="workspace-modal-note" style="margin: 6px 0 0; font-size: 11px;">
              Use a personal profile URL in the form https://www.linkedin.com/in/name.
              Stored as a user-provided reference only; BD_Copilot does not fetch, scrape or verify the LinkedIn page.
            </p>
          </div>
          <div class="form-group">
            <label class="form-label">Email</label>
            <input type="email" id="lead-email" class="form-input" />
          </div>
          ${AppState.can('crm.assign')
            ? `<div class="form-group">
                <label class="form-label">Responsible Owner</label>
                <select id="lead-owner-id" class="form-select">${this.ownerSelectOptions(null)}</select>
              </div>`
            : ''}
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Create Lead</button>
          </div>
        </form>
      `
    });
  }

  static async handleSaveNewLead(allowDuplicate = false) {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot create leads in this workspace.', 'error');
      return;
    }

    let payload = this.pendingLeadPayload;
    if (!payload) {
      const fn = document.getElementById('lead-fn').value.trim();
      const ln = document.getElementById('lead-ln').value.trim();
      const compId = parseInt(document.getElementById('lead-comp-id').value, 10);
      const desig = document.getElementById('lead-desig').value.trim();
      const linkedin = document.getElementById('lead-linkedin').value.trim();
      const email = document.getElementById('lead-email').value.trim();
      const ownerField = document.getElementById('lead-owner-id');
      payload = {
        first_name: fn,
        last_name: ln,
        company_id: compId,
        designation: desig,
        linkedin_url: linkedin || null,
        email: email || null,
      };
      if (ownerField && ownerField.value) payload.owner_id = parseInt(ownerField.value, 10);
    }

    if (!allowDuplicate) {
      try {
        const check = await ApiService.checkLeadDuplicates({
          full_name: `${payload.first_name} ${payload.last_name}`,
          email: payload.email || '',
          linkedin_url: payload.linkedin_url || '',
          company_id: payload.company_id,
        });
        if (check.exact_matches.length || check.possible_matches.length) {
          this.pendingLeadPayload = payload;
          this.showDuplicateWarning(
            'Lead',
            check,
            'RelationshipsPage.handleSaveNewLead(true)'
          );
          return;
        }
      } catch (error) {
        Toast.show(error.message || 'Unable to check for duplicate leads.', 'error');
        return;
      }
    }

    try {
      const newLead = await ApiService.createLead({
        ...payload,
        allow_duplicate: allowDuplicate,
      });
      this.pendingLeadPayload = null;
      ModalManager.close();
      Toast.show(`Lead ${payload.first_name} ${payload.last_name} created.`, 'success');
      this.selectedLeadId = newLead.id;
      this.render(App.workspaceContainer(), { id: newLead.id });
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }

  static showDuplicateWarning(recordLabel, check, proceedHandler) {
    const matches = [...(check.exact_matches || []), ...(check.possible_matches || [])];
    ModalManager.open({
      title: `${recordLabel} duplicate warning`,
      contentHtml: `
        <p style="font-size: 13px; color: var(--text-muted); margin-bottom: 12px;">
          The workspace already contains similar records. No automatic merge will occur.
        </p>
        <div style="display: flex; flex-direction: column; gap: 8px; max-height: 280px; overflow-y: auto;">
          ${matches.map((match) => `
            <div class="action-item-row" style="background: #FFFFFF; border: 1px solid var(--border-color);">
              <div>
                <div style="font-weight: 700; font-size: 13px;">${escapeHtml(match.name)}</div>
                <div style="font-size: 11px; color: var(--text-muted);">
                  ${escapeHtml(match.confidence === 'exact' ? 'Exact match' : 'Possible match')} •
                  ${escapeHtml(match.reason)}
                </div>
                <div style="font-size: 10px; color: var(--text-subtle);">Fields: ${escapeHtml((match.matched_fields || []).join(', '))}</div>
              </div>
              <span class="badge ${match.confidence === 'exact' ? 'badge-high-priority' : 'badge-medium-priority'}">${escapeHtml(match.confidence)}</span>
            </div>
          `).join('')}
        </div>
        <div style="display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px;">
          <button type="button" class="btn btn-secondary" onclick="ModalManager.close()">Cancel</button>
          <button type="button" class="btn btn-primary" onclick="${proceedHandler}">Continue anyway</button>
        </div>
      `,
    });
  }

  static openEditLeadModal(leadId) {
    const lead = this.currentLead && this.currentLead.id === leadId ? this.currentLead : null;
    if (!lead || !AppState.canEditRecord(lead)) {
      Toast.show('You cannot edit this lead.', 'error');
      return;
    }
    const stages = ['Connected', 'In Conversation', 'Follow-up', 'Prospects', 'Future Prospects', 'Connection Pending', 'DND', 'No Benefit'];
    const priorities = ['High', 'High Priority', 'Medium', 'Low'];
    ModalManager.open({
      title: `Edit ${lead.full_name}`,
      contentHtml: `
        <form onsubmit="event.preventDefault(); RelationshipsPage.handleSaveLeadEdit();">
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">First Name</label>
              <input type="text" id="edit-lead-fn" class="form-input" value="${escapeHtml(lead.first_name)}" required />
            </div>
            <div class="form-group">
              <label class="form-label">Last Name</label>
              <input type="text" id="edit-lead-ln" class="form-input" value="${escapeHtml(lead.last_name)}" required />
            </div>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Job Title / Designation</label>
              <input type="text" id="edit-lead-desig" class="form-input" value="${escapeHtml(lead.designation)}" required />
            </div>
            <div class="form-group">
              <label class="form-label">Department</label>
              <input type="text" id="edit-lead-department" class="form-input" value="${escapeHtml(lead.department || '')}" />
            </div>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Email</label>
              <input type="email" id="edit-lead-email" class="form-input" value="${escapeHtml(lead.email || '')}" />
            </div>
            <div class="form-group">
              <label class="form-label">Phone</label>
              <input type="text" id="edit-lead-phone" class="form-input" value="${escapeHtml(lead.phone || '')}" />
            </div>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Location</label>
              <input type="text" id="edit-lead-location" class="form-input" value="${escapeHtml(lead.location || '')}" />
            </div>
            <div class="form-group">
              <label class="form-label">LinkedIn Profile URL</label>
              <input type="url" id="edit-lead-linkedin" class="form-input" value="${escapeHtml(lead.linkedin_url || '')}" placeholder="https://www.linkedin.com/in/..." />
              <p class="workspace-modal-note" style="margin: 6px 0 0; font-size: 11px;">
                Personal profile URLs only. Clear the field to remove the stored reference. It is not fetched or verified by BD_Copilot.
              </p>
            </div>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Stage</label>
              <select id="edit-lead-stage" class="form-select">
                <option value="">Not recorded</option>
                ${stages.map((stage) => `<option value="${stage}" ${lead.relationship_stage === stage ? 'selected' : ''}>${stage}</option>`).join('')}
              </select>
            </div>
            <div class="form-group">
              <label class="form-label">Priority</label>
              <select id="edit-lead-priority" class="form-select">
                <option value="">Not recorded</option>
                ${priorities.map((priority) => `<option value="${priority}" ${lead.priority === priority ? 'selected' : ''}>${priority}</option>`).join('')}
              </select>
            </div>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label">Account</label>
              <select id="edit-lead-company" class="form-select" required>
                ${(this.companies || []).map((company) => `<option value="${company.id}" ${company.id === lead.company_id ? 'selected' : ''}>${escapeHtml(company.company_name)}</option>`).join('')}
              </select>
            </div>
            ${AppState.can('crm.assign')
              ? `<div class="form-group">
                  <label class="form-label">Responsible Owner</label>
                  <select id="edit-lead-owner" class="form-select">${this.ownerSelectOptions(lead.owner_id)}</select>
                </div>`
              : ''}
          </div>
          <div class="form-group">
            <label class="form-label">Next Follow-up</label>
            <input type="datetime-local" id="edit-lead-follow-up" class="form-input" value="${formatDateTimeInput(lead.next_follow_up_at)}" />
          </div>
          <div class="form-group">
            <label class="form-label">Relationship Summary / Notes</label>
            <textarea id="edit-lead-notes" class="form-textarea" rows="4">${escapeHtml(lead.notes || '')}</textarea>
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Save Changes</button>
          </div>
        </form>
      `,
    });
  }

  static async handleSaveLeadEdit(allowDuplicate = false) {
    const leadId = this.currentLead ? this.currentLead.id : null;
    if (!leadId || !AppState.canEditRecord(this.currentLead)) {
      Toast.show('You cannot edit this lead.', 'error');
      return;
    }

    let payload = this.pendingLeadUpdate;
    if (!payload) {
      const value = (id) => {
        const element = document.getElementById(id);
        return element ? element.value.trim() : '';
      };
      payload = {
        first_name: value('edit-lead-fn'),
        last_name: value('edit-lead-ln'),
        designation: value('edit-lead-desig'),
        department: value('edit-lead-department') || null,
        email: value('edit-lead-email') || null,
        phone: value('edit-lead-phone') || null,
        location: value('edit-lead-location') || null,
        linkedin_url: value('edit-lead-linkedin') || null,
        relationship_stage: value('edit-lead-stage') || null,
        priority: value('edit-lead-priority') || null,
        company_id: parseInt(value('edit-lead-company'), 10),
        next_follow_up_at: value('edit-lead-follow-up') || null,
        notes: value('edit-lead-notes') || null,
      };
      const ownerField = document.getElementById('edit-lead-owner');
      if (ownerField && ownerField.value) payload.owner_id = parseInt(ownerField.value, 10);
    }

    if (!allowDuplicate) {
      try {
        const check = await ApiService.checkLeadDuplicates({
          full_name: `${payload.first_name} ${payload.last_name}`,
          email: payload.email || '',
          linkedin_url: payload.linkedin_url || '',
          company_id: payload.company_id,
          exclude_id: leadId,
        });
        if (check.exact_matches.length) {
          this.pendingLeadUpdate = payload;
          this.showDuplicateWarning(
            'Lead',
            check,
            'RelationshipsPage.handleSaveLeadEdit(true)'
          );
          return;
        }
      } catch (error) {
        Toast.show(error.message || 'Unable to check for duplicate leads.', 'error');
        return;
      }
    }

    try {
      await ApiService.updateLead(leadId, {
        ...payload,
        allow_duplicate: allowDuplicate,
        ...expectedVersion(this.currentLead),
      });
      this.pendingLeadUpdate = null;
      ModalManager.close();
      Toast.show('Lead updated.', 'success');
      this.render(App.workspaceContainer(), { id: leadId });
    } catch (error) {
      if (!showVersionConflict(error, () => this.render(App.workspaceContainer(), { id: leadId }))) {
        Toast.show(error.message || 'Unable to update the lead.', 'error');
      }
    }
  }

  static openAssignLeadModal(leadId) {
    if (!AppState.can('crm.assign')) {
      Toast.show('Your role cannot reassign leads.', 'error');
      return;
    }
    const lead = this.currentLead && this.currentLead.id === leadId ? this.currentLead : null;
    ModalManager.open({
      title: 'Reassign Lead',
      contentHtml: `
        <form onsubmit="event.preventDefault(); RelationshipsPage.handleAssignLead(${leadId});">
          <div class="form-group">
            <label class="form-label">Responsible Owner</label>
            <select id="assign-lead-owner" class="form-select">${this.ownerSelectOptions(lead ? lead.owner_id : null)}</select>
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Save Owner</button>
          </div>
        </form>
      `,
    });
  }

  static async handleAssignLead(leadId) {
    if (!AppState.can('crm.assign')) {
      Toast.show('Your role cannot reassign leads.', 'error');
      return;
    }
    const ownerId = parseInt(document.getElementById('assign-lead-owner').value, 10);
    try {
      await ApiService.updateLead(leadId, {
        owner_id: ownerId,
        ...expectedVersion(this.currentLead),
      });
      ModalManager.close();
      Toast.show('Lead owner updated.', 'success');
      this.render(App.workspaceContainer(), { id: leadId });
    } catch (error) {
      if (!showVersionConflict(error, () => this.render(App.workspaceContainer(), { id: leadId }))) {
        Toast.show(error.message || 'Unable to reassign the lead.', 'error');
      }
    }
  }

  static async openDeleteLeadModal(leadId) {
    if (!AppState.can('crm.delete')) {
      Toast.show('Your role cannot delete leads.', 'error');
      return;
    }
    try {
      const impact = await ApiService.getLeadDeletionImpact(leadId);
      const counts = Object.entries(impact.counts || {})
        .map(([key, count]) => `<li>${escapeHtml(key)}: <strong>${count}</strong></li>`)
        .join('');
      ModalManager.open({
        title: 'Delete Lead — Impact Review',
        contentHtml: `
          <p style="font-size: 13px; color: var(--text-muted);">
            This lead will be archived (soft-deleted), not permanently destroyed.
            Activities, tasks, opportunities, notes and audit history remain stored.
          </p>
          <ul style="font-size: 13px; line-height: 1.7; margin: 12px 0;">${counts || '<li>No linked records.</li>'}</ul>
          <p style="font-size: 12px; color: #B45309; background: #FFFBEB; padding: 10px; border-radius: 8px;">
            ${impact.requires_confirmation ? 'Confirmation is required because related history exists.' : 'This record has no linked history.'}
          </p>
          <div style="display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px;">
            <button type="button" class="btn btn-secondary" onclick="ModalManager.close()">Cancel</button>
            <button type="button" class="btn btn-primary" style="background: #DC2626;" onclick="RelationshipsPage.confirmDeleteLead(${leadId})">Archive Lead</button>
          </div>
        `,
      });
    } catch (error) {
      Toast.show(error.message || 'Unable to load deletion impact.', 'error');
    }
  }

  static async confirmDeleteLead(leadId) {
    try {
      await ApiService.deleteLead(leadId, true);
      ModalManager.close();
      Toast.show('Lead archived. Related history was preserved.', 'success');
      this.selectedLeadId = null;
      this.render(App.workspaceContainer());
    } catch (error) {
      Toast.show(error.message || 'Unable to delete the lead.', 'error');
    }
  }

  static openAddLeadNoteModal(leadId) {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot add notes.', 'error');
      return;
    }
    ModalManager.open({
      title: 'Add Persistent Note',
      contentHtml: `
        <form onsubmit="event.preventDefault(); RelationshipsPage.handleAddLeadNote(${leadId});">
          <div class="form-group">
            <label class="form-label">Note</label>
            <textarea id="new-lead-note" class="form-textarea" rows="5" required></textarea>
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Save Note</button>
          </div>
        </form>
      `,
    });
  }

  static async handleAddLeadNote(leadId) {
    const text = document.getElementById('new-lead-note').value.trim();
    if (!text) {
      Toast.show('Note text is required.', 'error');
      return;
    }
    try {
      await ApiService.addLeadNote(leadId, text);
      ModalManager.close();
      Toast.show('Note saved.', 'success');
      this.currentTab = 'notes';
      this.render(App.workspaceContainer(), { id: leadId });
    } catch (error) {
      Toast.show(error.message || 'Unable to save the note.', 'error');
    }
  }

  static openLeadTaskModal(leadId, companyId) {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot create tasks in this workspace.', 'error');
      return;
    }
    ModalManager.open({
      title: 'Create Task for this Contact',
      contentHtml: `
        <form onsubmit="event.preventDefault(); RelationshipsPage.handleSaveLeadTask(${leadId}, ${companyId});">
          <div class="form-group">
            <label class="form-label">Task Title</label>
            <input type="text" id="lead-task-title" class="form-input" required />
          </div>
          <div class="form-group">
            <label class="form-label">Priority</label>
            <select id="lead-task-priority" class="form-select">
              <option value="High">High</option>
              <option value="Urgent">Urgent</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">Due Date</label>
            <input type="datetime-local" id="lead-task-due" class="form-input" />
          </div>
          <div class="form-group">
            <label class="form-label">Notes</label>
            <textarea id="lead-task-desc" class="form-textarea" rows="3"></textarea>
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Save Task</button>
          </div>
        </form>
      `
    });
  }

  static async handleSaveLeadTask(leadId, companyId) {
    const title = document.getElementById('lead-task-title').value.trim();
    const priority = document.getElementById('lead-task-priority').value;
    const due = document.getElementById('lead-task-due').value;
    const description = document.getElementById('lead-task-desc').value;
    try {
      await ApiService.createTask({
        title,
        priority,
        description,
        due_date: due ? zonedDateTimeToUtcISO(due) : null,
        status: 'Pending',
        task_type: 'Follow-up',
        lead_id: leadId,
        company_id: companyId,
      });
      ModalManager.close();
      Toast.show('Task created.', 'success');
      this.render(App.workspaceContainer(), { id: leadId });
    } catch (error) {
      Toast.show(error.message || 'Unable to create the task.', 'error');
    }
  }

  static openNotesModal(leadId) {
    if (!AppState.canWriteCrm) {
      Toast.show('Your role is read-only in this workspace.', 'error');
      return;
    }
    const lead = this.currentLead && this.currentLead.id === leadId ? this.currentLead : null;
    ModalManager.open({
      title: 'Edit Relationship Notes',
      contentHtml: `
        <form onsubmit="event.preventDefault(); RelationshipsPage.handleSaveNotes(${leadId});">
          <div class="form-group">
            <label class="form-label">Notes</label>
            <textarea id="lead-notes-input" class="form-textarea" rows="7">${escapeHtml(lead ? lead.notes || '' : '')}</textarea>
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Save Notes</button>
          </div>
        </form>
      `
    });
  }

  static async handleSaveNotes(leadId) {
    if (!AppState.canWriteCrm) {
      Toast.show('Your role is read-only in this workspace.', 'error');
      return;
    }
    const notes = document.getElementById('lead-notes-input').value;
    try {
      await ApiService.updateLead(leadId, {
        notes,
        ...expectedVersion(this.currentLead),
      });
      ModalManager.close();
      Toast.show('Notes saved.', 'success');
      this.render(App.workspaceContainer(), { id: leadId });
    } catch (error) {
      if (!showVersionConflict(error, () => this.render(App.workspaceContainer(), { id: leadId }))) {
        Toast.show(error.message || 'Unable to save notes.', 'error');
      }
    }
  }

  static openEmailModal() {
    if (!AppState.can('ai.use')) {
      Toast.show('Nova drafting is unavailable for your role.', 'error');
      return;
    }
    NovaCopilotComponent.triggerAction('email_draft');
  }

  static scheduleMeetingModal(leadId) {
    if (!AppState.can('ai.use')) {
      Toast.show('Nova drafting is unavailable for your role.', 'error');
      return;
    }
    NovaCopilotComponent.triggerAction('meeting_agenda');
  }
}

window.RelationshipsPage = RelationshipsPage;
