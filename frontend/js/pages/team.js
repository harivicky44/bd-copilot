// Team, invitations, audit and workspace administration.
class TeamPage {
  static activeTab = 'members';
  static data = {
    members: [],
    invitations: [],
    audit: [],
  };
  static pendingConfirm = null;
  static auditFilters = {
    actor_user_id: '',
    entity_type: '',
    action: '',
    date_from: '',
    date_to: '',
  };
  static auditPagination = { page: 1, page_size: 25, total: 0, total_pages: 0 };

  static clearCache() {
    TeamPage.data = { members: [], invitations: [], audit: [] };
    TeamPage.pendingConfirm = null;
    TeamPage.auditFilters = {
      actor_user_id: '',
      entity_type: '',
      action: '',
      date_from: '',
      date_to: '',
    };
    TeamPage.auditPagination = { page: 1, page_size: 25, total: 0, total_pages: 0 };
  }

  static get isOwner() {
    return AppState.role === 'Owner';
  }

  static canManageMembers() {
    return AppState.can('members.manage');
  }

  static canReadAudit() {
    return AppState.can('audit.read');
  }

  static allowedTabs() {
    const tabs = ['members'];
    if (TeamPage.canManageMembers()) tabs.push('invitations');
    if (TeamPage.canReadAudit()) tabs.push('audit');
    tabs.push('workspace');
    return tabs;
  }

  static async render(container, params = {}) {
    if (!AppState.ready || !AppState.currentWorkspace) return;
    const requested = params.tab || TeamPage.activeTab;
    TeamPage.activeTab = TeamPage.allowedTabs().includes(requested) ? requested : 'members';
    NovaCopilotComponent.setContext('team');

    container.innerHTML = TeamPage.renderShell();
    TeamPage.bindShell();
    await TeamPage.loadActiveTab();
  }

  static renderShell() {
    const workspace = AppState.currentWorkspace;
    const tabs = TeamPage.allowedTabs();
    const tabLabels = {
      members: 'Members',
      invitations: 'Invitations',
      audit: 'Audit history',
      workspace: 'Workspace',
    };

    return `
      <div class="team-page">
        <div class="team-page-header">
          <div>
            <h1 class="page-main-title">Team & Permissions</h1>
            <p class="page-subtitle">
              Manage access to <strong>${escapeHtml(workspace.name)}</strong>.
              You are signed in as <strong>${escapeHtml(AppState.role)}</strong>.
            </p>
          </div>
          <div class="team-header-actions">
            <span class="team-role-badge role-${escapeHtml(String(AppState.role).toLowerCase())}">${escapeHtml(AppState.role)}</span>
            ${workspace.is_demo ? '<span class="badge badge-in-conversation">Sample data</span>' : ''}
          </div>
        </div>

        <div class="team-permission-note">
          ${TeamPage.canManageMembers()
            ? 'Owner and Admin roles can manage members, roles and invitations for this workspace.'
            : 'You can view the team directory. Member, role and invitation changes require the Owner or Admin role.'}
        </div>

        <div class="tabs-nav team-tabs">
          ${tabs.map((tab) => `
            <button class="tab-btn ${tab === TeamPage.activeTab ? 'active' : ''}" data-team-tab="${tab}" type="button">
              ${tabLabels[tab]}
            </button>
          `).join('')}
        </div>

        <div id="team-tab-content"></div>
      </div>
    `;
  }

  static bindShell() {
    document.querySelectorAll('[data-team-tab]').forEach((button) => {
      button.addEventListener('click', () => {
        TeamPage.activeTab = button.dataset.teamTab;
        TeamPage.render(App.workspaceContainer(), { tab: TeamPage.activeTab });
      });
    });
  }

