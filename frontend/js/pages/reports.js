// Page 5: Reports & Performance
class ReportsPage {
  static currentPeriod = 'This Month';
  static customStart = '';
  static customEnd = '';
  static lastData = null;

  static currencyUnits = ['USD', 'GBP', 'EUR', 'CAD', 'AUD', 'AED', 'INR', 'JPY', 'NZD', 'SGD'];

  static goalMetrics = [
    ['new_leads', 'New leads', 'count'],
    ['qualified_leads', 'Qualified leads', 'count'],
    ['contacted_leads', 'Contacted leads', 'count'],
    ['outreach_activities', 'Outreach activities', 'count'],
    ['replies', 'Replies', 'count'],
    ['intro_meetings', 'Intro meetings', 'count'],
    ['proposals', 'Proposals sent', 'count'],
    ['test_projects', 'Pilot/test projects', 'count'],
    ['won_opportunities', 'Won opportunities', 'count'],
    ['lost_opportunities', 'Lost opportunities', 'count'],
    ['new_clients', 'New clients', 'count'],
    ['follow_up_completed', 'Follow-ups completed', 'count'],
    ['reply_rate', 'Reply rate', 'percent'],
    ['follow_up_completion_rate', 'Follow-up completion rate', 'percent'],
    ['lead_to_qualified', 'Lead to qualified', 'percent'],
    ['qualified_to_meeting', 'Qualified to meeting', 'percent'],
    ['meeting_to_proposal', 'Meeting to proposal', 'percent'],
    ['proposal_to_won', 'Proposal to won', 'percent'],
    ['won_value', 'Won value', 'currency'],
    ['pipeline_value', 'Active pipeline value', 'currency'],
    ['weighted_pipeline', 'Weighted pipeline', 'currency'],
  ];

  static async render(container, params = {}) {
    NovaCopilotComponent.setContext('reports');
    if (params.period) this.currentPeriod = params.period;

    if (this.currentPeriod === 'Custom' && (!this.customStart || !this.customEnd)) {
      this.renderCustomPrompt(container);
      return;
    }

    container.innerHTML = `
      <div style="padding: 40px; text-align: center; color: var(--text-muted);">
        <svg style="animation: spin 1s linear infinite;" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        <p style="margin-top: 10px; font-size: 13px;">Compiling BD Performance Reports...</p>
      </div>
    `;

    try {
      const data = await ApiService.getReports(
        this.currentPeriod,
        this.currentPeriod === 'Custom' ? this.customStart : null,
        this.currentPeriod === 'Custom' ? this.customEnd : null
      );
      this.renderContent(container, data);
    } catch (err) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load Reports</h3>
          <p style="font-size: 12px; margin-top: 6px;">${escapeHtml(err.message)}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="ReportsPage.render(App.workspaceContainer())">Retry</button>
        </div>
      `;
    }
  }

  static renderCustomPrompt(container) {
    container.innerHTML = `
      <div class="page-header-block" style="display: flex; justify-content: space-between; align-items: flex-start; gap: 16px;">
        <div>
          <h1 class="page-main-title">Reports & Performance</h1>
          <p class="page-subtitle">Choose an inclusive custom date range. Dates use your profile timezone.</p>
        </div>
        <div style="display: flex; align-items: flex-end; gap: 8px; flex-wrap: wrap;">
          ${this.periodSelector()}
          <div>
            <label class="form-label" for="report-custom-start">Start</label>
            <input id="report-custom-start" class="form-input" type="date" value="${escapeHtml(this.customStart)}" />
          </div>
          <div>
            <label class="form-label" for="report-custom-end">End</label>
            <input id="report-custom-end" class="form-input" type="date" value="${escapeHtml(this.customEnd)}" />
          </div>
          <button class="btn btn-primary" type="button" onclick="ReportsPage.applyCustomRange()">Apply range</button>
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
    this.render(App.workspaceContainer());
  }

  static applyCustomRange() {
    const start = document.getElementById('report-custom-start');
    const end = document.getElementById('report-custom-end');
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
    this.render(App.workspaceContainer());
  }

  static periodSelector() {
    return `
      <select id="report-period-select" class="form-select" style="width: 150px; font-size: 12px;" onchange="ReportsPage.changePeriod(this.value)">
        ${['Today', 'This Week', 'This Month', 'Last Month', 'This Quarter', 'This Year', 'Custom'].map((period) => `
          <option value="${period}" ${this.currentPeriod === period ? 'selected' : ''}>${period}</option>
        `).join('')}
      </select>
    `;
  }

  static customRangeInputs() {
    if (this.currentPeriod !== 'Custom') return '';
    return `
      <input id="report-custom-start" class="form-input" type="date" style="width: 135px;" value="${escapeHtml(this.customStart)}" />
      <input id="report-custom-end" class="form-input" type="date" style="width: 135px;" value="${escapeHtml(this.customEnd)}" />
      <button class="btn btn-sm btn-secondary" type="button" onclick="ReportsPage.applyCustomRange()">Apply</button>
    `;
  }

  static formatGoalValue(goal, value) {
    if (value === null || value === undefined) return 'No data';
    if (this.currencyUnits.includes(goal.unit)) return formatDealValue(value, goal.unit);
    if (goal.unit === 'percent') return `${value}%`;
    return String(value);
  }

