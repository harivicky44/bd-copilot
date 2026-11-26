// Page 2: Relationships / Lead Workspace
class RelationshipsPage {
  static selectedLeadId = 1;
  static currentTab = 'overview';
  static activeFilterStage = 'all';

  static async render(container, params = {}) {
    if (params.id) {
      this.selectedLeadId = parseInt(params.id, 10);
    }
    if (params.stage) {
      this.activeFilterStage = params.stage;
    }

    container.innerHTML = `
      <div style="padding: 40px; text-align: center; color: var(--text-muted);">
        <svg style="animation: spin 1s linear infinite;" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        <p style="margin-top: 10px; font-size: 13px;">Loading Relationship Workspace...</p>
      </div>
    `;

    try {
      const allLeads = await ApiService.getLeads();
      const leads = this.filterByStage(allLeads);
      const companies = await ApiService.getCompanies();

      if (!allLeads.length) {
        this.renderEmpty(container, 'No leads in this workspace', 'Add a decision maker to start tracking relationships, activities and opportunities.');
        return;
      }

      if (!leads.length) {
        this.renderStageEmpty(container, allLeads);
        return;
      }

      let selectedLead = leads.find((lead) => lead.id === this.selectedLeadId);
      if (!selectedLead) {
        selectedLead = leads[0] || allLeads[0];
        this.selectedLeadId = selectedLead.id;
      }

      const detail = await ApiService.getLeadDetail(this.selectedLeadId);
      NovaCopilotComponent.setContext('relationships', detail.id);
      this.renderSplitView(container, leads, allLeads, detail, companies);
    } catch (err) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load Leads</h3>
          <p style="font-size: 12px; margin-top: 6px;">${escapeHtml(err.message)}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="RelationshipsPage.render(document.getElementById('main-workspace'))">Retry</button>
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

  static renderStageEmpty(container, allLeads) {
    container.innerHTML = `
      <div class="page-header-block">
        <h1 class="page-main-title">Relationships</h1>
        <p class="page-subtitle">${allLeads.length} lead${allLeads.length === 1 ? '' : 's'} in this workspace.</p>
      </div>
      <div class="card">
        <div class="card-body team-empty-state">
          <h3>No leads in this stage</h3>
          <p>The current pipeline filter has no matching records. Choose another stage or show all leads.</p>
          <button class="btn btn-primary" type="button" style="margin-top: 14px;" onclick="RelationshipsPage.setStageFilter('all')">Show all leads</button>
        </div>
      </div>
    `;
  }

  static renderSplitView(container, leads, allLeads, lead, companies) {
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
            <input type="text" class="master-search-input" id="lead-master-search" placeholder="Search leads..." oninput="RelationshipsPage.filterLeadsList(this.value)" />
          </div>

          <div class="master-filter-pills">
            <button class="filter-pill-btn ${this.activeFilterStage === 'all' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('all')">All (${allLeads.length})</button>
            <button class="filter-pill-btn ${this.activeFilterStage === 'in_conversation' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('in_conversation')">In Conversation (${this.stageCount(allLeads, 'in_conversation')})</button>
            <button class="filter-pill-btn ${this.activeFilterStage === 'follow_up' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('follow_up')">Follow-up (${this.stageCount(allLeads, 'follow_up')})</button>
            <button class="filter-pill-btn ${this.activeFilterStage === 'connected' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('connected')">Connected (${this.stageCount(allLeads, 'connected')})</button>
            <button class="filter-pill-btn ${this.activeFilterStage === 'connection_pending' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('connection_pending')">Pending (${this.stageCount(allLeads, 'connection_pending')})</button>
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
                      <span class="badge badge-${this.normalizeStage(l.relationship_stage)}">${escapeHtml(l.relationship_stage)}</span>
                    </div>
                  </div>
                  <div class="master-item-time">${escapeHtml(l.last_activity_at ? formatDate(l.last_activity_at) : formatDate(l.updated_at))}</div>
                </div>
              `).join('')}
          </div>
        </div>

        <!-- Right Relationship Workspace Center -->
        <div class="detail-workspace-panel">
          <!-- Back Link & Header Card -->
          <div class="lead-header-card">
            <div style="margin-bottom: 12px;">
              <a href="#mission-control" style="font-size: 11px; font-weight: 700; color: var(--text-muted); display: flex; align-items: center; gap: 4px;">
                <span>← Back to Leads</span>
              </a>
            </div>

            <div class="lead-header-top">
              <div class="lead-profile-summary">
                ${this.avatarMarkup(lead.full_name, lead.avatar, 'lead-avatar-lg')}
                <div class="lead-identity-info">
                  <div class="lead-name-row">
                    <span class="lead-title-name">${escapeHtml(lead.full_name)}</span>
                    <span class="badge badge-high-priority">${escapeHtml(lead.priority)}</span>
                  </div>
                  <div class="lead-role-company">
                    <span>${escapeHtml(lead.designation)}</span>
                    <span>•</span>
                    <a href="#accounts?id=${lead.company_id}" style="font-weight: 700;">${escapeHtml(lead.company_name || 'Account')}</a>
                    <span>•</span>
                    <span>${escapeHtml(lead.location)}</span>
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
                  ${AppState.canWriteCrm ? '' : '<span class="badge badge-no_benefit" style="font-size: 9px;">Read-only</span>'}
                  <select class="form-select" style="width: 150px; font-size: 12px; font-weight: 700;"
                          ${AppState.canWriteCrm ? `onchange="RelationshipsPage.updateLeadStage(${lead.id}, this.value)"` : 'disabled title="Your role is read-only."'}>
                    ${['Connected', 'In Conversation', 'Follow-up', 'Prospects', 'Future Prospects', 'Connection Pending', 'DND', 'No Benefit'].map((stage) => `
                      <option value="${stage}" ${lead.relationship_stage === stage ? 'selected' : ''}>${stage}</option>
                    `).join('')}
                  </select>
                </div>
                <div class="lead-meta-pill">Owner: <strong style="color: var(--text-main);">${escapeHtml(AppState.memberName(lead.owner_id))}</strong></div>
                <div class="lead-meta-pill">Lead ID: <strong>LEAD-${String(lead.id).padStart(5, '0')}</strong></div>
              </div>
            </div>

            <!-- Workspace Tabs -->
            <div class="tabs-nav" style="margin-top: 16px; margin-bottom: 0;">
              <button class="tab-btn ${this.currentTab === 'overview' ? 'active' : ''}" onclick="RelationshipsPage.setSubTab('overview')">Overview</button>
              <button class="tab-btn ${this.currentTab === 'timeline' ? 'active' : ''}" onclick="RelationshipsPage.setSubTab('timeline')">Timeline</button>
              <button class="tab-btn ${this.currentTab === 'tasks' ? 'active' : ''}" onclick="RelationshipsPage.setSubTab('tasks')">Tasks <span class="tab-count">${lead.tasks.length}</span></button>
              <button class="tab-btn ${this.currentTab === 'notes' ? 'active' : ''}" onclick="RelationshipsPage.setSubTab('notes')">Notes</button>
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
                <span class="timeline-event-time">${escapeHtml(formatDateTime(activity.activity_date))}</span>
              </div>
              <p class="timeline-event-desc">${escapeHtml(activity.description)}</p>
            </div>
          </div>
        `).join('')}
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
                  <span class="badge badge-high-priority">${escapeHtml(t.priority)}</span>
                </div>
              `).join('')}
            </div>
          </div>
        </div>
      `;
    }

    if (this.currentTab === 'notes') {
      return `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Relationship Notes</h3>
            ${AppState.canWriteCrm
              ? `<button class="btn btn-sm btn-primary" onclick="RelationshipsPage.openNotesModal(${lead.id})">Edit Notes</button>`
              : ''}
          </div>
          <div class="card-body">
            <p style="font-size: 13px; line-height: 1.6; color: var(--text-main); white-space: pre-wrap;">${escapeHtml(lead.notes || 'No notes recorded for this contact.')}</p>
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
                    <div class="top-opp-card">
                      <div class="top-opp-left">
                        <div class="top-opp-rank">$</div>
                        <div>
                          <div class="top-opp-title">${escapeHtml(o.title)}</div>
                          <div class="top-opp-brief">${escapeHtml(o.opportunity_type)} • Est: ${escapeHtml(formatMoney(o.estimated_value))} • Stage: ${escapeHtml(o.stage)}</div>
                        </div>
                      </div>
                      <span class="badge badge-active">${escapeHtml(o.status)}</span>
                    </div>
                  `).join('')}
                </div>`}
          </div>
        </div>
      `;
    }

    // Default Overview Tab
    const summary = lead.ai_relationship_summary;
    return `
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
    this.render(document.getElementById('main-workspace'), { id: leadId });
  }

  static filterLeadsList(query) {
    const needle = String(query || '').trim().toLowerCase();
    document.querySelectorAll('#leads-list-scroll .master-item-row').forEach((row) => {
      row.style.display = !needle || row.textContent.toLowerCase().includes(needle) ? '' : 'none';
    });
  }

  static setStageFilter(stage) {
    this.activeFilterStage = stage;
    this.render(document.getElementById('main-workspace'));
  }

  static setSubTab(tab) {
    this.currentTab = tab;
    this.render(document.getElementById('main-workspace'), { id: this.selectedLeadId });
  }

  static async updateLeadStage(leadId, newStage) {
    if (!AppState.canWriteCrm) {
      Toast.show('Your role is read-only in this workspace.', 'error');
      return;
    }
    try {
      await ApiService.updateLead(leadId, { relationship_stage: newStage });
      Toast.show(`Stage updated to ${newStage}`, 'success');
      this.render(document.getElementById('main-workspace'), { id: leadId });
    } catch (e) {
      Toast.show(e.message, 'error');
      this.render(document.getElementById('main-workspace'), { id: leadId });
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
              <option value="Meeting">Meeting</option>
              <option value="Proposal">Proposal Sent</option>
              <option value="File Shared">File Shared</option>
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

    try {
      await ApiService.logActivity({
        lead_id: leadId,
        company_id: companyId,
        activity_type: actType,
        subject,
        description: desc,
        channel: actType.includes('Email') ? 'Email' : 'LinkedIn'
      });
      ModalManager.close();
      Toast.show('Activity logged!', 'success');
      this.render(document.getElementById('main-workspace'), { id: leadId });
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
              Stored as a user-provided reference only. The app does not scrape LinkedIn or import profile data.
            </p>
          </div>
          <div class="form-group">
            <label class="form-label">Email</label>
            <input type="email" id="lead-email" class="form-input" />
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Create Lead</button>
          </div>
        </form>
      `
    });
  }

  static async handleSaveNewLead() {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot create leads in this workspace.', 'error');
      return;
    }
    const fn = document.getElementById('lead-fn').value.trim();
    const ln = document.getElementById('lead-ln').value.trim();
    const compId = parseInt(document.getElementById('lead-comp-id').value, 10);
    const desig = document.getElementById('lead-desig').value.trim();
    const linkedin = document.getElementById('lead-linkedin').value.trim();
    const email = document.getElementById('lead-email').value.trim();

    try {
      const newLead = await ApiService.createLead({
        first_name: fn,
        last_name: ln,
        company_id: compId,
        designation: desig,
        linkedin_url: linkedin || null,
        email: email || null,
        relationship_stage: 'Prospects',
        priority: 'High',
      });
      ModalManager.close();
      Toast.show(`Lead ${fn} ${ln} created.`, 'success');
      this.selectedLeadId = newLead.id;
      this.render(document.getElementById('main-workspace'), { id: newLead.id });
    } catch (e) {
      Toast.show(e.message, 'error');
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
    const description = document.getElementById('lead-task-desc').value;
    try {
      await ApiService.createTask({
        title,
        priority,
        description,
        status: 'Pending',
        task_type: 'Follow-up',
        lead_id: leadId,
        company_id: companyId,
      });
      ModalManager.close();
      Toast.show('Task created.', 'success');
      this.render(document.getElementById('main-workspace'), { id: leadId });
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
      await ApiService.updateLead(leadId, { notes });
      ModalManager.close();
      Toast.show('Notes saved.', 'success');
      this.render(document.getElementById('main-workspace'), { id: leadId });
    } catch (error) {
      Toast.show(error.message || 'Unable to save notes.', 'error');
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