  static async loadActiveTab() {
    const box = document.getElementById('team-tab-content');
    if (!box) return;
    const tab = TeamPage.activeTab;

    box.innerHTML = TeamPage.loadingState(
      tab === 'members' ? 'Loading team members...'
        : tab === 'invitations' ? 'Loading invitations...'
          : tab === 'audit' ? 'Loading audit history...'
            : 'Loading workspace details...',
    );

    try {
      if (tab === 'members') {
        TeamPage.data.members = await ApiService.getMembers(AppState.workspaceId);
        AppState.members = TeamPage.data.members;
        box.innerHTML = TeamPage.renderMembers();
      } else if (tab === 'invitations') {
        if (!TeamPage.canManageMembers()) throw new Error('You do not have permission to view invitations.');
        TeamPage.data.invitations = await ApiService.getInvitations(AppState.workspaceId);
        box.innerHTML = TeamPage.renderInvitations();
        TeamPage.bindInvitationForm();
      } else if (tab === 'audit') {
        if (!TeamPage.canReadAudit()) throw new Error('You do not have permission to view audit history.');
        await TeamPage.loadAudit();
        box.innerHTML = TeamPage.renderAudit();
      } else {
        TeamPage.data.members = await ApiService.getMembers(AppState.workspaceId);
        AppState.members = TeamPage.data.members;
        box.innerHTML = TeamPage.renderWorkspace();
      }
    } catch (error) {
      box.innerHTML = TeamPage.errorState(error.message || 'Unable to load this section.', tab);
    }
  }

  static loadingState(message) {
    return `
      <div class="team-state-card">
        <div class="auth-spinner"></div>
        <p>${escapeHtml(message)}</p>
      </div>
    `;
  }

  static errorState(message, tab) {
    return `
      <div class="team-state-card team-state-error">
        <h3>Unable to load this section</h3>
        <p>${escapeHtml(message)}</p>
        <button class="btn btn-primary" type="button" onclick="TeamPage.loadActiveTab()">Retry</button>
      </div>
    `;
  }

  static emptyState(title, message) {
    return `
      <div class="team-empty-state">
        <h3>${escapeHtml(title)}</h3>
        <p>${escapeHtml(message)}</p>
      </div>
    `;
  }

  static roleOptions(selected) {
    return ['Admin', 'Manager', 'Member', 'Viewer'].map((role) => `
      <option value="${role}" ${role === selected ? 'selected' : ''}>${role}</option>
    `).join('');
  }

  static renderMembers() {
    const members = TeamPage.data.members;
    const activeCount = members.filter((member) => member.status === 'active').length;
    const suspendedCount = members.filter((member) => member.status !== 'active').length;
    const adminCount = members.filter((member) => member.role === 'Owner' || member.role === 'Admin').length;

    return `
      <div class="team-stats-grid">
        <div class="team-stat-card"><span>Total members</span><strong>${members.length}</strong></div>
        <div class="team-stat-card"><span>Active</span><strong>${activeCount}</strong></div>
        <div class="team-stat-card"><span>Suspended</span><strong>${suspendedCount}</strong></div>
        <div class="team-stat-card"><span>Owner / Admins</span><strong>${adminCount}</strong></div>
      </div>

      <div class="card team-card">
        <div class="card-header">
          <h3 class="card-title">Workspace members</h3>
          <button class="btn btn-sm btn-secondary" type="button" onclick="TeamPage.loadActiveTab()">Refresh</button>
        </div>
        <div class="card-body" style="padding: 0;">
          ${members.length === 0
            ? TeamPage.emptyState('No members found', 'This workspace does not have any memberships yet.')
            : `
              <div class="team-table-scroll">
                <table class="data-table team-table">
                  <thead>
                    <tr>
                      <th>Member</th>
                      <th>Role</th>
                      <th>Status</th>
                      <th style="text-align: right;">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${members.map((member) => TeamPage.renderMemberRow(member)).join('')}
                  </tbody>
                </table>
              </div>
            `}
        </div>
      </div>

      <p class="team-footnote">
        Members can create records and update records they own or are assigned to. Viewers are read-only.
        Only the Owner can transfer ownership or archive the workspace.
      </p>
    `;
  }