  static currencyList(entries) {
    const items = Object.entries(entries || {}).filter(([, value]) => value !== null && value !== undefined);
    if (!items.length) {
      return '<span style="font-size: 11px; color: var(--text-muted);">No recorded value</span>';
    }
    return items
      .map(([code, value]) => `<span class="badge badge-active" style="margin: 0 6px 6px 0;">${escapeHtml(code)} ${escapeHtml(formatDealValue(value, code))}</span>`)
      .join('');
  }

  static renderContent(container, data) {
    this.lastData = data;
    const ov = data.month_overview;
    const eng = data.engagement;
    const outreach = data.outreach_summary || {};
    const goals = data.goals || [];
    const analytics = data.opportunity_analytics || {};
    const trendChart = this.renderTrendChart(data.monthly_trend || []);
    const revenueCurrent = ov.revenue_current === null || ov.revenue_current === undefined
      ? 'No data'
      : ov.revenue_currency
        ? formatDealValue(ov.revenue_current, ov.revenue_currency)
        : Number(ov.revenue_current).toLocaleString();
    const revenueTarget = ov.revenue_target === null || ov.revenue_target === undefined
      ? 'No matching goal'
      : formatDealValue(ov.revenue_target, ov.revenue_currency || 'USD');
    const revenuePercentage = ov.revenue_percentage === null || ov.revenue_percentage === undefined
      ? 'No target'
      : `${Number(ov.revenue_percentage).toFixed(1)}%`;

    container.innerHTML = `
      ${AppState.currentWorkspace && AppState.currentWorkspace.is_demo
        ? `<div class="card" style="padding: 10px 14px; margin-bottom: 14px; border-left: 4px solid #F59E0B; font-size: 11px; color: var(--text-muted);">
             <strong>Sample data workspace.</strong> ${escapeHtml((data.data_notes && data.data_notes.demo_data) || 'Values are calculated from demonstration records.')}
           </div>`
        : ''}
      <!-- Header Row -->
      <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 20px; gap: 16px; flex-wrap: wrap;">
        <div class="page-header-block" style="margin: 0;">
          <h1 class="page-main-title">Reports & Performance</h1>
          <p class="page-subtitle">Track, measure and improve business development performance from stored CRM records.</p>
          <p style="font-size: 11px; color: var(--text-muted); margin-top: 4px;">${escapeHtml(data.period)}</p>
        </div>

        <div style="display: flex; gap: 8px; align-items: center; flex-wrap: wrap;">
          ${this.periodSelector()}
          ${this.customRangeInputs()}
          ${AppState.can('crm.export')
            ? `<a href="/api/import-export/export/reports?period=${encodeURIComponent(this.currentPeriod)}${this.currentPeriod === 'Custom' ? `&start_date=${encodeURIComponent(this.customStart)}&end_date=${encodeURIComponent(this.customEnd)}` : ''}" class="btn btn-secondary" style="font-size: 12px;" download>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
                <span>Export CSV</span>
              </a>`
            : ''}
        </div>
      </div>

      <!-- Top Scannable KPI Row (6 Cards) -->
      <div class="reports-kpi-grid">
        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon green">$</div>
            <span>Revenue (won value)</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">${escapeHtml(revenueCurrent)}</div>
            <div class="report-kpi-target">/ ${escapeHtml(revenueTarget)}</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: var(--text-muted); font-size: 10px;">${escapeHtml(ov.revenue_source || 'No source recorded')}</span>
            <span style="color: var(--text-subtle); font-size: 9px; display: block; margin-top: 2px;">${escapeHtml(revenuePercentage)}</span>
          </div>
        </div>

        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon blue">📞</div>
            <span>Intro Calls</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">${Number(ov.intro_calls_current || 0)}</div>
            <div class="report-kpi-target">/ ${ov.intro_calls_target === null || ov.intro_calls_target === undefined ? 'No matching goal' : Number(ov.intro_calls_target)}</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: var(--text-muted); font-size: 10px;">${escapeHtml(ov.intro_calls_source || 'No source recorded')}</span>
          </div>
        </div>

        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon amber">🎬</div>
            <span>Pilot Projects</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">${Number(ov.pilot_projects_current || 0)}</div>
            <div class="report-kpi-target">/ ${ov.pilot_projects_target === null || ov.pilot_projects_target === undefined ? 'No matching goal' : Number(ov.pilot_projects_target)}</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: var(--text-muted); font-size: 10px;">${escapeHtml(ov.pilot_projects_source || 'No source recorded')}</span>
          </div>
        </div>

        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon green">🤝</div>
            <span>New Clients</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">${Number(ov.new_clients_current || 0)}</div>
            <div class="report-kpi-target">/ ${ov.new_clients_target === null || ov.new_clients_target === undefined ? 'No matching goal' : Number(ov.new_clients_target)}</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: var(--text-muted); font-size: 10px;">${escapeHtml(ov.new_clients_source || 'No source recorded')}</span>
          </div>
        </div>

        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon purple">💬</div>
            <span>Reply Rate</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">${ov.reply_rate_current === null || ov.reply_rate_current === undefined ? 'No data' : `${Number(ov.reply_rate_current).toFixed(1)}%`}</div>
            <div class="report-kpi-target">${ov.reply_rate_target === null || ov.reply_rate_target === undefined ? 'No matching goal' : `/ ${Number(ov.reply_rate_target)}%`}</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: var(--text-muted); font-weight: 600; font-size: 10px;">${escapeHtml(ov.reply_rate_source || 'No source recorded')}</span>
          </div>
        </div>

        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon purple">📊</div>
            <span>BD Health Score</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">${ov.bd_health_score === null || ov.bd_health_score === undefined ? 'Not calculated' : `${ov.bd_health_score} / 100`}</div>
            <div style="color: var(--text-muted); font-size: 11px; margin-top: 2px;">${escapeHtml(ov.bd_health_label || 'No data')}</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: var(--text-muted); font-size: 9px; display: block;">${escapeHtml(ov.health_source || '')}</span>
          </div>
        </div>
      </div>

      <!-- Currency-separated values -->
      <div class="card" style="margin-bottom: 20px;">
        <div class="card-header">
          <h3 class="card-title">Value by currency</h3>
          <span style="font-size: 11px; color: var(--text-muted);">Never summed across currencies; won value is not recognized revenue</span>
        </div>
        <div class="card-body" style="display: grid; grid-template-columns: 1fr 1fr; gap: 18px;">
          <div>
            <div style="font-size: 11px; font-weight: 700; color: var(--text-muted); margin-bottom: 6px;">WON VALUE IN PERIOD</div>
            ${this.currencyList(data.currency_values && data.currency_values.won_value)}
          </div>
          <div>
            <div style="font-size: 11px; font-weight: 700; color: var(--text-muted); margin-bottom: 6px;">ACTIVE PIPELINE (CURRENT SNAPSHOT)</div>
            ${this.currencyList(data.currency_values && data.currency_values.pipeline_value)}
          </div>
        </div>
        <div style="padding: 0 18px 14px; font-size: 10px; color: var(--text-subtle);">
          ${escapeHtml((data.data_notes && data.data_notes.currency) || '')}
        </div>
      </div>

      <!-- Section Row 1: Funnel, Engagement, Top Regions -->
      <div class="reports-section-grid">
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Pipeline Funnel</h3>
            <span style="font-size: 11px; color: var(--text-muted);">Current opportunity snapshot</span>
          </div>
          <div class="card-body">
            <div class="funnel-container">
              ${data.pipeline_funnel.map(f => `
                <div class="funnel-stage-row">
                  <span class="funnel-stage-name">${escapeHtml(f.stage_name)}</span>
                  <span class="funnel-stage-count">${f.count}</span>
                </div>
              `).join('')}
            </div>
            <div style="margin-top: 14px; text-align: left;">
              <a href="#opportunities" style="font-size: 11px; font-weight: 700;">View Opportunities →</a>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Engagement Overview</h3>
            <span style="font-size: 11px; color: var(--text-muted);">${escapeHtml(this.currentPeriod)}</span>
          </div>
          <div class="card-body">
            <div class="engagement-compare-grid">
              <div class="engagement-box">
                <div class="engagement-box-title" style="color: #0077B5;">
                  <span>💼 LinkedIn</span>
                </div>
                <div class="engagement-stat-row">
                  <span>Requests Sent</span>
                  <span class="engagement-stat-val">${eng.linkedin.requests_sent}</span>
                </div>
                <div class="engagement-stat-row">
                  <span>Accepted</span>
                  <span class="engagement-stat-val">${eng.linkedin.accepted} (${eng.linkedin.accepted_pct})</span>
                </div>
                <div class="engagement-stat-row">
                  <span>Replies</span>
                  <span class="engagement-stat-val">${eng.linkedin.replies} (${eng.linkedin.replies_pct})</span>
                </div>
                <div class="engagement-stat-row">
                  <span>Meetings</span>
                  <span class="engagement-stat-val">${eng.linkedin.meetings_booked}</span>
                </div>
              </div>

              <div class="engagement-box">
                <div class="engagement-box-title" style="color: #6366F1;">
                  <span>✉️ Email</span>
                </div>
                <div class="engagement-stat-row">
                  <span>Emails Sent</span>
                  <span class="engagement-stat-val">${eng.email.emails_sent}</span>
                </div>
                <div class="engagement-stat-row">
                  <span>Open Rate</span>
                  <span class="engagement-stat-val">${eng.email.open_rate}</span>
                </div>
                <div class="engagement-stat-row">
                  <span>Reply Rate</span>
                  <span class="engagement-stat-val">${eng.email.reply_rate}</span>
                </div>
                <div class="engagement-stat-row">
                  <span>Meetings</span>
                  <span class="engagement-stat-val">${eng.email.meetings_generated}</span>
                </div>
              </div>
            </div>
            <div style="margin-top: 14px;">
              <span style="font-size: 11px; color: var(--text-subtle);">Counts come from stored activity records. Email opens are not tracked, so the open rate is shown as N/A.</span>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Top Performing Regions</h3>
            <span style="font-size: 11px; color: var(--text-muted);">${escapeHtml(this.currentPeriod)}</span>
          </div>
          <div class="card-body" style="padding: 0;">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Region</th>
                  <th>Meetings</th>
                  <th>Clients</th>
                  <th>Won value</th>
                </tr>
              </thead>
              <tbody>
                ${(data.top_regions || []).length === 0
                  ? '<tr><td colspan="4" style="text-align: center; color: var(--text-muted); font-size: 12px; padding: 20px;">No meetings or won outcomes recorded in this period.</td></tr>'
                  : data.top_regions.map(r => `
                    <tr>
                      <td><strong>${escapeHtml(r.region)}</strong></td>
                      <td>${r.meetings}</td>
                      <td>${r.clients}</td>
                      <td style="font-weight: 700; color: #10B981;">${r.mixed_currency ? 'Mixed currencies' : escapeHtml(formatDealValue(r.revenue, r.currency))}</td>
                    </tr>
                  `).join('')}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <!-- Goals -->
      <div class="card" style="margin-bottom: 20px;">
        <div class="card-header">
          <h3 class="card-title">Measurable goals</h3>
          <div style="display: flex; align-items: center; gap: 12px;">
            <label style="font-size: 11px; color: var(--text-muted); display: flex; align-items: center; gap: 4px;">
              <input id="report-show-archived" type="checkbox" onchange="ReportsPage.toggleArchivedGoals(this.checked)" /> Show archived
            </label>
            ${AppState.can('goals.manage')
              ? '<button class="btn btn-sm btn-primary" type="button" onclick="ReportsPage.openGoalModal()">+ New goal</button>'
              : ''}
          </div>
        </div>
        <div class="card-body" style="padding: 0; overflow-x: auto;">
          ${goals.length === 0
            ? `<div style="padding: 24px; text-align: center; color: var(--text-muted); font-size: 12px;">
                 No goals are configured. ${AppState.can('goals.manage') ? 'Create a goal from a documented CRM metric.' : 'A manager can create workspace goals.'}
               </div>`
            : `<table class="data-table">
                <thead>
                  <tr>
                    <th>Goal</th>
                    <th>Owner</th>
                    <th>Period</th>
                    <th>Actual / Target</th>
                    <th>Progress</th>
                    <th>Status</th>
                    <th>Source</th>
                    ${AppState.can('goals.manage') ? '<th>Actions</th>' : ''}
                  </tr>
                </thead>
                <tbody>
                  ${goals.map((goal) => `
                    <tr data-goal-row="${goal.id}">
                      <td>
                        <strong>${escapeHtml(goal.title)}</strong>
                        <div style="font-size: 10px; color: var(--text-muted);">${escapeHtml(goal.metric_key || goal.goal_key)}</div>
                      </td>
                      <td>${goal.owner_name ? escapeHtml(goal.owner_name) : '<span style="color: var(--text-muted);">Workspace</span>'}</td>
                      <td>
                        <div>${escapeHtml(goal.period || 'Not recorded')}</div>
                        <div style="font-size: 10px; color: var(--text-muted);">${escapeHtml(goal.calculation_period ? `${goal.calculation_period.start_date} to ${goal.calculation_period.end_date}` : 'No calculation range')}</div>
                      </td>
                      <td>
                        <strong>${escapeHtml(this.formatGoalValue(goal, goal.actual_value))}</strong>
                        <span style="color: var(--text-muted);"> / ${escapeHtml(this.formatGoalValue(goal, goal.target_value))}</span>
                      </td>
                      <td>
                        <span class="badge ${goal.is_complete ? 'badge-active' : 'badge-in-conversation'}">${goal.progress_percentage === null || goal.progress_percentage === undefined ? 'No data' : `${Number(goal.progress_percentage).toFixed(1)}%`}</span>
                      </td>
                      <td><span class="badge ${goal.status === 'archived' ? 'badge-no_benefit' : goal.status === 'completed' ? 'badge-active' : 'badge-medium-priority'}">${escapeHtml(goal.status || 'active')}</span></td>
                      <td>
                        <div style="font-size: 10px; color: var(--text-muted); max-width: 220px;">${escapeHtml(goal.actual_source || 'Source not recorded')}</div>
                        ${goal.current_value ? `<div style="font-size: 9px; color: var(--text-subtle);">Legacy manual value retained: ${escapeHtml(this.formatGoalValue(goal, goal.current_value))} (not calculated progress)</div>` : ''}
                      </td>
                      ${AppState.can('goals.manage')
                        ? `<td style="white-space: nowrap;">
                             <button class="btn btn-sm btn-secondary" type="button" onclick="ReportsPage.openGoalModal(${goal.id})">Edit</button>
                             ${goal.is_active ? `<button class="btn btn-sm btn-ghost" type="button" onclick="ReportsPage.confirmArchiveGoal(${goal.id})">Archive</button>` : ''}
                           </td>`
                        : ''}
                    </tr>
                  `).join('')}
                </tbody>
              </table>`}
        </div>
      </div>

      <!-- Section Row 2: Top Services, Monthly Trend, Outreach Summary -->
      <div class="reports-section-grid">
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Top Performing Services</h3>
            <span style="font-size: 11px; color: var(--text-muted);">${escapeHtml(this.currentPeriod)}</span>
          </div>
          <div class="card-body" style="padding: 0;">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Service</th>
                  <th>Opps</th>
                  <th>Won</th>
                  <th>Win Rate</th>
                </tr>
              </thead>
              <tbody>
                ${(data.top_services || []).length === 0
                  ? '<tr><td colspan="4" style="text-align: center; color: var(--text-muted); font-size: 12px; padding: 20px;">No service-tagged opportunities recorded in this period.</td></tr>'
                  : data.top_services.map(s => `
                    <tr>
                      <td><strong>${escapeHtml(s.service)}</strong></td>
                      <td>${s.opportunities}</td>
                      <td>${s.won}</td>
                      <td><span class="badge ${s.win_rate > 0 ? 'badge-active' : 'badge-no_benefit'}">${s.win_rate}%</span></td>
                    </tr>
                  `).join('')}
              </tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Monthly Trend (Last 6 Months)</h3>
          </div>
          <div class="card-body">
            <div style="display: flex; gap: 12px; font-size: 11px; margin-bottom: 6px;">
              <span style="color: var(--primary); font-weight: 700;">Won opportunity value (single known currency)</span>
            </div>
            ${trendChart}
            ${(data.monthly_trend || []).some((point) => point.mixed_currency)
              ? '<p style="font-size: 10px; color: var(--text-subtle); margin-top: 6px;">Revenue is not summed for months containing mixed or unrecorded currencies.</p>'
              : ''}
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Outreach Summary</h3>
            <span style="font-size: 11px; color: var(--text-muted);">${escapeHtml(this.currentPeriod)}</span>
          </div>
          <div class="card-body">
            <div style="display: flex; flex-direction: column; gap: 8px; font-size: 12px;">
              <div style="display: flex; justify-content: space-between;">
                <span>Outreach Target</span>
                <span style="font-weight: 700;">${outreach.outreach_target_configured ? Number(outreach.outreach_target || 0) : 'No matching goal'}</span>
              </div>
              <div style="display: flex; justify-content: space-between;">
                <span>Completed</span>
                <span style="font-weight: 700; color: var(--primary);">${Number(outreach.completed || 0)} (${outreach.completed_percentage === null || outreach.completed_percentage === undefined ? 'No target' : `${Number(outreach.completed_percentage).toFixed(1)}%`})</span>
              </div>
              <div class="progress-bar-container">
                <div class="progress-bar-fill" style="width: ${Math.min(100, Number(outreach.completed_percentage || 0))}%;"></div>
              </div>
              <div style="display: flex; justify-content: space-between; margin-top: 4px;">
                <span>Follow-ups Pending</span>
                <span style="font-weight: 700;">${Number(outreach.follow_ups_pending || 0)}</span>
              </div>
              <div style="display: flex; justify-content: space-between;">
                <span>Overdue Follow-ups</span>
                <span style="font-weight: 700; color: #DC2626;">${Number(outreach.overdue_follow_ups || 0)}</span>
              </div>
              <div style="display: flex; justify-content: space-between;">
                <span>New Connections</span>
                <span style="font-weight: 700; color: #10B981;">${Number(outreach.new_connections || 0)}</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Bottom Analysis & Strategic Recommendations -->
      <div class="nova-reports-analysis-card">
        <div>
          <div style="display: flex; align-items: center; gap: 8px;">
            <div class="nova-robot-icon" style="width: 26px; height: 26px;">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"></path></svg>
            </div>
            <strong style="font-size: 14px; color: var(--text-main);">Period Analysis</strong>
            <span style="font-size: 10px; color: var(--text-muted);">Rule-based from recorded records</span>
          </div>
          <div class="analysis-points-list">
            ${data.nova_analysis.map(a => `
              <div class="analysis-point-item">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="20 6 9 17 4 12"></polyline></svg>
                <span>${escapeHtml(a)}</span>
              </div>
            `).join('')}
          </div>
        </div>

        <div>
          <strong style="font-size: 14px; color: var(--text-main);">Recommendations</strong>
          <div class="recs-points-list">
            ${data.recommendations.map(r => `
              <div class="rec-point-item">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 14 14"></polyline></svg>
                <span>${escapeHtml(r)}</span>
              </div>
            `).join('')}
          </div>
          <div style="margin-top: 14px; text-align: right;">
            <button class="btn btn-secondary" onclick="ReportsPage.openDetailedDrilldownDrawer()">View Detailed Analysis →</button>
          </div>
        </div>
      </div>
    `;
  }

