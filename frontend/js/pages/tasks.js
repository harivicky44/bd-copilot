// Operational task workspace
class TasksPage {
  static filters = {
    search: '',
    status: '',
    priority: '',
    owner_id: '',
    due: '',
    sort_by: 'due_date',
    sort_dir: 'asc',
  };
  static searchTimer = null;
  static currentTask = null;
  static companies = [];
  static leads = [];
  static opportunities = [];
  static pagination = { page: 1, page_size: 25, total: 0, total_pages: 0 };
  static workspaceId = null;

  static async render(container, params = {}) {
    if (this.workspaceId !== AppState.workspaceId) {
      this.workspaceId = AppState.workspaceId;
      this.pagination = { page: 1, page_size: 25, total: 0, total_pages: 0 };
    }
    if (Object.keys(params).length) {
      this.filters = {
        search: '',
        status: '',
        priority: '',
        owner_id: '',
        due: '',
        sort_by: 'due_date',
        sort_dir: 'asc',
      };
    }
    if (params.opportunity_id) this.filters.opportunity_id = Number(params.opportunity_id);
    if (params.due) this.filters.due = params.due;
    if (params.status) this.filters.status = params.status;
    if (params.owner_id) this.filters.owner_id = Number(params.owner_id);
    NovaCopilotComponent.setContext('mission_control', null);
    container.innerHTML = `
      <div style="padding: 40px; text-align: center; color: var(--text-muted);">
        <svg style="animation: spin 1s linear infinite;" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        <p style="margin-top: 10px; font-size: 13px;">Loading tasks...</p>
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
      if (this.filters.status) query.status = this.filters.status;
      if (this.filters.priority) query.priority = this.filters.priority;
      if (this.filters.owner_id) query.owner_id = this.filters.owner_id;
      if (this.filters.due) query.due = this.filters.due;
      if (this.filters.opportunity_id) query.opportunity_id = this.filters.opportunity_id;
      const [result, companyResult, leadResult, opportunityResult] = await Promise.all([
        ApiService.getTasks(query),
        ApiService.getCompanies({ page: 1, page_size: 100 }),
        ApiService.getLeads({ page: 1, page_size: 100 }),
        ApiService.getOpportunities({ page: 1, page_size: 100 }),
      ]);
      const tasks = ApiService.items(result);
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
          page_size: tasks.length || 25,
          total: tasks.length,
          total_pages: tasks.length ? 1 : 0,
        };
      }
      if (
        this.pagination.total_pages > 0 &&
        this.pagination.page > this.pagination.total_pages
      ) {
        this.pagination.page = this.pagination.total_pages;
        this.render(container);
        return;
      }
      this.companies = ApiService.items(companyResult);
      this.leads = ApiService.items(leadResult);
      this.opportunities = ApiService.items(opportunityResult);
      this.renderPage(container, tasks);
    } catch (error) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load tasks</h3>
          <p style="font-size: 12px; margin-top: 6px;">${escapeHtml(error.message)}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="TasksPage.render(App.workspaceContainer())">Retry</button>
        </div>
      `;
    }
  }

  static ownerOptions(selectedId) {
    return [
      '<option value="">All owners</option>',
      ...AppState.activeMembers.map((member) => `<option value="${member.user_id}" ${Number(selectedId) === member.user_id ? 'selected' : ''}>${escapeHtml(member.name)}</option>`),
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
    return members.map((member) => `<option value="${member.user_id}" ${Number(selectedId) === member.user_id ? 'selected' : ''}>${escapeHtml(member.name)}</option>`).join('');
  }

  static dueLabel(task) {
    const labels = {
      overdue: 'Overdue',
      due_today: 'Due today',
      upcoming: 'Upcoming',
      no_due_date: 'No due date',
      completed: 'Completed',
      cancelled: 'Cancelled',
    };
    return labels[task.due_state] || 'No due date';
  }

  static renderPage(container, tasks) {
    container.innerHTML = `
      <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; margin-bottom: 18px;">
        <div class="page-header-block" style="margin: 0;">
          <h1 class="page-main-title">Tasks</h1>
          <p class="page-subtitle">Operational follow-ups with honest due-date states. In-app reminders only; no email or calendar delivery is configured.</p>
        </div>
        ${AppState.canCreateCrm
          ? '<button class="btn btn-primary" type="button" onclick="TasksPage.openCreateModal()">+ New Task</button>'
          : '<span class="badge badge-no_benefit">Read-only</span>'}
      </div>

      <div class="card" style="margin-bottom: 16px;">
        <div class="card-body" style="display: flex; gap: 10px; flex-wrap: wrap; align-items: end;">
          <div class="form-group" style="flex: 2; min-width: 220px; margin: 0;">
            <label class="form-label">Search</label>
            <input class="form-input" value="${escapeHtml(this.filters.search)}" placeholder="Task title or notes..." oninput="TasksPage.onSearchInput(this.value)" />
          </div>
          <div class="form-group" style="min-width: 140px; margin: 0;">
            <label class="form-label">Owner</label>
            <select class="form-select" onchange="TasksPage.onFilterChange('owner_id', this.value)">${this.ownerOptions(this.filters.owner_id)}</select>
          </div>
          <div class="form-group" style="min-width: 130px; margin: 0;">
            <label class="form-label">Status</label>
            <select class="form-select" onchange="TasksPage.onFilterChange('status', this.value)">
              <option value="">All statuses</option>
              ${['Pending', 'In Progress', 'Completed', 'Cancelled'].map((status) => `<option value="${status}" ${this.filters.status === status ? 'selected' : ''}>${status}</option>`).join('')}
            </select>
          </div>
          <div class="form-group" style="min-width: 130px; margin: 0;">
            <label class="form-label">Due</label>
            <select class="form-select" onchange="TasksPage.onFilterChange('due', this.value)">
              <option value="">All due dates</option>
              <option value="overdue" ${this.filters.due === 'overdue' ? 'selected' : ''}>Overdue</option>
              <option value="due_today" ${this.filters.due === 'due_today' ? 'selected' : ''}>Due today</option>
              <option value="upcoming" ${this.filters.due === 'upcoming' ? 'selected' : ''}>Upcoming</option>
              <option value="no_due_date" ${this.filters.due === 'no_due_date' ? 'selected' : ''}>No due date</option>
            </select>
          </div>
          <div class="form-group" style="min-width: 125px; margin: 0;">
            <label class="form-label">Priority</label>
            <select class="form-select" onchange="TasksPage.onFilterChange('priority', this.value)">
              <option value="">All priorities</option>
              ${['Urgent', 'High', 'Medium', 'Low'].map((priority) => `<option value="${priority}" ${this.filters.priority === priority ? 'selected' : ''}>${priority}</option>`).join('')}
            </select>
          </div>
          <div class="form-group" style="min-width: 145px; margin: 0;">
            <label class="form-label">Sort</label>
            <select class="form-select" onchange="TasksPage.onSortChange(this.value)">
              <option value="due_date:asc" ${this.filters.sort_by === 'due_date' ? 'selected' : ''}>Due date</option>
              <option value="created_at:desc" ${this.filters.sort_by === 'created_at' ? 'selected' : ''}>Newest</option>
              <option value="priority:asc" ${this.filters.sort_by === 'priority' ? 'selected' : ''}>Priority</option>
              <option value="title:asc" ${this.filters.sort_by === 'title' ? 'selected' : ''}>Title</option>
            </select>
          </div>
        </div>
      </div>

      ${tasks.length === 0
        ? `<div class="card"><div class="card-body team-empty-state">
             <h3>No tasks match these filters</h3>
             <p>Adjust the filters or create a follow-up task.</p>
             ${AppState.canCreateCrm ? '<button class="btn btn-primary" style="margin-top: 12px;" onclick="TasksPage.openCreateModal()">Create task</button>' : ''}
           </div></div>`
        : `<div class="card"><div class="card-body" style="display: flex; flex-direction: column; gap: 10px;">
            ${tasks.map((task) => this.renderTask(task)).join('')}
          </div>${PaginationComponent.render(this.pagination, 'TasksPage.goToPage', 'TasksPage.changePageSize')}</div>`}
    `;
  }

  static renderTask(task) {
    const canEdit = AppState.canEditRecord(task);
    const statusBadge = task.is_overdue
      ? 'badge-high-priority'
      : (task.status === 'Completed' ? 'badge-active' : (task.status === 'Cancelled' ? 'badge-dnd' : 'badge-medium-priority'));
    return `
      <div class="action-item-row" style="background: #FFFFFF; border: 1px solid var(--border-color); align-items: flex-start;" data-task-id="${task.id}">
        <div style="min-width: 0; flex: 1;">
          <div style="display: flex; gap: 8px; flex-wrap: wrap; align-items: center;">
            <button type="button" class="btn btn-sm btn-ghost" style="padding: 0; font-weight: 800; font-size: 13px;" onclick="TasksPage.openDetail(${task.id})">${escapeHtml(task.title)}</button>
            <span class="badge ${statusBadge}">${escapeHtml(task.status || 'Pending')}</span>
            <span class="badge ${task.is_overdue ? 'badge-high-priority' : 'badge-active'}">${escapeHtml(this.dueLabel(task))}</span>
          </div>
          <div style="font-size: 11px; color: var(--text-muted); margin-top: 4px;">
            ${escapeHtml(task.company_name || 'No company')}${task.lead_name ? ` • ${escapeHtml(task.lead_name)}` : ''}${task.opportunity_name ? ` • ${escapeHtml(task.opportunity_name)}` : ''}
          </div>
          <div style="font-size: 11px; color: var(--text-subtle); margin-top: 3px;">
            ${task.due_date ? `Due ${escapeHtml(formatDateTime(task.due_date))}` : 'No due date'} • Owner: ${escapeHtml(task.owner_name || 'Unassigned')} • ${escapeHtml(task.priority || 'No priority')}
          </div>
        </div>
        <div style="display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end;">
          ${canEdit && task.status !== 'Completed' ? `<button class="btn btn-sm btn-primary" onclick="TasksPage.quickStatus(${task.id}, 'Completed', ${Number(task.version || 1)})">Complete</button>` : ''}
          ${canEdit && task.status === 'Completed' ? `<button class="btn btn-sm btn-secondary" onclick="TasksPage.quickStatus(${task.id}, 'Pending', ${Number(task.version || 1)})">Reopen</button>` : ''}
          ${canEdit && !['Cancelled', 'Completed'].includes(task.status) ? `<button class="btn btn-sm btn-secondary" onclick="TasksPage.quickStatus(${task.id}, 'Cancelled', ${Number(task.version || 1)})">Cancel</button>` : ''}
          ${canEdit ? `<button class="btn btn-sm btn-secondary" onclick="TasksPage.openEditModal(${task.id})">Edit</button>` : ''}
        </div>
      </div>
    `;
  }

  static goToPage(page) {
    this.pagination.page = Math.max(1, Number(page || 1));
    this.render(App.workspaceContainer());
  }

  static changePageSize(size) {
    this.pagination.page_size = Number(size || 25);
    this.pagination.page = 1;
    this.render(App.workspaceContainer());
  }

  static resetPage() {
    this.pagination.page = 1;
  }

  static onSearchInput(value) {
    this.filters.search = String(value || '').trim();
    this.resetPage();
    window.clearTimeout(this.searchTimer);
    this.searchTimer = window.setTimeout(() => this.render(App.workspaceContainer()), 300);
  }

  static onFilterChange(key, value) {
    this.filters[key] = value;
    this.resetPage();
    this.render(App.workspaceContainer());
  }

  static onSortChange(value) {
    const [sortBy, sortDir] = String(value || 'due_date:asc').split(':');
    this.filters.sort_by = sortBy;
    this.filters.sort_dir = sortDir || 'asc';
    this.resetPage();
    this.render(App.workspaceContainer());
  }

  static companyOptions(selectedId) {
    return ['<option value="">No company</option>', ...this.companies.map((company) => `<option value="${company.id}" ${Number(selectedId) === company.id ? 'selected' : ''}>${escapeHtml(company.company_name)}</option>`)].join('');
  }

  static leadOptions(companyId, selectedId) {
    return ['<option value="">No contact</option>', ...this.leads.filter((lead) => !companyId || Number(lead.company_id) === Number(companyId)).map((lead) => `<option value="${lead.id}" ${Number(selectedId) === lead.id ? 'selected' : ''}>${escapeHtml(lead.full_name)}</option>`)].join('');
  }

  static opportunityOptions(companyId, selectedId) {
    return ['<option value="">No opportunity</option>', ...this.opportunities.filter((opportunity) => !companyId || Number(opportunity.company_id) === Number(companyId)).map((opportunity) => `<option value="${opportunity.id}" ${Number(selectedId) === opportunity.id ? 'selected' : ''}>${escapeHtml(opportunity.title)}</option>`)].join('');
  }

  static taskForm(task, isCreate) {
    const companyId = task.company_id || null;
    return `
      <form onsubmit="event.preventDefault(); TasksPage.saveTask(${isCreate ? 'null' : task.id});">
        <div class="form-group"><label class="form-label">Task Title</label><input id="task-form-title" class="form-input" value="${escapeHtml(task.title || '')}" required /></div>
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
          <div class="form-group"><label class="form-label">Task Type</label>
            <select id="task-form-type" class="form-select">${['Follow-up', 'Overdue Follow-up', 'Reply Awaiting Response', 'Connection Request', 'Meeting to Prepare', 'Proposal Due', 'Account Research', 'Meeting', 'Proposal', 'General'].map((type) => `<option value="${type}" ${task.task_type === type ? 'selected' : ''}>${type}</option>`).join('')}</select>
          </div>
          <div class="form-group"><label class="form-label">Priority</label>
            <select id="task-form-priority" class="form-select"><option value="">Not recorded</option>${['Urgent', 'High', 'Medium', 'Low'].map((priority) => `<option value="${priority}" ${task.priority === priority ? 'selected' : ''}>${priority}</option>`).join('')}</select>
          </div>
        </div>
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
          <div class="form-group"><label class="form-label">Due Date</label><input id="task-form-due" type="datetime-local" class="form-input" value="${formatDateTimeInput(task.due_date)}" /></div>
          <div class="form-group"><label class="form-label">Owner</label>
            ${AppState.can('crm.assign') ? `<select id="task-form-owner" class="form-select">${this.ownerSelectOptions(task.owner_id)}</select>` : `<input class="form-input" value="${escapeHtml(AppState.user ? AppState.user.name : 'Current user')}" disabled />`}
          </div>
        </div>
        <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 12px;">
          <div class="form-group"><label class="form-label">Company</label><select id="task-form-company" class="form-select" onchange="TasksPage.refreshTaskRelations()">${this.companyOptions(companyId)}</select></div>
          <div class="form-group"><label class="form-label">Contact</label><select id="task-form-lead" class="form-select">${this.leadOptions(companyId, task.lead_id)}</select></div>
          <div class="form-group"><label class="form-label">Opportunity</label><select id="task-form-opportunity" class="form-select">${this.opportunityOptions(companyId, task.opportunity_id)}</select></div>
        </div>
        <div class="form-group"><label class="form-label">Notes</label><textarea id="task-form-description" class="form-textarea" rows="3">${escapeHtml(task.description || '')}</textarea></div>
        <div style="text-align: right;"><button class="btn btn-primary" type="submit">${isCreate ? 'Create Task' : 'Save Changes'}</button></div>
      </form>
    `;
  }

  static refreshTaskRelations() {
    const companyId = Number(document.getElementById('task-form-company').value) || null;
    document.getElementById('task-form-lead').innerHTML = this.leadOptions(companyId, null);
    document.getElementById('task-form-opportunity').innerHTML = this.opportunityOptions(companyId, null);
  }

  static openCreateModal() {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot create tasks.', 'error');
      return;
    }
    ModalManager.open({
      title: 'Create Task',
      contentHtml: this.taskForm({ status: 'Pending', task_type: 'Follow-up' }, true),
    });
  }

  static openEditModal(taskId) {
    const task = this.currentTask && this.currentTask.id === taskId ? this.currentTask : null;
    if (!task || !AppState.canEditRecord(task)) {
      Toast.show('You cannot edit this task.', 'error');
      return;
    }
    ModalManager.open({
      title: `Edit ${task.title}`,
      contentHtml: this.taskForm(task, false),
    });
  }

  static async saveTask(taskId) {
    const companyId = document.getElementById('task-form-company').value;
    const payload = {
      title: document.getElementById('task-form-title').value.trim(),
      task_type: document.getElementById('task-form-type').value,
      priority: document.getElementById('task-form-priority').value || null,
      due_date: document.getElementById('task-form-due').value
        ? zonedDateTimeToUtcISO(document.getElementById('task-form-due').value)
        : null,
      company_id: companyId ? Number(companyId) : null,
      lead_id: document.getElementById('task-form-lead').value ? Number(document.getElementById('task-form-lead').value) : null,
      opportunity_id: document.getElementById('task-form-opportunity').value ? Number(document.getElementById('task-form-opportunity').value) : null,
      description: document.getElementById('task-form-description').value.trim() || null,
    };
    const ownerField = document.getElementById('task-form-owner');
    if (ownerField && ownerField.value && AppState.can('crm.assign')) {
      payload.owner_id = Number(ownerField.value);
    }
    try {
      if (taskId) {
        await ApiService.updateTask(taskId, {
          ...payload,
          ...expectedVersion(this.currentTask),
        });
        Toast.show('Task updated.', 'success');
        ModalManager.close();
        await this.openDetail(taskId);
      } else {
        payload.status = 'Pending';
        await ApiService.createTask(payload);
        Toast.show('Task created.', 'success');
        ModalManager.close();
      }
      this.render(App.workspaceContainer());
    } catch (error) {
      if (!showVersionConflict(error, () => this.render(App.workspaceContainer()))) {
        Toast.show(error.message || 'Unable to save the task.', 'error');
      }
    }
  }

  static async quickStatus(taskId, status, version = null) {
    try {
      await ApiService.updateTask(taskId, {
        status,
        ...(version !== null ? { expected_version: version } : expectedVersion(this.currentTask)),
      });
      Toast.show(`Task ${status.toLowerCase()}.`, 'success');
      ModalManager.close();
      this.render(App.workspaceContainer());
    } catch (error) {
      if (!showVersionConflict(error, () => this.render(App.workspaceContainer()))) {
        Toast.show(error.message || 'Unable to update task status.', 'error');
      }
    }
  }

  static async openDetail(taskId) {
    try {
      const task = await ApiService.getTaskDetail(taskId);
      this.currentTask = task;
      if (window.NovaCopilotComponent) {
        NovaCopilotComponent.setContext('tasks', task.id);
      }
      const events = (task.audit_events || []).map((event) => `
        <div class="timeline-event-item">
          <div class="timeline-event-dot"><span style="font-size: 9px; color: var(--primary);">●</span></div>
          <div class="timeline-event-card">
            <div class="timeline-event-top"><span class="timeline-event-title">${escapeHtml(event.action.replace(/[._]/g, ' '))}</span><span class="timeline-event-time">${escapeHtml(formatDateTime(event.created_at))} • ${escapeHtml(event.actor_name || AppState.memberName(event.actor_user_id))}</span></div>
          </div>
        </div>
      `).join('');
      ModalManager.open({
        title: task.title,
        contentHtml: `
          <div class="account-info-grid" style="margin-bottom: 14px;">
            <div class="account-info-item"><span class="info-item-label">Status</span><span class="info-item-val">${escapeHtml(task.status || 'Pending')}</span></div>
            <div class="account-info-item"><span class="info-item-label">Due</span><span class="info-item-val">${escapeHtml(task.due_date ? formatDateTime(task.due_date) : 'No due date')}</span></div>
            <div class="account-info-item"><span class="info-item-label">Due State</span><span class="info-item-val">${escapeHtml(this.dueLabel(task))}</span></div>
            <div class="account-info-item"><span class="info-item-label">Owner</span><span class="info-item-val">${escapeHtml(task.owner_name || 'Unassigned')}</span></div>
            <div class="account-info-item"><span class="info-item-label">Company</span><span class="info-item-val">${task.company_id ? `<a href="#accounts?id=${task.company_id}">${escapeHtml(task.company_name || 'Open account')}</a>` : 'Not linked'}</span></div>
            <div class="account-info-item"><span class="info-item-label">Contact</span><span class="info-item-val">${task.lead_id ? `<a href="#relationships?id=${task.lead_id}">${escapeHtml(task.lead_name || 'Open contact')}</a>` : 'Not linked'}</span></div>
            <div class="account-info-item"><span class="info-item-label">Opportunity</span><span class="info-item-val">${task.opportunity_id ? `<a href="#opportunities?id=${task.opportunity_id}">${escapeHtml(task.opportunity_name || 'Open pipeline')}</a>` : 'Not linked'}</span></div>
            <div class="account-info-item"><span class="info-item-label">Completed</span><span class="info-item-val">${escapeHtml(task.completed_at ? formatDateTime(task.completed_at) : '—')}</span></div>
          </div>
          <p style="font-size: 12px; color: var(--text-muted); white-space: pre-wrap;">${escapeHtml(task.description || 'No task notes recorded.')}</p>
          <div style="display: flex; gap: 8px; flex-wrap: wrap; margin: 12px 0;">
            ${AppState.canEditRecord(task) ? `<button class="btn btn-sm btn-secondary" onclick="TasksPage.openEditModal(${task.id})">Edit</button>` : ''}
            ${AppState.canEditRecord(task) && task.status !== 'Completed' ? `<button class="btn btn-sm btn-primary" onclick="TasksPage.quickStatus(${task.id}, 'Completed', ${Number(task.version || 1)})">Complete</button>` : ''}
            ${AppState.canEditRecord(task) && task.status === 'Completed' ? `<button class="btn btn-sm btn-secondary" onclick="TasksPage.quickStatus(${task.id}, 'Pending', ${Number(task.version || 1)})">Reopen</button>` : ''}
            ${AppState.can('crm.delete') ? `<button class="btn btn-sm btn-secondary" style="color:#DC2626;" onclick="TasksPage.archiveTask(${task.id})">Archive</button>` : ''}
          </div>
          <div class="card"><div class="card-header"><h3 class="card-title">Audit History</h3></div><div class="card-body">${events || '<p style="font-size:12px;color:var(--text-muted);">No task audit history recorded.</p>'}</div></div>
        `,
      });
    } catch (error) {
      Toast.show(error.message || 'Unable to load task details.', 'error');
    }
  }

  static async archiveTask(taskId) {
    if (!AppState.can('crm.delete')) return;
    try {
      await ApiService.deleteTask(taskId);
      ModalManager.close();
      Toast.show('Task archived. History was preserved.', 'success');
      this.currentTask = null;
      this.render(App.workspaceContainer());
    } catch (error) {
      Toast.show(error.message || 'Unable to archive task.', 'error');
    }
  }
}

window.TasksPage = TasksPage;