  static renderMemberRow(member) {
    const isSelf = member.user_id === AppState.user.id;
    const isOwner = member.role === 'Owner';
    const canManageThis = TeamPage.canManageMembers() && !isOwner && !isSelf;
    const statusBadge = member.status === 'active'
      ? '<span class="badge badge-active">Active</span>'
      : '<span class="badge badge-dnd">Suspended</span>';
    const initial = (member.name || member.email || '?').trim().charAt(0).toUpperCase();

    const roleCell = canManageThis
      ? `<select class="form-select team-role-select" aria-label="Role for ${escapeHtml(member.name)}"
           onchange="TeamPage.changeRole(${member.user_id}, this.value, this)">
           ${TeamPage.roleOptions(member.role)}
         </select>`
      : `<span class="team-role-badge role-${escapeHtml(member.role.toLowerCase())}">${escapeHtml(member.role)}</span>`;

    let actions = '<span class="team-muted-action">No actions available</span>';
    if (canManageThis) {
      const statusAction = member.status === 'active'
        ? `<button class="btn btn-sm btn-secondary" type="button" onclick="TeamPage.setMemberStatus(${member.user_id}, 'suspended')">Suspend</button>`
        : `<button class="btn btn-sm btn-secondary" type="button" onclick="TeamPage.setMemberStatus(${member.user_id}, 'active')">Reactivate</button>`;
      const transferAction = TeamPage.isOwner && member.status === 'active'
        ? `<button class="btn btn-sm btn-secondary" type="button" onclick="TeamPage.openTransferOwnership(${member.user_id})">Make Owner</button>`
        : '';
      actions = `
        <div class="team-row-actions">
          ${statusAction}
          ${transferAction}
          <button class="btn btn-sm btn-ghost team-danger-btn" type="button" onclick="TeamPage.removeMember(${member.user_id})">Remove</button>
        </div>
      `;
    } else if (isSelf) {
      actions = '<span class="team-muted-action">You</span>';
    } else if (isOwner) {
      actions = '<span class="team-muted-action">Owner</span>';
    }

    return `
      <tr>
        <td>
          <div class="team-member-cell" title="${member.joined_at ? `Joined ${escapeHtml(formatDateTime(member.joined_at))}` : ''}">
            <span class="team-member-avatar">${escapeHtml(initial)}</span>
            <div>
              <div class="team-member-name">
                ${escapeHtml(member.name)}
                ${isSelf ? '<span class="team-you-badge">You</span>' : ''}
              </div>
              <div class="team-member-email">${escapeHtml(member.email)}</div>
              ${member.designation ? `<div class="team-member-email">${escapeHtml(member.designation)}</div>` : ''}
            </div>
          </div>
        </td>
        <td>${roleCell}</td>
        <td>${statusBadge}</td>
        <td style="text-align: right;">${actions}</td>
      </tr>
    `;
  }

  static renderInvitations() {
    const invitations = TeamPage.data.invitations;
    return `
      <div class="team-invite-panel">
        <div class="team-invite-copy">
          <h3>Invite a teammate</h3>
          <p>Invitations are single-use, expire after seven days, and can only grant Admin, Manager, Member or Viewer access.</p>
          <div class="team-invite-delivery">
            <strong>Delivery status:</strong> each invitation shows whether its email is queued, sent,
            failed, or available only through the local development outbox. Creation confirms the
            invitation record, not that an email was delivered.
          </div>
        </div>

        <form id="team-invite-form" class="team-invite-form">
          <div class="form-group">
            <label class="form-label" for="team-invite-email">Email address</label>
            <input id="team-invite-email" class="form-input" type="email" autocomplete="off" required />
          </div>
          <div class="form-group">
            <label class="form-label" for="team-invite-role">Role</label>
            <select id="team-invite-role" class="form-select">
              <option value="Member" selected>Member</option>
              <option value="Manager">Manager</option>
              <option value="Admin">Admin</option>
              <option value="Viewer">Viewer</option>
            </select>
          </div>
          <button id="team-invite-submit" class="btn btn-primary" type="submit">Create invitation</button>
          <div id="team-invite-error" class="team-inline-error auth-hidden"></div>
        </form>
      </div>

      <div class="card team-card">
        <div class="card-header">
          <h3 class="card-title">Invitations</h3>
          <button class="btn btn-sm btn-secondary" type="button" onclick="TeamPage.loadActiveTab()">Refresh</button>
        </div>
        <div class="card-body" style="padding: 0;">
          ${invitations.length === 0
            ? TeamPage.emptyState('No invitations', 'Create an invitation to add a teammate to this workspace.')
            : `
              <div class="team-table-scroll">
                <table class="data-table team-table">
                  <thead>
                    <tr>
                      <th>Email</th>
                      <th>Role</th>
                      <th>Status</th>
                      <th>Expires</th>
                      <th style="text-align: right;">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${invitations.map((invitation) => TeamPage.renderInvitationRow(invitation)).join('')}
                  </tbody>
                </table>
              </div>
            `}
        </div>
      </div>
    `;
  }