  static renderTrendChart(points) {
    if (!points.length) {
      return '<p style="font-size: 12px; color: var(--text-muted); padding: 20px 0; text-align: center;">No monthly trend data recorded.</p>';
    }
    if (points.every((point) => point.mixed_currency)) {
      return '<p style="font-size: 12px; color: var(--text-muted); padding: 20px 0; text-align: center;">Monthly revenue is unavailable because the recorded opportunities use mixed or unrecorded currencies.</p>';
    }
    const maxRevenue = Math.max(...points.map((point) => Number(point.revenue || 0)), 1);
    const step = points.length > 1 ? 290 / (points.length - 1) : 0;
    const coords = points.map((point, index) => {
      const x = 10 + index * step;
      const y = 80 - (Number(point.revenue || 0) / maxRevenue) * 55;
      return { x, y, label: String(point.month || ''), mixed: point.mixed_currency };
    });
    const polyline = coords.map((point) => `${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(' ');
    return `
      <svg class="trend-chart-container" viewBox="0 0 320 100">
        <polyline fill="none" stroke="#6366F1" stroke-width="2.5" points="${polyline}" />
        ${coords.map((point) => `<circle cx="${point.x.toFixed(1)}" cy="${point.y.toFixed(1)}" r="3" fill="${point.mixed ? '#F59E0B' : '#6366F1'}" />`).join('')}
        ${coords.map((point) => `<text x="${point.x.toFixed(1)}" y="95" font-size="8" text-anchor="middle" fill="#94A3B8">${escapeHtml(point.label.slice(0, 3))}</text>`).join('')}
      </svg>
    `;
  }

  static async toggleArchivedGoals(checked) {
    try {
      const goals = await ApiService.getGoals({
        include_archived: checked ? 'true' : 'false',
        workspace_only: 'true',
      });
      if (this.lastData) {
        this.lastData.goals = goals;
        this.renderContent(App.workspaceContainer(), this.lastData);
      }
    } catch (error) {
      Toast.show(error.message || 'Unable to load goals.', 'error');
    }
  }

  static metricOptions(selectedKey) {
    return this.goalMetrics.map(([key, label]) => `
      <option value="${key}" ${selectedKey === key ? 'selected' : ''}>${escapeHtml(label)}</option>
    `).join('');
  }

  static unitOptions(unitType, selectedUnit) {
    let options = '';
    if (unitType === 'percent') {
      options = `<option value="percent" ${selectedUnit === 'percent' ? 'selected' : ''}>Percent</option>`;
    } else if (unitType === 'currency') {
      options = this.currencyUnits.map((code) => `
        <option value="${code}" ${selectedUnit === code ? 'selected' : ''}>${code}</option>
      `).join('');
    } else {
      options = `<option value="count" ${selectedUnit === 'count' ? 'selected' : ''}>Count</option>`;
    }
    const allowed = unitType === 'percent'
      ? ['percent']
      : unitType === 'currency'
        ? this.currencyUnits
        : ['count'];
    if (selectedUnit && !allowed.includes(selectedUnit)) {
      options = `<option value="${escapeHtml(selectedUnit)}" selected>${escapeHtml(selectedUnit)} (legacy)</option>` + options;
    }
    return options;
  }

  static ownerOptions(selectedId) {
    return [
      '<option value="">Workspace goal</option>',
      ...AppState.activeMembers.map((member) => `
        <option value="${member.user_id}" ${Number(selectedId) === member.user_id ? 'selected' : ''}>${escapeHtml(member.name)}</option>
      `),
    ].join('');
  }

  static async openGoalModal(goalId = null) {
    if (!AppState.can('goals.manage')) {
      Toast.show('Your role cannot change goals.', 'error');
      return;
    }
    let goal = null;
    if (goalId) {
      goal = (this.lastData && this.lastData.goals || []).find((item) => item.id === goalId) || null;
      if (!goal) {
        try {
          goal = await ApiService.getGoalDetail(goalId);
        } catch (error) {
          Toast.show(error.message || 'Unable to load the goal.', 'error');
          return;
        }
      }
    }
    const metricKey = goal ? (goal.metric_key || goal.goal_key) : 'intro_meetings';
    const metricType = (this.goalMetrics.find(([key]) => key === metricKey) || [null, null, 'count'])[2];
    const selectedUnit = goal ? goal.unit : (metricType === 'percent' ? 'percent' : metricType === 'currency' ? 'USD' : 'count');
    const period = goal ? goal.period : 'Monthly';
    const start = goal && goal.start_date ? String(goal.start_date).slice(0, 10) : '';
    const end = goal && goal.end_date ? String(goal.end_date).slice(0, 10) : '';

    ModalManager.open({
      title: goal ? `Edit goal: ${escapeHtml(goal.title)}` : 'Create measurable goal',
      contentHtml: `
        <form onsubmit="event.preventDefault(); ReportsPage.saveGoal(${goal ? goal.id : 'null'});">
          <div class="form-group">
            <label class="form-label" for="goal-metric">Metric with a documented CRM source</label>
            <select id="goal-metric" class="form-select" ${goal ? 'disabled' : ''} onchange="ReportsPage.onGoalMetricChange()">
              ${this.metricOptions(metricKey)}
            </select>
            <p style="font-size: 10px; color: var(--text-muted); margin-top: 4px;">The metric cannot be changed after creation because it defines how progress is calculated.</p>
          </div>
          <div class="form-group">
            <label class="form-label" for="goal-title">Title</label>
            <input id="goal-title" class="form-input" type="text" required value="${escapeHtml(goal ? goal.title : '')}" />
          </div>
          <div class="form-group">
            <label class="form-label" for="goal-description">Description</label>
            <textarea id="goal-description" class="form-textarea" rows="2">${escapeHtml(goal && goal.description ? goal.description : '')}</textarea>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label" for="goal-target">Target</label>
              <input id="goal-target" class="form-input" type="number" min="0.01" step="any" required value="${goal ? Number(goal.target_value) : ''}" />
            </div>
            <div class="form-group">
              <label class="form-label" for="goal-unit">Unit</label>
              <select id="goal-unit" class="form-select">${this.unitOptions(metricType, selectedUnit)}</select>
            </div>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label" for="goal-period">Period</label>
              <select id="goal-period" class="form-select" onchange="ReportsPage.toggleGoalCustomDates()">
                ${['Weekly', 'Monthly', 'Quarterly', 'Annual', 'Custom'].map((value) => `<option value="${value}" ${period === value ? 'selected' : ''}>${value}</option>`).join('')}
              </select>
            </div>
            <div class="form-group">
              <label class="form-label" for="goal-owner">Owner</label>
              <select id="goal-owner" class="form-select">${this.ownerOptions(goal ? goal.owner_user_id : null)}</select>
            </div>
          </div>
          <div id="goal-custom-dates" style="display: ${period === 'Custom' ? 'grid' : 'none'}; grid-template-columns: 1fr 1fr; gap: 12px;">
            <div class="form-group">
              <label class="form-label" for="goal-start">Custom start date</label>
              <input id="goal-start" class="form-input" type="date" value="${escapeHtml(start)}" />
            </div>
            <div class="form-group">
              <label class="form-label" for="goal-end">Custom end date</label>
              <input id="goal-end" class="form-input" type="date" value="${escapeHtml(end)}" />
            </div>
          </div>
          <p style="font-size: 10px; color: var(--text-muted);">Progress is calculated from CRM records. A legacy manual value is preserved but never used as progress.</p>
          <div style="text-align: right; margin-top: 14px;">
            <button type="submit" class="btn btn-primary">${goal ? 'Save goal' : 'Create goal'}</button>
          </div>
        </form>
      `,
    });
  }

  static onGoalMetricChange() {
    const metric = document.getElementById('goal-metric');
    const unit = document.getElementById('goal-unit');
    const title = document.getElementById('goal-title');
    if (!metric || !unit) return;
    const definition = this.goalMetrics.find(([key]) => key === metric.value);
    if (!definition) return;
    const [, label, type] = definition;
    unit.innerHTML = this.unitOptions(type, type === 'percent' ? 'percent' : type === 'currency' ? 'USD' : 'count');
    if (title && !title.value.trim()) title.value = label;
  }

  static toggleGoalCustomDates() {
    const period = document.getElementById('goal-period');
    const dates = document.getElementById('goal-custom-dates');
    if (period && dates) dates.style.display = period.value === 'Custom' ? 'grid' : 'none';
  }

  static async saveGoal(goalId) {
    if (!AppState.can('goals.manage')) {
      Toast.show('Your role cannot change goals.', 'error');
      return;
    }
    const title = (document.getElementById('goal-title') || {}).value || '';
    const description = (document.getElementById('goal-description') || {}).value || '';
    const target = Number((document.getElementById('goal-target') || {}).value);
    const unit = (document.getElementById('goal-unit') || {}).value || 'count';
    const period = (document.getElementById('goal-period') || {}).value || 'Monthly';
    const ownerValue = (document.getElementById('goal-owner') || {}).value || '';
    const start = (document.getElementById('goal-start') || {}).value || '';
    const end = (document.getElementById('goal-end') || {}).value || '';

    if (!title.trim()) {
      Toast.show('A goal title is required.', 'error');
      return;
    }
    if (!Number.isFinite(target) || target <= 0) {
      Toast.show('The target must be greater than zero.', 'error');
      return;
    }
    if (period === 'Custom' && (!start || !end)) {
      Toast.show('Custom goals require a start and end date.', 'error');
      return;
    }
    if (start && end && end < start) {
      Toast.show('The end date must be on or after the start date.', 'error');
      return;
    }

    const existingGoal = goalId
      ? (this.lastData && this.lastData.goals || []).find((item) => item.id === goalId)
      : null;
    const payload = {
      title: title.trim(),
      description: description.trim() || null,
      target_value: target,
      period,
      owner_user_id: ownerValue ? Number(ownerValue) : null,
    };
    if (!goalId || !existingGoal || unit !== existingGoal.unit) {
      payload.unit = unit;
    }
    if (existingGoal) {
      payload.expected_version = existingGoal.version;
    }
    if (period === 'Custom') {
      payload.start_date = `${start}T00:00:00Z`;
      payload.end_date = `${end}T00:00:00Z`;
    } else {
      payload.start_date = null;
      payload.end_date = null;
    }
    if (!goalId) {
      const metric = (document.getElementById('goal-metric') || {}).value;
      if (!metric) {
        Toast.show('Choose a metric.', 'error');
        return;
      }
      payload.goal_key = metric;
    }

    try {
      if (goalId) {
        await ApiService.updateGoal(goalId, payload);
        Toast.show('Goal updated.', 'success');
      } else {
        await ApiService.createGoal(payload);
        Toast.show('Goal created.', 'success');
      }
      ModalManager.close();
      await this.render(App.workspaceContainer());
    } catch (error) {
      if (!showVersionConflict(error, () => this.render(App.workspaceContainer()))) {
        Toast.show(error.message || 'Unable to save the goal.', 'error');
      }
    }
  }

  static confirmArchiveGoal(goalId) {
    if (!AppState.can('goals.manage')) return;
    const goal = (this.lastData && this.lastData.goals || []).find((item) => item.id === goalId);
    ModalManager.open({
      title: 'Archive goal',
      contentHtml: `
        <p style="font-size: 12px; color: var(--text-muted); line-height: 1.5;">
          Archive <strong>${escapeHtml(goal ? goal.title : `goal ${goalId}`)}</strong>? The target and legacy values are preserved, and the goal is removed from active reporting.
        </p>
        <div style="text-align: right; margin-top: 16px; display: flex; gap: 8px; justify-content: flex-end;">
          <button class="btn btn-secondary" type="button" onclick="ModalManager.close()">Cancel</button>
          <button class="btn btn-primary" type="button" onclick="ReportsPage.archiveGoal(${goalId})">Archive goal</button>
        </div>
      `,
    });
  }

  static async archiveGoal(goalId) {
    try {
      await ApiService.archiveGoal(goalId);
      ModalManager.close();
      Toast.show('Goal archived. Legacy values were preserved.', 'success');
      await this.render(App.workspaceContainer());
    } catch (error) {
      Toast.show(error.message || 'Unable to archive the goal.', 'error');
    }
  }

  static openDetailedDrilldownDrawer() {
    const data = this.lastData;
    if (!data) {
      Toast.show('Report data is not loaded yet.', 'error');
      return;
    }
    const ov = data.month_overview;
    const services = data.top_services || [];
    const recommendations = data.recommendations || [];
    const analysis = data.nova_analysis || [];
    const analytics = data.opportunity_analytics || {};

    DrawerManager.open({
      title: 'Detailed BD Performance Drilldown',
      contentHtml: `
        <div style="display: flex; flex-direction: column; gap: 16px;">
          <div class="card" style="padding: 14px;">
            <h4 style="font-size: 13px; font-weight: 700; color: var(--primary); margin-bottom: 6px;">Executive Summary</h4>
            <p style="font-size: 12px; color: var(--text-muted); line-height: 1.5;">
              Period: ${escapeHtml(data.period)}.<br />
              Won opportunity value: ${ov.revenue_current === null || ov.revenue_current === undefined ? 'No data' : escapeHtml(formatDealValue(ov.revenue_current, ov.revenue_currency || undefined))}
              against ${ov.revenue_target === null || ov.revenue_target === undefined ? 'no matching target' : escapeHtml(formatDealValue(ov.revenue_target, ov.revenue_currency || undefined))}.
              Reply rate: ${ov.reply_rate_current === null || ov.reply_rate_current === undefined ? 'No data' : `${Number(ov.reply_rate_current).toFixed(1)}%`}.
              BD health: ${escapeHtml(ov.bd_health_label || 'Not calculated')}.
            </p>
          </div>

          <div class="card" style="padding: 14px;">
            <h4 style="font-size: 13px; font-weight: 700; color: var(--text-main); margin-bottom: 6px;">Value by currency</h4>
            <p style="font-size: 12px; color: var(--text-muted); line-height: 1.5;">${escapeHtml((data.data_notes && data.data_notes.currency) || '')}</p>
            <div style="margin-top: 8px;">${this.currencyList(data.currency_values && data.currency_values.won_value)}</div>
            <div style="margin-top: 8px;">${this.currencyList(data.currency_values && data.currency_values.pipeline_value)}</div>
          </div>

          <div class="card" style="padding: 14px;">
            <h4 style="font-size: 13px; font-weight: 700; color: var(--text-main); margin-bottom: 6px;">History Quality</h4>
            <p style="font-size: 12px; color: var(--text-muted); line-height: 1.5;">${escapeHtml(analytics.history_note || 'No history quality note recorded.')}</p>
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 8px; font-size: 12px;">
              <div><span style="color: var(--text-muted);">Legacy snapshots:</span> <strong>${Number(analytics.legacy_snapshot_count || 0)}</strong></div>
              <div><span style="color: var(--text-muted);">Without any history:</span> <strong>${Number(analytics.opportunities_without_history || 0)}</strong></div>
              <div><span style="color: var(--text-muted);">Transition events:</span> <strong>${Number(analytics.transition_event_count || 0)}</strong></div>
              <div><span style="color: var(--text-muted);">Stage entries in period:</span> <strong>${Object.values(analytics.stage_entries || {}).reduce((sum, value) => sum + Number(value || 0), 0)}</strong></div>
            </div>
          </div>

          <div class="card" style="padding: 14px;">
            <h4 style="font-size: 13px; font-weight: 700; color: var(--text-main); margin-bottom: 6px;">Service Conversion Breakdown</h4>
            ${services.length === 0
              ? '<p class="team-muted-paragraph">No service performance data recorded.</p>'
              : `<div style="display: flex; flex-direction: column; gap: 8px; font-size: 12px;">
                  ${services.map((service) => `
                    <div style="display: flex; justify-content: space-between; gap: 12px;">
                      <span>${escapeHtml(service.service)}</span>
                      <strong>${Number(service.win_rate || 0)}% win rate (${Number(service.won || 0)} / ${Number(service.opportunities || 0)})</strong>
                    </div>
                  `).join('')}
                </div>`}
          </div>

          <div class="card" style="padding: 14px;">
            <h4 style="font-size: 13px; font-weight: 700; color: var(--text-main); margin-bottom: 6px;">Stored Analysis</h4>
            <p style="font-size: 10px; color: var(--text-subtle); margin-bottom: 6px;">Rule-based statements generated from the current period's records. No external AI provider is used.</p>
            ${analysis.length === 0
              ? '<p class="team-muted-paragraph">No analysis points are stored for this period.</p>'
              : `<ul style="padding-left: 16px; font-size: 12px; color: var(--text-muted); line-height: 1.6;">
                  ${analysis.map((item) => `<li>${escapeHtml(item)}</li>`).join('')}
                </ul>`}
          </div>

          <div class="card" style="padding: 14px;">
            <h4 style="font-size: 13px; font-weight: 700; color: var(--text-main); margin-bottom: 6px;">Recommendations</h4>
            ${recommendations.length === 0
              ? '<p class="team-muted-paragraph">No recommendations are available for this period.</p>'
              : `<ul style="padding-left: 16px; font-size: 12px; color: var(--text-muted); line-height: 1.6;">
                  ${recommendations.map((item) => `<li>${escapeHtml(item)}</li>`).join('')}
                </ul>`}
          </div>
        </div>
      `,
    });
  }
}

window.ReportsPage = ReportsPage;
