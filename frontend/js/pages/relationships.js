// Page 2: Relationships / Lead Workspace
class RelationshipsPage {
  static selectedLeadId = 1;
  static currentTab = 'overview';
  static activeFilterStage = 'all';

  static async render(container, params = {}) {
    if (params.id) {
      this.selectedLeadId = parseInt(params.id);
    }
    if (params.stage) {
      this.activeFilterStage = params.stage;
    }

    NovaCopilotComponent.setContext('relationships', this.selectedLeadId);

    container.innerHTML = `
      <div style="padding: 40px; text-align: center; color: var(--text-muted);">
        <svg style="animation: spin 1s linear infinite;" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        <p style="margin-top: 10px; font-size: 13px;">Loading Relationship Workspace...</p>
      </div>
    `;

    try {
      const leads = await ApiService.getLeads({ stage: this.activeFilterStage === 'all' ? '' : this.activeFilterStage });
      let selectedLead = leads.find(l => l.id === this.selectedLeadId);
      if (!selectedLead && leads.length > 0) {
        selectedLead = leads[0];
        this.selectedLeadId = selectedLead.id;
      }

      const detail = await ApiService.getLeadDetail(this.selectedLeadId);
      this.renderSplitView(container, leads, detail);
    } catch (err) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load Leads</h3>
          <p style="font-size: 12px; margin-top: 6px;">${err.message}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="RelationshipsPage.render(document.getElementById('main-workspace'))">Retry</button>
        </div>
      `;
    }
  }

  static renderSplitView(container, leads, lead) {
    container.innerHTML = `
      <div class="split-workspace-layout">
        <!-- Left Master Lead List -->
        <div class="master-list-panel">
          <div class="master-list-header">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
              <h3 class="master-list-title" style="margin: 0;">All Leads</h3>
              <button class="btn btn-sm btn-primary" onclick="RelationshipsPage.openNewLeadModal()">+ New</button>
            </div>
            <input type="text" class="master-search-input" id="lead-master-search" placeholder="Search leads..." oninput="RelationshipsPage.filterLeadsList(this.value)" />
          </div>

          <div class="master-filter-pills">
            <button class="filter-pill-btn ${this.activeFilterStage === 'all' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('all')">All (186)</button>
            <button class="filter-pill-btn ${this.activeFilterStage === 'in_conversation' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('in_conversation')">In Conversation (41)</button>
            <button class="filter-pill-btn ${this.activeFilterStage === 'follow_up' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('follow_up')">Follow-up (18)</button>
            <button class="filter-pill-btn ${this.activeFilterStage === 'connected' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('connected')">Connected</button>
            <button class="filter-pill-btn ${this.activeFilterStage === 'connection_pending' ? 'active' : ''}" onclick="RelationshipsPage.setStageFilter('connection_pending')">Pending</button>
          </div>

          <div class="master-items-scroll" id="leads-list-scroll">
            ${leads.map(l => `
              <div class="master-item-row ${l.id === lead.id ? 'selected' : ''}" onclick="RelationshipsPage.selectLead(${l.id})">
                <img src="${l.avatar || 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=='}" class="master-item-avatar" alt="${l.full_name}" />
                <div class="master-item-info">
                  <div class="master-item-name">${l.full_name}</div>
                  <div class="master-item-sub">${l.company_name || 'VFX Studio'}</div>
                  <div style="margin-top: 2px;">
                    <span class="badge badge-${l.relationship_stage.toLowerCase().replace(/[\s-]/g, '_')}">${l.relationship_stage}</span>
                  </div>
                </div>
                <div class="master-item-time">${l.id === 1 ? '2m ago' : l.id === 2 ? '1h ago' : l.id === 3 ? '3h ago' : 'Yesterday'}</div>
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
                <img src="${lead.avatar || 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=='}" class="lead-avatar-lg" alt="${lead.full_name}" />
                <div class="lead-identity-info">
                  <div class="lead-name-row">
                    <span class="lead-title-name">${lead.full_name}</span>
                    <span class="badge badge-high-priority">${lead.priority}</span>
                    <span style="color: #F59E0B; font-size: 16px; cursor: pointer;">★</span>
                  </div>
                  <div class="lead-role-company">
                    <span>${lead.designation}</span>
                    <span>•</span>
                    <a href="#accounts?id=${lead.company_id}" style="font-weight: 700;">${lead.company_name}</a>
                    <span>•</span>
                    <span>${lead.location}</span>
                  </div>

                  <div class="lead-quick-channels">
                    <button class="lead-channel-icon-btn" title="Open LinkedIn Profile" onclick="window.open('${lead.linkedin_url || 'https://linkedin.com'}', '_blank')">
                      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M16 8a6 6 0 0 1 6 6v7h-4v-7a2 2 0 0 0-2-2 2 2 0 0 0-2 2v7h-4v-7a6 6 0 0 1 6-6z"></path><rect x="2" y="9" width="4" height="12"></rect><circle cx="4" cy="4" r="2"></circle></svg>
                    </button>
                    <button class="lead-channel-icon-btn" title="Send Email" onclick="RelationshipsPage.openEmailModal('${lead.email || ''}')">
                      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"></path><polyline points="22,6 12,13 2,6"></polyline></svg>
                    </button>
                    <button class="lead-channel-icon-btn" title="Call" onclick="Toast.show('Dialing ${lead.phone || ''}...', 'info')">
                      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"></path></svg>
                    </button>
                    <button class="btn btn-sm btn-secondary" onclick="RelationshipsPage.scheduleMeetingModal(${lead.id})">
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>
                      <span>Schedule Meeting</span>
                    </button>
                  </div>
                </div>
              </div>

              <!-- Status Control Box -->
              <div class="lead-status-control-box">
                <div style="display: flex; align-items: center; justify-content: flex-end; gap: 8px;">
                  <span style="font-size: 11px; color: var(--text-muted); font-weight: 600;">Current Stage</span>
                  <select class="form-select" style="width: 150px; font-size: 12px; font-weight: 700;" onchange="RelationshipsPage.updateLeadStage(${lead.id}, this.value)">
                    <option value="Connected" ${lead.relationship_stage === 'Connected' ? 'selected' : ''}>Connected</option>
                    <option value="In Conversation" ${lead.relationship_stage === 'In Conversation' ? 'selected' : ''}>In Conversation</option>
                    <option value="Follow-up" ${lead.relationship_stage === 'Follow-up' ? 'selected' : ''}>Follow-up</option>
                    <option value="Prospects" ${lead.relationship_stage === 'Prospects' ? 'selected' : ''}>Prospects</option>
                    <option value="Future Prospects" ${lead.relationship_stage === 'Future Prospects' ? 'selected' : ''}>Future Prospects</option>
                    <option value="Connection Pending" ${lead.relationship_stage === 'Connection Pending' ? 'selected' : ''}>Connection Pending</option>
                    <option value="DND" ${lead.relationship_stage === 'DND' ? 'selected' : ''}>DND</option>
                    <option value="No Benefit" ${lead.relationship_stage === 'No Benefit' ? 'selected' : ''}>No Benefit</option>
                  </select>
                </div>
                <div class="lead-meta-pill">Owner: <strong style="color: var(--text-main);">${lead.owner_id ? 'Demo Owner' : 'Demo Owner'}</strong></div>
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

  static renderTabContent(lead) {
    if (this.currentTab === 'tasks') {
      return `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Tasks for ${lead.full_name}</h3>
            <button class="btn btn-sm btn-primary" onclick="MissionControlPage.openNewTaskModal()">+ Add Task</button>
          </div>
          <div class="card-body">
            <div style="display: flex; flex-direction: column; gap: 10px;">
              ${lead.tasks.length === 0 ? '<p style="color: var(--text-muted); font-size: 13px;">No tasks assigned.</p>' : lead.tasks.map(t => `
                <div class="action-item-row" style="background: #FFFFFF; border: 1px solid var(--border-color);">
                  <div>
                    <div style="font-weight: 700; font-size: 13px;">${t.title}</div>
                    <div style="font-size: 11px; color: var(--text-muted);">${t.description || ''}</div>
                  </div>
                  <span class="badge badge-high-priority">${t.priority}</span>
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
            <button class="btn btn-sm btn-primary" onclick="RelationshipsPage.saveNotesModal(${lead.id})">Edit Notes</button>
          </div>
          <div class="card-body">
            <p style="font-size: 13px; line-height: 1.6; color: var(--text-main); white-space: pre-wrap;">${lead.notes || 'No notes recorded yet. Add initial discovery details or Cannes meeting takeaways.'}</p>
          </div>
        </div>
      `;
    }

    if (this.currentTab === 'opportunities') {
      return `
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Linked Opportunities</h3>
            <button class="btn btn-sm btn-primary" onclick="AccountsPage.openAddOpportunityModal(${lead.company_id})">+ Add Opportunity</button>
          </div>
          <div class="card-body">
            <div style="display: flex; flex-direction: column; gap: 12px;">
              ${lead.opportunities.map(o => `
                <div class="top-opp-card">
                  <div class="top-opp-left">
                    <div class="top-opp-rank">$</div>
                    <div>
                      <div class="top-opp-title">${o.title}</div>
                      <div class="top-opp-brief">${o.opportunity_type} • Est: $${o.estimated_value.toLocaleString()} • Stage: ${o.stage}</div>
                    </div>
                  </div>
                  <span class="badge badge-active">${o.status}</span>
                </div>
              `).join('')}
            </div>
          </div>
        </div>
      `;
    }

    // Default Overview Tab
    return `
      <!-- AI Relationship Summary Card -->
      <div class="ai-summary-card">
        <div class="ai-summary-points">
          <div style="display: flex; align-items: center; gap: 6px; margin-bottom: 6px;">
            <strong style="font-size: 13px; color: var(--text-main);">AI Relationship Summary</strong>
            <span class="badge badge-in-conversation" style="font-size: 9px;">Beta</span>
          </div>
          <div class="ai-summary-point">
            <span class="ai-point-icon">👥</span>
            <span>You connected <strong>12 days ago</strong></span>
          </div>
          <div class="ai-summary-point">
            <span class="ai-point-icon">💬</span>
            <span>You exchanged <strong>4 LinkedIn messages</strong></span>
          </div>
          <div class="ai-summary-point">
            <span class="ai-point-icon">⏰</span>
            <span>Last interaction <strong>2 days ago</strong></span>
          </div>
          <div class="ai-summary-point">
            <span class="ai-point-icon">🎯</span>
            <span>She mentioned they are <strong>busy till September</strong></span>
          </div>
          <div class="ai-summary-point">
            <span class="ai-point-icon">💼</span>
            <span>Demo Studio Bravo is hiring for <strong>Compositor</strong> (2 days ago)</span>
          </div>
        </div>

        <!-- Nova Recommendation Action -->
        <div class="nova-recommendation-box">
          <div>
            <div class="nova-rec-title">
              <span>Nova Recommendation</span>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon></svg>
            </div>
            <p class="nova-rec-desc">
              Good time to reconnect with <strong>value</strong>. Suggest sharing a relevant <strong>case study</strong> or recent work before September kickoff.
            </p>
          </div>
          <button class="btn btn-sm btn-primary" onclick="NovaCopilotComponent.triggerAction('follow_up')">
            <span>Generate Follow-up Message</span>
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="23 4 23 10 17 10"></polyline><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"></path></svg>
          </button>
        </div>
      </div>

      <!-- Recent Activity Feed -->
      <div class="card" style="margin-top: 16px;">
        <div class="card-header">
          <h3 class="card-title">Recent Activity</h3>
          <button class="btn btn-sm btn-ghost" onclick="RelationshipsPage.logActivityModal(${lead.id}, ${lead.company_id})">+ Log Activity</button>
        </div>
        <div class="card-body">
          <div class="activity-timeline">
            ${lead.recent_activities.length === 0 ? '<p style="color: var(--text-muted); font-size: 13px;">No activities recorded.</p>' : lead.recent_activities.map(a => `
              <div class="timeline-event-item">
                <div class="timeline-event-dot">
                  <span style="font-size: 9px; color: var(--primary);">●</span>
                </div>
                <div class="timeline-event-card">
                  <div class="timeline-event-top">
                    <span class="timeline-event-title">${a.subject || a.activity_type}</span>
                    <span class="timeline-event-time">${new Date(a.activity_date).toLocaleDateString()}</span>
                  </div>
                  <p class="timeline-event-desc">${a.description}</p>
                </div>
              </div>
            `).join('')}
          </div>
        </div>
      </div>
    `;
  }

  static selectLead(leadId) {
    this.selectedLeadId = leadId;
    this.render(document.getElementById('main-workspace'), { id: leadId });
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
    try {
      await ApiService.updateLead(leadId, { relationship_stage: newStage });
      Toast.show(`Stage updated to ${newStage}`, 'success');
      this.render(document.getElementById('main-workspace'), { id: leadId });
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }

  static logActivityModal(leadId, companyId) {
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

  static openNewLeadModal() {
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
            <label class="form-label">Company ID</label>
            <select id="lead-comp-id" class="form-select">
              <option value="1">Demo Studio Alpha</option>
              <option value="2">Demo Studio Bravo</option>
              <option value="3">Demo Studio Charlie</option>
              <option value="4">Demo Studio Delta</option>
              <option value="5">Demo Studio Echo</option>
              <option value="6">Demo Studio Foxtrot</option>
              <option value="7">Demo Studio Golf</option>
              <option value="8">Demo Studio Hotel</option>
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">Job Title / Designation</label>
            <input type="text" id="lead-desig" class="form-input" placeholder="e.g. Executive Producer" required />
          </div>
          <div class="form-group">
            <label class="form-label">LinkedIn Profile URL</label>
            <input type="url" id="lead-linkedin" class="form-input" placeholder="https://linkedin.com/in/..." />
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
    const fn = document.getElementById('lead-fn').value;
    const ln = document.getElementById('lead-ln').value;
    const compId = parseInt(document.getElementById('lead-comp-id').value);
    const desig = document.getElementById('lead-desig').value;
    const linkedin = document.getElementById('lead-linkedin').value;
    const email = document.getElementById('lead-email').value;

    try {
      const newLead = await ApiService.createLead({
        first_name: fn,
        last_name: ln,
        company_id: compId,
        designation: desig,
        linkedin_url: linkedin,
        email: email,
        relationship_stage: 'Prospects',
        priority: 'High Priority'
      });
      ModalManager.close();
      Toast.show(`Lead ${fn} ${ln} created!`, 'success');
      this.selectedLeadId = newLead.id;
      this.render(document.getElementById('main-workspace'), { id: newLead.id });
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }

  static openEmailModal(email) {
    NovaCopilotComponent.triggerAction('email_draft');
    Toast.show('Nova prepared email draft in right panel', 'info');
  }

  static scheduleMeetingModal(leadId) {
    NovaCopilotComponent.triggerAction('meeting_agenda');
    Toast.show('Nova drafted meeting agenda', 'info');
  }
}

window.RelationshipsPage = RelationshipsPage;