  static invitationStatusBadge(status) {
    const map = {
      pending: ['badge-medium-priority', 'Pending'],
      accepted: ['badge-active', 'Accepted'],
      expired: ['badge-no_benefit', 'Expired'],
      revoked: ['badge-dnd', 'Revoked'],
    };
    const [className, label] = map[status] || ['badge-no_benefit', status || 'Unknown'];
    return `<span class="badge ${className}">${escapeHtml(label)}</span>`;
  }

  static deliveryLabel(delivery) {
    return ({
      sent: 'Email sent',
      pending: 'Email pending',
      processing: 'Email sending',
      retry_scheduled: 'Email retry scheduled',
      failed: 'Delivery failed',
      cancelled: 'Email superseded',
      dev_outbox: 'Development outbox',
      not_queued: 'Not queued',
    })[delivery] || 'Delivery unknown';
  }

  static renderInvitationRow(invitation) {
    const canResend = invitation.status === 'pending' || invitation.status === 'expired';
    const canRevoke = invitation.status === 'pending' || invitation.status === 'expired';
    return `
      <tr>
        <td><div class="team-member-name">${escapeHtml(invitation.email)}</div></td>
        <td><span class="team-role-badge role-${escapeHtml(String(invitation.role).toLowerCase())}">${escapeHtml(invitation.role)}</span></td>
        <td>${TeamPage.invitationStatusBadge(invitation.status)}</td>
        <td>
          ${escapeHtml(formatDateTime(invitation.expires_at))}
          <div class="team-cell-sub">Created ${escapeHtml(formatDateTime(invitation.created_at))}</div>
          <div class="team-cell-sub">${escapeHtml(TeamPage.deliveryLabel(invitation.delivery))}</div>
        </td>
        <td style="text-align: right;">
          <div class="team-row-actions">
            ${canResend ? `<button class="btn btn-sm btn-secondary" type="button" onclick="TeamPage.resendInvitation(${invitation.id})">Resend</button>` : ''}
            ${canRevoke ? `<button class="btn btn-sm btn-ghost team-danger-btn" type="button" onclick="TeamPage.revokeInvitation(${invitation.id})">Revoke</button>` : ''}
            ${!canResend && !canRevoke ? '<span class="team-muted-action">—</span>' : ''}
          </div>
        </td>
      </tr>
    `;
  }

  static bindInvitationForm() {
    const form = document.getElementById('team-invite-form');
    if (!form) return;
    form.addEventListener('submit', TeamPage.handleCreateInvitation);
  }

  static setInviteError(message) {
    const box = document.getElementById('team-invite-error');
    if (!box) return;
    if (!message) {
      box.textContent = '';
      box.classList.add('auth-hidden');
      return;
    }
    box.textContent = message;
    box.classList.remove('auth-hidden');
  }

  static async handleCreateInvitation(event) {
    event.preventDefault();
    const email = document.getElementById('team-invite-email').value.trim();
    const role = document.getElementById('team-invite-role').value;
    const button = document.getElementById('team-invite-submit');
    TeamPage.setInviteError('');
    button.disabled = true;
    button.textContent = 'Creating...';

    try {
      const created = await ApiService.createInvitation(AppState.workspaceId, email, role);
      Toast.show(
        `Invitation created for ${email}. ${TeamPage.deliveryLabel(created.delivery)}.`,
        created.delivery === 'failed' ? 'error' : 'success'
      );
      TeamPage.data.invitations = await ApiService.getInvitations(AppState.workspaceId);
      document.getElementById('team-tab-content').innerHTML = TeamPage.renderInvitations();
      TeamPage.bindInvitationForm();
    } catch (error) {
      TeamPage.setInviteError(error.status === 503
        ? 'Invitation delivery is not configured in this environment.'
        : (error.message || 'Unable to create the invitation.'));
      button.disabled = false;
      button.textContent = 'Create invitation';
    }
  }

  static async resendInvitation(invitationId) {
    try {
      const resent = await ApiService.resendInvitation(AppState.workspaceId, invitationId);
      Toast.show(`Invitation resent. ${TeamPage.deliveryLabel(resent.delivery)}.`, 'success');
      await TeamPage.loadActiveTab();
    } catch (error) {
      Toast.show(error.message || 'Unable to resend the invitation.', 'error');
    }
  }

