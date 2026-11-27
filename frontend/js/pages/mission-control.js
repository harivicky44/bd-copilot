// Page 1: Mission Control (Dashboard)
class MissionControlPage {
  static currentPeriod = 'This Week';
  static customStart = '';
  static customEnd = '';

  static async render(container, params = {}) {
    NovaCopilotComponent.setContext('mission_control');
    const period = params.period || this.currentPeriod;

    if (period === 'Custom' && (!this.customStart || !this.customEnd)) {
      this.renderCustomPrompt(container);
      return;
    }

    container.innerHTML = `
      <div style="padding: 40px; text-align: center; color: var(--text-muted);">
        <svg style="animation: spin 1s linear infinite;" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        <p style="margin-top: 10px; font-size: 13px;">Loading Mission Control...</p>
      </div>
    `;

    try {
      const data = await ApiService.getDashboard(
        period,
        period === 'Custom' ? this.customStart : null,
        period === 'Custom' ? this.customEnd : null
      );
      this.currentPeriod = period;
      this.renderContent(container, data);
    } catch (err) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load Mission Control</h3>
          <p style="font-size: 12px; margin-top: 6px;">${escapeHtml(err.message)}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="MissionControlPage.render(App.workspaceContainer())">Retry</button>
        </div>
      `;
    }
  }

  static periodOptions() {
    return ['Today', 'This Week', 'This Month', 'Last Month', 'This Quarter', 'This Year', 'Custom']
      .map((period) => `<option value="${period}" ${this.currentPeriod === period ? 'selected' : ''}>${period}</option>`)
      .join('');
  }

  static customRangeInputs() {
    if (this.currentPeriod !== 'Custom') return '';
    return `
      <input id="mission-custom-start" class="form-input" type="date" style="width: 135px;" value="${escapeHtml(this.customStart)}" />
      <input id="mission-custom-end" class="form-input" type="date" style="width: 135px;" value="${escapeHtml(this.customEnd)}" />
      <button class="btn btn-sm btn-secondary" type="button" onclick="MissionControlPage.applyCustomRange()">Apply</button>
    `;
  }

  static renderCustomPrompt(container) {
    container.innerHTML = `
      <div class="page-header-block" style="display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap;">
        <div>
          <h1 class="page-main-title">Mission Control</h1>
          <p class="page-subtitle">Choose an inclusive custom date range. Dates use your profile timezone.</p>
        </div>
        <div style="display: flex; align-items: flex-end; gap: 8px; flex-wrap: wrap;">
          <select id="mission-period-select" class="form-select" style="width: 150px; font-size: 12px;" onchange="MissionControlPage.changePeriod(this.value)">
            ${this.periodOptions()}
          </select>
          <div>
            <label class="form-label" for="mission-custom-start">Start</label>
            <input id="mission-custom-start" class="form-input" type="date" value="${escapeHtml(this.customStart)}" />
          </div>
          <div>
            <label class="form-label" for="mission-custom-end">End</label>
            <input id="mission-custom-end" class="form-input" type="date" value="${escapeHtml(this.customEnd)}" />
          </div>
          <button class="btn btn-primary" type="button" onclick="MissionControlPage.applyCustomRange()">Apply range</button>
        </div>
      </div>
      <div class="card" style="padding: 24px; text-align: center;">
        <p style="font-size: 12px; color: var(--text-muted);">No custom range selected. Choose both dates and apply.</p>
      </div>
    `;
  }

  static changePeriod(period) {
    this.currentPeriod = period;
    if (period !== 'Custom') {
      this.customStart = '';
      this.customEnd = '';
    }
    this.render(App.workspaceContainer(), { period });
  }

  static applyCustomRange() {
    const start = document.getElementById('mission-custom-start');
    const end = document.getElementById('mission-custom-end');
    if (!start || !end || !start.value || !end.value) {
      Toast.show('Choose both a start and end date.', 'error');
      return;
    }
    if (end.value < start.value) {
      Toast.show('The end date must be on or after the start date.', 'error');
      return;
    }
    this.customStart = start.value;
    this.customEnd = end.value;
    this.render(App.workspaceContainer(), { period: 'Custom' });
  }

  static renderContent(container, data) {
    const today = new Date().toLocaleDateString('en-US', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
    const greeting = data.morning_brief && data.morning_brief.greeting
      ? data.morning_brief.greeting
      : 'Good morning!';
    const goals = data.business_goals || [];

    container.innerHTML = `
      ${AppState.currentWorkspace && AppState.currentWorkspace.is_demo
        ? `<div class="card" style="padding: 10px 14px; margin-bottom: 14px; border-left: 4px solid #F59E0B; font-size: 11px; color: var(--text-muted);">
             <strong>Sample data workspace.</strong> Metrics are calculated from the demonstration records in this workspace and are not live business performance.
           </div>`
        : ''}
      <div class="page-header-block" style="display: flex; justify-content: space-between; align-items: flex-start; gap: 16px;">
        <div>
          <h1 class="page-main-title">${escapeHtml(greeting)} 👋</h1>
          <p class="page-subtitle">${escapeHtml(today)} · ${escapeHtml(data.period_info ? data.period_info.label : this.currentPeriod)}</p>
        </div>
        <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
          <label style="font-size: 11px; color: var(--text-muted);">Period</label>
          <select id="mission-period-select" class="form-select" style="width: 150px; font-size: 12px;" onchange="MissionControlPage.changePeriod(this.value)">
            ${this.periodOptions()}
          </select>
          ${this.customRangeInputs()}
        </div>
      </div>

      <!-- Today's Mission Banner -->
      <div class="mission-banner-card">
        <div class="mission-kpis-wrap">
          <div class="mission-kpi-item">
            <div class="mission-kpi-icon purple">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path><circle cx="12" cy="7" r="4"></circle></svg>
            </div>
            <div class="mission-kpi-data">
              <span class="mission-kpi-value">${data.today_mission.follow_ups_due}</span>
              <span class="mission-kpi-label">Follow-ups</span>
              <span class="mission-kpi-sub">Due today</span>
            </div>
          </div>

          <div class="mission-kpi-item">
            <div class="mission-kpi-icon amber">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg>
            </div>
            <div class="mission-kpi-data">
              <span class="mission-kpi-value">${data.metrics.replies && data.metrics.replies.available !== false ? data.metrics.replies.actual : '—'}</span>
              <span class="mission-kpi-label">Replies</span>
              <span class="mission-kpi-sub">In selected period</span>
            </div>
          </div>

          <div class="mission-kpi-item">
            <div class="mission-kpi-icon green">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>
            </div>
            <div class="mission-kpi-data">
              <span class="mission-kpi-value">${data.metrics.intro_meetings && data.metrics.intro_meetings.available !== false ? data.metrics.intro_meetings.actual : '—'}</span>
              <span class="mission-kpi-label">Meetings</span>
              <span class="mission-kpi-sub">In selected period</span>
            </div>
          </div>

          <div class="mission-kpi-item">
            <div class="mission-kpi-icon pink">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line><polyline points="10 9 9 9 8 9"></polyline></svg>
            </div>
            <div class="mission-kpi-data">
              <span class="mission-kpi-value">${data.metrics.proposals && data.metrics.proposals.available !== false ? data.metrics.proposals.actual : '—'}</span>
              <span class="mission-kpi-label">Proposals</span>
              <span class="mission-kpi-sub">Sent in period</span>
            </div>
          </div>
        </div>

        <div class="mission-action-cta">
          <div class="focus-time-badge">
            <span class="focus-time-label">Estimated Focus Time</span>
            <span class="focus-time-val">${data.today_mission.estimated_focus_time}</span>
          </div>
          <button class="btn btn-primary" onclick="window.location.hash='#relationships?stage=follow_up'">
            <span>Start Working</span>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>
          </button>
        </div>
      </div>

      <!-- Calculated KPI strip -->
      <div class="mission-banner-card" style="margin-bottom: 16px;">
        <div class="mission-kpis-wrap">
          ${[
            ['New Leads', 'new_leads', 'Created in period'],
            ['Qualified Leads', 'qualified_leads', 'Qualifying history'],
            ['Intro Meetings', 'intro_meetings', 'Meeting activities'],
            ['Won Opportunities', 'won_opportunities', 'Won outcomes'],
            ['Lost Opportunities', 'lost_opportunities', 'Lost outcomes'],
          ].map(([label, key, sub]) => `
            <div class="mission-kpi-item">
              <div class="mission-kpi-data">
                <span class="mission-kpi-value">${data.metrics[key] && data.metrics[key].available !== false ? data.metrics[key].actual : '—'}</span>
                <span class="mission-kpi-label">${label}</span>
                <span class="mission-kpi-sub">${sub}</span>
              </div>
            </div>
          `).join('')}
        </div>
        <div style="display: flex; gap: 14px; flex-wrap: wrap; margin-top: 12px; font-size: 11px; color: var(--text-muted);">
          <span><strong>Pipeline:</strong> ${Object.entries(data.currency_values.pipeline_value || {}).map(([code, value]) => `${escapeHtml(code)} ${escapeHtml(formatDealValue(value, code))}`).join(' • ') || 'No recorded value'}</span>
          <span><strong>Won value:</strong> ${Object.entries(data.currency_values.won_value || {}).map(([code, value]) => `${escapeHtml(code)} ${escapeHtml(formatDealValue(value, code))}`).join(' • ') || 'No recorded value'}</span>
        </div>
      </div>

      ${(data.priorities || []).length
        ? `<div class="card" style="margin-bottom: 16px;">
             <div class="card-header">
               <h3 class="card-title">Evidence-backed priorities</h3>
               <span style="font-size: 11px; color: var(--text-muted);">Deterministic workspace rules</span>
             </div>
             <div class="card-body">
               <div style="display: flex; flex-direction: column; gap: 8px;">
                 ${data.priorities.slice(0, 5).map((priority) => `
                   <div class="action-item-row" title="Dedupe key: ${escapeHtml(priority.dedupe_key || '')}"
                        onclick="window.location.hash='${escapeHtml(String(priority.action_route || '#mission-control'))}'">
                     <div class="action-item-left" style="align-items: flex-start;">
                       <span class="badge ${priority.severity === 'urgent' ? 'badge-high-priority' : priority.severity === 'high' ? 'badge-medium-priority' : 'badge-active'}" style="font-size: 9px; text-transform: uppercase;">${escapeHtml(priority.severity || 'info')}</span>
                       <div>
                         <div class="action-item-title">${escapeHtml(priority.title || priority.signal_type || 'Workspace signal')}</div>
                         <div style="font-size: 10px; color: var(--text-muted); line-height: 1.4;">${escapeHtml(priority.reason || '')}</div>
                         <div style="font-size: 10px; color: var(--text-subtle); margin-top: 2px;">${escapeHtml(priority.suggested_action || '')}</div>
                       </div>
                     </div>
                   </div>
                 `).join('')}
               </div>
             </div>
           </div>`
        : ''}

      <!-- 3-Column Mission Grid -->
      <div class="dashboard-grid">
        <!-- 1. Pipeline Snapshot -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">
              <span>PIPELINE SNAPSHOT</span>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="var(--text-subtle)" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
            </h3>
            <span style="font-size: 11px; color: var(--text-muted); font-weight: 600;">Current snapshot</span>
          </div>
          <div class="card-body">
            <div class="pipeline-snapshot-grid">
              ${data.pipeline_snapshot.map(item => `
                <div class="pipeline-pill-card" onclick="window.location.hash='${item.stage_key === 'total_leads' ? '#relationships' : `#relationships?stage=${item.stage_key}`}'">
                  <div class="pipeline-pill-label" title="${item.stage_label}">${item.stage_label}</div>
                  <div class="pipeline-pill-count">${item.count}</div>
                </div>
              `).join('')}
            </div>
            <div style="margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--border-light);">
              <a href="#relationships" style="font-size: 12px; font-weight: 700; display: flex; align-items: center; gap: 4px;">
                <span>View Full Pipeline</span>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>
              </a>
            </div>
          </div>
        </div>

        <!-- 2. Business Goals -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">
              <span>BUSINESS GOALS</span>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="var(--text-subtle)" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
            </h3>
            <span style="font-size: 11px; color: var(--text-muted); font-weight: 600;">Workspace goals</span>
          </div>
          <div class="card-body">
            <div class="goals-list">
              ${goals.length === 0
                ? `<p style="color: var(--text-muted); font-size: 12px; line-height: 1.5;">No goals are configured for this workspace.${AppState.can('goals.manage') ? ' Add targets in Settings.' : ''}</p>`
                : goals.map((goal) => MissionControlPage.renderGoalRow(goal)).join('')}
            </div>

            <div style="margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--border-light);">
              <a href="#reports" style="font-size: 12px; font-weight: 700; display: flex; align-items: center; gap: 4px;">
                <span>View Goals & Analytics</span>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>
              </a>
            </div>
          </div>
        </div>

        <!-- 3. Action Items -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">
              <span>ACTION ITEMS</span>
            </h3>
            ${AppState.canCreateCrm ? '<button class="btn btn-sm btn-ghost" onclick="MissionControlPage.openNewTaskModal()">+ Add</button>' : ''}
          </div>
          <div class="card-body">
            <div class="action-items-list">
              ${data.action_items.map(item => {
                const baseRoute = String(item.target_route || '#mission-control').startsWith('#') ? item.target_route : '#mission-control';
                const target = `${baseRoute}${item.filter_param ? `?${item.filter_param}` : ''}`;
                return `
                <div class="action-item-row" onclick="window.location.hash='${escapeHtml(target)}'">
                  <div class="action-item-left">
                    <span class="action-item-icon">
                      ${item.item_type.includes('follow') ? '⏰' : item.item_type.includes('repl') ? '💬' : item.item_type.includes('conn') ? '👥' : item.item_type.includes('meet') ? '📅' : '📄'}
                    </span>
                    <span class="action-item-title">${escapeHtml(item.title)}</span>
                  </div>
                  <span class="action-item-count-badge ${item.priority === 'Urgent' ? 'urgent' : ''}">${item.count}</span>
                </div>
              `;
              }).join('')}
            </div>

            <div style="margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--border-light);">
              <a href="javascript:void(0)" onclick="MissionControlPage.viewAllTasksModal()" style="font-size: 12px; font-weight: 700; display: flex; align-items: center; gap: 4px;">
                <span>View All Tasks</span>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>
              </a>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  static renderGoalRow(goal) {
    const currencyUnits = ['USD', 'GBP', 'EUR', 'CAD', 'AUD', 'AED', 'INR', 'JPY', 'NZD', 'SGD'];
    const isCurrency = currencyUnits.includes(goal.unit);
    const isPercent = goal.unit === 'percent';
    const actual = goal.actual_available ? goal.actual_value : null;
    const pctRaw = goal.progress_percentage;
    const pct = pctRaw === null || pctRaw === undefined ? 0 : Number(pctRaw);
    const barPct = Math.max(0, Math.min(100, pct));
    const complete = Boolean(goal.is_complete);
    const currentText = actual === null
      ? 'No data'
      : isCurrency
        ? formatDealValue(actual, goal.unit)
        : `${actual}${isPercent ? '%' : ''}`;
    const targetText = goal.target_value === null || goal.target_value === undefined
      ? 'No target'
      : isCurrency
        ? formatDealValue(goal.target_value, goal.unit)
        : `${goal.target_value}${isPercent ? '%' : ''}`;
    const icon = String(goal.goal_key || '').includes('revenue')
      ? '<line x1="12" y1="1" x2="12" y2="23"></line><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"></path>'
      : String(goal.goal_key || '').includes('reply')
        ? '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path>'
        : '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon>';
    const periodTag = goal.calculation_period
      ? `${goal.calculation_period.start_date} to ${goal.calculation_period.end_date}`
      : (goal.period || 'Period not recorded');
    const sourceLabel = goal.actual_source || 'Calculation source not recorded';
    const statusLabel = goal.status === 'completed' ? 'Complete' : goal.status === 'archived' ? 'Archived' : 'Active';
    const ownerLabel = goal.owner_name ? ` · ${goal.owner_name}` : ' · Workspace goal';

    return `
      <div class="goal-item-row" title="${escapeHtml(goal.actual_note || sourceLabel)}">
        <div class="goal-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">${icon}</svg></div>
        <div class="goal-info">
          <div class="goal-top-line">
            <span>${escapeHtml(goal.title)} <span class="goal-val-tag">${escapeHtml(periodTag)}</span></span>
            <span style="font-weight: 800;">${escapeHtml(currentText)} / ${escapeHtml(targetText)}
              <span style="color: ${complete ? '#10B981' : 'var(--primary)'}; margin-left: 4px;">${pct.toFixed(0)}%</span>
            </span>
          </div>
          <div class="progress-bar-container">
            <div class="progress-bar-fill ${complete ? 'progress-bar-success' : ''}" style="width: ${barPct}%;"></div>
          </div>
          <div style="font-size: 9px; color: var(--text-subtle); margin-top: 3px;">
            ${escapeHtml(statusLabel)}${escapeHtml(ownerLabel)} · ${escapeHtml(sourceLabel)}
          </div>
        </div>
        <div class="goal-check-circle ${complete ? 'completed' : ''}">${complete ? '✓' : ''}</div>
      </div>
    `;
  }

  static async viewAllTasksModal() {
    if (!AppState.canWriteCrm && !AppState.can('crm.read')) return;
    try {
      const taskResult = await ApiService.getTasks({ page: 1, page_size: 100 });
      const tasks = ApiService.items(taskResult);
      ModalManager.open({
        title: 'All Active Tasks & Action Items',
        contentHtml: `
          <div style="display: flex; flex-direction: column; gap: 10px; max-height: 400px; overflow-y: auto;">
            ${tasks.length === 0 ? '<p style="font-size: 12px; color: var(--text-muted); padding: 12px; text-align: center;">No tasks recorded in this workspace.</p>' : tasks.map(t => `
              <div class="action-item-row" style="background: #FFFFFF; border: 1px solid var(--border-color);">
                <div>
                  <div style="font-weight: 700; font-size: 13px;">${escapeHtml(t.title)}</div>
                  <div style="font-size: 11px; color: var(--text-muted);">${escapeHtml(t.description || 'No notes')} • ${t.due_date ? `Due: ${escapeHtml(formatDate(t.due_date))}` : 'No due date'}</div>
                </div>
                <div style="display: flex; align-items: center; gap: 8px;">
                  <span class="badge ${t.priority === 'Urgent' ? 'badge-high-priority' : 'badge-medium-priority'}">${escapeHtml(t.priority || 'No priority')}</span>
                  ${t.status === 'Completed'
                    ? '<span class="badge badge-active">Completed</span>'
                    : AppState.canWriteCrm
                      ? `<button class="btn btn-sm btn-secondary" type="button" onclick="MissionControlPage.completeTask(${t.id}, this, ${Number(t.version || 1)})">Done</button>`
                      : '<span class="team-muted-action">Read-only</span>'}
                </div>
              </div>
            `).join('')}
          </div>
        `
      });
    } catch (e) {
      Toast.show(e.message, 'error');
    }
  }

  static async completeTask(taskId, button, version = null) {
    if (button) {
      button.disabled = true;
      button.textContent = 'Saving...';
    }
    try {
      await ApiService.updateTask(taskId, {
        status: 'Completed',
        ...(version !== null ? { expected_version: version } : {}),
      });
      Toast.show('Task marked completed.', 'success');
      ModalManager.close();
      MissionControlPage.render(App.workspaceContainer());
    } catch (error) {
      if (!showVersionConflict(error, () => MissionControlPage.render(App.workspaceContainer()))) {
        Toast.show(error.message || 'Unable to update the task.', 'error');
      }
      if (button) {
        button.disabled = false;
        button.textContent = 'Done';
      }
    }
  }

  static openNewTaskModal() {
    ModalManager.open({
      title: 'Create New Task / Action Item',
      contentHtml: `
        <form id="new-task-form" onsubmit="event.preventDefault(); MissionControlPage.handleSaveTask();">
          <div class="form-group">
            <label class="form-label">Task Title</label>
            <input type="text" id="task-title" class="form-input" placeholder="e.g. Follow up on the latest account proposal" required />
          </div>
          <div class="form-group">
            <label class="form-label">Priority</label>
            <select id="task-priority" class="form-select">
              <option value="High">High</option>
              <option value="Urgent">Urgent</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">Notes</label>
            <textarea id="task-desc" class="form-textarea" rows="3" placeholder="Additional details..."></textarea>
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Save Task</button>
          </div>
        </form>
      `
    });
  }

  static async handleSaveTask() {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot create tasks in this workspace.', 'error');
      return;
    }
    const title = document.getElementById('task-title').value;
    const priority = document.getElementById('task-priority').value;
    const description = document.getElementById('task-desc').value;

    try {
      await ApiService.createTask({
        title,
        priority,
        description,
        status: 'Pending',
      });
      ModalManager.close();
      Toast.show('Task created successfully!', 'success');
      MissionControlPage.render(App.workspaceContainer());
    } catch (err) {
      Toast.show(err.message, 'error');
    }
  }
}

window.MissionControlPage = MissionControlPage;