  static revokeInvitation(invitationId) {
    const invitation = TeamPage.data.invitations.find((item) => item.id === invitationId);
    if (!invitation) return;
    const email = invitation.email;
    TeamPage.openConfirm({
      title: 'Revoke invitation?',
      messageHtml: `The invitation for <strong>${escapeHtml(email)}</strong> will stop working immediately. This cannot be undone.`,
      confirmLabel: 'Revoke invitation',
      danger: true,
      onConfirm: async () => {
        await ApiService.revokeInvitation(AppState.workspaceId, invitationId);
        Toast.show('Invitation revoked.', 'success');
        await TeamPage.loadActiveTab();
      },
    });
  }

  static async loadAudit() {
    const params = {
      ...TeamPage.auditFilters,
      page: TeamPage.auditPagination.page,
      page_size: TeamPage.auditPagination.page_size,
    };
    const result = await ApiService.getAudit(AppState.workspaceId, params);
    TeamPage.data.audit = ApiService.items(result);
    if (!Array.isArray(result)) {
      TeamPage.auditPagination = {
        page: result.page,
        page_size: result.page_size,
        total: result.total,
        total_pages: result.total_pages,
      };
    } else {
      TeamPage.auditPagination = {
        page: 1,
        page_size: TeamPage.data.audit.length || 25,
        total: TeamPage.data.audit.length,
        total_pages: TeamPage.data.audit.length ? 1 : 0,
      };
    }
  }

  static auditActorOptions(selected) {
    return [
      '<option value="">All actors</option>',
      ...AppState.activeMembers.map((member) => `
        <option value="${member.user_id}" ${String(selected) === String(member.user_id) ? 'selected' : ''}>${escapeHtml(member.name)}</option>
      `),
    ].join('');
  }

  static renderAudit() {
    const events = TeamPage.data.audit;
    const filters = TeamPage.auditFilters;
    return `
      <div class="card team-card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Audit history</h3>
            <p class="team-card-subtitle">Workspace-scoped, append-only events. Sensitive values and secret material are never logged.</p>
          </div>
          <button class="btn btn-sm btn-secondary" type="button" onclick="TeamPage.loadActiveTab()">Refresh</button>
        </div>
        <div class="card-body" style="border-bottom: 1px solid var(--border-light);">
          <div style="display: flex; gap: 10px; flex-wrap: wrap; align-items: end;">
            <div class="form-group" style="min-width: 150px; margin: 0;">
              <label class="form-label">Actor</label>
              <select id="audit-filter-actor" class="form-select">${TeamPage.auditActorOptions(filters.actor_user_id)}</select>
            </div>
            <div class="form-group" style="min-width: 140px; margin: 0;">
              <label class="form-label">Entity</label>
              <select id="audit-filter-entity" class="form-select">
                <option value="">All entities</option>
                ${['company', 'lead', 'opportunity', 'task', 'activity', 'goal', 'signal', 'setting', 'ai_provider', 'ai_usage_policy', 'workspace', 'membership', 'invitation'].map((value) => `<option value="${value}" ${filters.entity_type === value ? 'selected' : ''}>${value.replace(/_/g, ' ')}</option>`).join('')}
              </select>
            </div>
            <div class="form-group" style="min-width: 170px; margin: 0;">
              <label class="form-label">Action contains</label>
              <input id="audit-filter-action" class="form-input" value="${escapeHtml(filters.action)}" placeholder="e.g. lead." />
            </div>
            <div class="form-group" style="min-width: 135px; margin: 0;">
              <label class="form-label">From</label>
              <input id="audit-filter-from" class="form-input" type="date" value="${escapeHtml(filters.date_from)}" />
            </div>
            <div class="form-group" style="min-width: 135px; margin: 0;">
              <label class="form-label">To</label>
              <input id="audit-filter-to" class="form-input" type="date" value="${escapeHtml(filters.date_to)}" />
            </div>
            <button class="btn btn-primary" type="button" onclick="TeamPage.applyAuditFilters()">Apply</button>
            <button class="btn btn-secondary" type="button" onclick="TeamPage.resetAuditFilters()">Clear</button>
          </div>
        </div>
        <div class="card-body" style="padding: 0;">
          ${events.length === 0
            ? TeamPage.emptyState('No audit events', 'No events match these filters. Audit activity will appear after members, invitations or records change.')
            : `
              <div class="team-table-scroll">
                <table class="data-table team-table team-audit-table">
                  <thead>
                    <tr>
                      <th>When</th>
                      <th>Action</th>
                      <th>Actor</th>
                      <th>Target</th>
                      <th>Changed fields / details</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${events.map((event) => TeamPage.renderAuditRow(event)).join('')}
                  </tbody>
                </table>
              </div>
            `}
        </div>
        ${PaginationComponent.render(TeamPage.auditPagination, 'TeamPage.goToAuditPage', 'TeamPage.changeAuditPageSize')}
      </div>
      <p class="team-footnote">Workspace audit is visible to Owners and Admins. Record-level history follows the permission of the record detail page.</p>
    `;
  }

  static renderAuditRow(event) {
    const actor = event.actor_name
      || (event.actor_user_id ? AppState.memberName(event.actor_user_id) : 'System');
    const changes = event.metadata && event.metadata.changes
      ? Object.entries(event.metadata.changes).map(([field, change]) => {
        if (!change || typeof change !== 'object') return `${field}: changed`;
        if (change.changed) return `${field}: changed`;
        if (Object.prototype.hasOwnProperty.call(change, 'from') || Object.prototype.hasOwnProperty.call(change, 'to')) {
          return `${field}: ${change.from ?? '—'} → ${change.to ?? '—'}`;
        }
        return `${field}: changed`;
      })
      : [];
    const extras = event.metadata
      ? Object.entries(event.metadata)
        .filter(([key]) => key !== 'changes')
        .map(([key, value]) => `${key}: ${typeof value === 'object' ? JSON.stringify(value) : value}`)
      : [];
    const details = [...changes, ...extras].join(' · ') || '—';
    return `
      <tr>
        <td class="team-audit-date">${escapeHtml(formatDateTime(event.created_at))}</td>
        <td><code class="team-audit-action">${escapeHtml(event.action)}</code></td>
        <td>${escapeHtml(actor)}</td>
        <td>${event.entity_type ? `${escapeHtml(event.entity_type)}${event.entity_id ? ` #${event.entity_id}` : ''}` : '—'}</td>
        <td class="team-audit-meta">${escapeHtml(details)}</td>
      </tr>
    `;
  }

  static goToAuditPage(page) {
    TeamPage.auditPagination.page = Math.max(1, Number(page || 1));
    TeamPage.loadActiveTab();
  }

  static changeAuditPageSize(size) {
    TeamPage.auditPagination.page_size = Number(size || 25);
    TeamPage.auditPagination.page = 1;
    TeamPage.loadActiveTab();
  }

  static async applyAuditFilters() {
    TeamPage.auditFilters = {
      actor_user_id: document.getElementById('audit-filter-actor')?.value || '',
      entity_type: document.getElementById('audit-filter-entity')?.value || '',
      action: document.getElementById('audit-filter-action')?.value.trim() || '',
      date_from: document.getElementById('audit-filter-from')?.value || '',
      date_to: document.getElementById('audit-filter-to')?.value || '',
    };
    TeamPage.auditPagination.page = 1;
    await TeamPage.loadActiveTab();
  }

  static async resetAuditFilters() {
    TeamPage.auditFilters = {
      actor_user_id: '',
      entity_type: '',
      action: '',
      date_from: '',
      date_to: '',
    };
    TeamPage.auditPagination.page = 1;
    await TeamPage.loadActiveTab();
  }

  static renderWorkspace() {
    const workspace = AppState.currentWorkspace;
    const owner = TeamPage.data.members.find((member) => member.role === 'Owner');
    return `
      <div class="team-workspace-grid">
        <div class="card team-card">
          <div class="card-header">
            <h3 class="card-title">Workspace details</h3>
          </div>
          <div class="card-body">
            <div class="team-detail-list">
              <div><span>Name</span><strong>${escapeHtml(workspace.name)}</strong></div>
              <div><span>Slug</span><strong><code>${escapeHtml(workspace.slug)}</code></strong></div>
              <div><span>Your role</span><strong>${escapeHtml(AppState.role)}</strong></div>
              <div><span>Owner</span><strong>${owner ? `${escapeHtml(owner.name)} (${escapeHtml(owner.email)})` : 'Not assigned'}</strong></div>
              <div><span>Created</span><strong>${escapeHtml(formatDateTime(workspace.created_at))}</strong></div>
              <div><span>Data</span><strong>${workspace.is_demo ? 'Sample workspace data' : 'Workspace data'}</strong></div>
            </div>
          </div>
        </div>

        <div class="card team-card">
          <div class="card-header">
            <h3 class="card-title">Workspace access</h3>
          </div>
          <div class="card-body">
            <p class="team-muted-paragraph">
              CRM records, goals, settings and audit history are isolated to this workspace.
              Only active memberships can read or change them. Switching workspace changes the server-side
              session selection and clears the current CRM view.
            </p>
            <a href="#team?tab=members" class="btn btn-secondary" style="margin-top: 12px;">View members</a>
          </div>
        </div>
      </div>

      <div class="team-danger-zone">
        <div>
          <h3>Danger zone</h3>
          <p>Archiving deactivates this workspace for every member. CRM data is retained but becomes inaccessible until restored by an administrator.</p>
        </div>
        ${AppState.can('workspace.archive')
          ? `<button class="btn btn-danger" type="button" onclick="TeamPage.openArchiveWorkspace()">Archive workspace</button>`
          : '<span class="team-muted-action">Only the workspace Owner can archive it.</span>'}
      </div>
    `;
  }

  static changeRole(userId, role, selectElement) {
    const member = TeamPage.data.members.find((item) => item.user_id === userId);
    if (!member || member.role === role) return;
    TeamPage.openConfirm({
      title: 'Change member role?',
      messageHtml: `Change <strong>${escapeHtml(member.name)}</strong> from <strong>${escapeHtml(member.role)}</strong> to <strong>${escapeHtml(role)}</strong>?`,
      confirmLabel: 'Change role',
      onConfirm: async () => {
        await ApiService.updateMember(AppState.workspaceId, userId, { role });
        Toast.show(`${member.name} is now ${role}.`, 'success');
        await TeamPage.refreshMembers();
      },
    });
    if (selectElement) selectElement.value = member.role;
  }

  static setMemberStatus(userId, status) {
    const member = TeamPage.data.members.find((item) => item.user_id === userId);
    if (!member) return;
    const name = member.name;
    const verb = status === 'active' ? 'reactivate' : 'suspend';
    TeamPage.openConfirm({
      title: `${status === 'active' ? 'Reactivate' : 'Suspend'} member?`,
      messageHtml: status === 'active'
        ? `Reactivate <strong>${escapeHtml(name)}</strong>? They will regain access to this workspace.`
        : `Suspend <strong>${escapeHtml(name)}</strong>? They will immediately lose access to this workspace until reactivated.`,
      confirmLabel: `${status === 'active' ? 'Reactivate' : 'Suspend'} member`,
      danger: status !== 'active',
      onConfirm: async () => {
        await ApiService.updateMember(AppState.workspaceId, userId, { status });
        Toast.show(`${name} was ${verb}d.`, 'success');
        await TeamPage.refreshMembers();
      },
    });
  }

  static removeMember(userId) {
    const member = TeamPage.data.members.find((item) => item.user_id === userId);
    if (!member) return;
    const name = member.name;
    TeamPage.openConfirm({
      title: 'Remove workspace member?',
      messageHtml: `Remove <strong>${escapeHtml(name)}</strong> from this workspace? Their CRM records are retained, but they lose access immediately. This cannot be undone from this screen.`,
      confirmLabel: 'Remove member',
      danger: true,
      onConfirm: async () => {
        await ApiService.removeMember(AppState.workspaceId, userId);
        Toast.show(`${name} was removed from the workspace.`, 'success');
        await TeamPage.refreshMembers();
      },
    });
  }

  static openTransferOwnership(userId) {
    const member = TeamPage.data.members.find((item) => item.user_id === userId);
    if (!member) return;
    const name = member.name;
    if (!TeamPage.isOwner) {
      Toast.show('Only the current Owner can transfer ownership.', 'error');
      return;
    }
    TeamPage.pendingConfirm = async () => {
      await ApiService.transferOwnership(AppState.workspaceId, userId);
      const current = await ApiService.getCurrentWorkspace();
      AppState.applyCurrent(current);
      HeaderComponent.updateUserAndWorkspace();
      Toast.show(`Ownership transferred to ${name}. You are now an Admin.`, 'success');
      await TeamPage.refreshMembers();
    };
    ModalManager.open({
      title: 'Transfer workspace ownership',
      contentHtml: `
        <div class="team-confirm-panel">
          <p>Transfer ownership to <strong>${escapeHtml(name)}</strong>?</p>
          <p class="team-muted-paragraph">
            The new Owner will control workspace administration, ownership transfer and archiving.
            Your role will be changed to Admin. This action cannot be undone by you after it is completed.
          </p>
        </div>
      `,
      footerHtml: `
        <button class="btn btn-secondary" type="button" onclick="TeamPage.cancelConfirm()">Cancel</button>
        <button id="team-confirm-btn" class="btn btn-danger" type="button" onclick="TeamPage.runConfirm()">Transfer ownership</button>
      `,
    });
  }

  static openArchiveWorkspace() {
    const workspace = AppState.currentWorkspace;
    TeamPage.pendingConfirm = async () => {
      await ApiService.archiveWorkspace(workspace.id);
      TeamPage.clearCache();
      Toast.show('Workspace archived.', 'success');
      await App.handleWorkspaceArchived();
    };
    ModalManager.open({
      title: 'Archive workspace',
      contentHtml: `
        <div class="team-confirm-panel">
          <p>Archive <strong>${escapeHtml(workspace.name)}</strong>?</p>
          <p class="team-muted-paragraph">
            All members will lose access immediately. CRM data is retained, but this workspace cannot be
            selected again. This action is intended for retiring a workspace permanently.
          </p>
          <label class="form-label" for="team-archive-confirm">Type the workspace name to confirm</label>
          <input id="team-archive-confirm" class="form-input" type="text" autocomplete="off" />
        </div>
      `,
      footerHtml: `
        <button class="btn btn-secondary" type="button" onclick="TeamPage.cancelConfirm()">Cancel</button>
        <button id="team-confirm-btn" class="btn btn-danger" type="button" onclick="TeamPage.confirmArchiveWorkspace()">Archive workspace</button>
      `,
    });
  }

  static confirmArchiveWorkspace() {
    const workspace = AppState.currentWorkspace;
    const input = document.getElementById('team-archive-confirm');
    if (!input || input.value.trim() !== workspace.name) {
      Toast.show('Type the workspace name exactly to confirm archiving.', 'error');
      return;
    }
    return TeamPage.runConfirm();
  }

  static openConfirm({ title, messageHtml, confirmLabel = 'Confirm', danger = false, onConfirm }) {
    TeamPage.pendingConfirm = onConfirm;
    ModalManager.open({
      title,
      contentHtml: `<div class="team-confirm-panel"><p>${messageHtml}</p></div>`,
      footerHtml: `
        <button class="btn btn-secondary" type="button" onclick="TeamPage.cancelConfirm()">Cancel</button>
        <button id="team-confirm-btn" class="btn ${danger ? 'btn-danger' : 'btn-primary'}" type="button" onclick="TeamPage.runConfirm()">${escapeHtml(confirmLabel)}</button>
      `,
    });
  }

  static cancelConfirm() {
    TeamPage.pendingConfirm = null;
    ModalManager.close();
  }

  static async runConfirm() {
    const action = TeamPage.pendingConfirm;
    if (!action) {
      ModalManager.close();
      return;
    }
    const button = document.getElementById('team-confirm-btn');
    if (button) {
      button.disabled = true;
      button.textContent = 'Working...';
    }
    try {
      await action();
      TeamPage.pendingConfirm = null;
      ModalManager.close();
    } catch (error) {
      Toast.show(error.message || 'The action could not be completed.', 'error');
      if (button) {
        button.disabled = false;
        button.textContent = 'Retry';
      }
    }
  }

  static async refreshMembers() {
    TeamPage.data.members = await ApiService.getMembers(AppState.workspaceId);
    AppState.members = TeamPage.data.members;
    const box = document.getElementById('team-tab-content');
    if (box && TeamPage.activeTab === 'members') {
      box.innerHTML = TeamPage.renderMembers();
    } else if (box && TeamPage.activeTab === 'workspace') {
      box.innerHTML = TeamPage.renderWorkspace();
    }
  }
}

window.TeamPage = TeamPage;
