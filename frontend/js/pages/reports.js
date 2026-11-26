// Page 5: Reports & Performance
class ReportsPage {
  static currentPeriod = 'This Month';
  static lastData = null;

  static async render(container, params = {}) {
    NovaCopilotComponent.setContext('reports');

    container.innerHTML = `
      <div style="padding: 40px; text-align: center; color: var(--text-muted);">
        <svg style="animation: spin 1s linear infinite;" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        <p style="margin-top: 10px; font-size: 13px;">Compiling BD Performance Reports...</p>
      </div>
    `;

    try {
      const data = await ApiService.getReports(this.currentPeriod);
      this.renderContent(container, data);
    } catch (err) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load Reports</h3>
          <p style="font-size: 12px; margin-top: 6px;">${err.message}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="ReportsPage.render(App.workspaceContainer())">Retry</button>
        </div>
      `;
    }
  }

  static renderContent(container, data) {
    this.lastData = data;
    const ov = data.month_overview;
    const eng = data.engagement;
    const outreach = data.outreach_summary || {};
    const trendChart = this.renderTrendChart(data.monthly_trend || []);

    container.innerHTML = `
      <!-- Header Row -->
      <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 20px;">
        <div class="page-header-block" style="margin: 0;">
          <h1 class="page-main-title">Reports & Performance</h1>
          <p class="page-subtitle">Track, measure and improve your business development performance from stored CRM records.</p>
        </div>

        <div style="display: flex; gap: 10px; align-items: center;">
          <span class="date-selector-btn" style="cursor: default; color: var(--text-muted);">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>
            <span>Current month</span>
          </span>
          ${AppState.can('crm.export')
            ? `<a href="/api/import-export/export/reports" class="btn btn-secondary" style="font-size: 12px;" download>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
                <span>Export CSV</span>
              </a>`
            : ''}
        </div>
      </div>

      <!-- Top Scannable KPI Row (6 Cards) -->
      <div class="reports-kpi-grid">
        <!-- 1. Revenue -->
        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon green">$</div>
            <span>Revenue</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">$${ov.revenue_current.toLocaleString()}</div>
            <div class="report-kpi-target">/ $${ov.revenue_target.toLocaleString()}</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: var(--text-muted); font-size: 10px;">${escapeHtml(ov.revenue_source || 'Stored goal progress')}</span>
          </div>
        </div>

        <!-- 2. Intro Calls -->
        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon blue">📞</div>
            <span>Intro Calls</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">${ov.intro_calls_current}</div>
            <div class="report-kpi-target">/ ${ov.intro_calls_target}</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: var(--text-muted); font-size: 10px;">${escapeHtml(ov.intro_calls_source || 'Stored goal progress')}</span>
          </div>
        </div>

        <!-- 3. Pilot Projects -->
        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon amber">🚀</div>
            <span>Pilot Projects</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">${ov.pilot_projects_current}</div>
            <div class="report-kpi-target">/ ${ov.pilot_projects_target}</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: var(--text-muted); font-size: 10px;">${escapeHtml(ov.pilot_projects_source || 'Stored goal progress')}</span>
          </div>
        </div>

        <!-- 4. New Clients -->
        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon green">👥</div>
            <span>New Clients</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">${ov.new_clients_current}</div>
            <div class="report-kpi-target">/ ${ov.new_clients_target}</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: var(--text-muted); font-size: 10px;">${escapeHtml(ov.new_clients_source || 'Stored goal progress')}</span>
          </div>
        </div>

        <!-- 5. Reply Rate -->
        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon purple">📊</div>
            <span>Reply Rate</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">${Number(ov.reply_rate_current || 0)}%</div>
            <div class="report-kpi-target">${escapeHtml(ov.reply_rate_change || 'No comparison available')}</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: var(--text-muted); font-weight: 600; font-size: 10px;">${escapeHtml(ov.reply_rate_source || 'No reply-rate goal configured')}</span>
          </div>
        </div>

        <!-- 6. BD Health Score -->
        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon purple">💜</div>
            <span>BD Health Score</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">${ov.bd_health_score === null ? 'No data' : `${ov.bd_health_score} <span style="font-size: 13px; color: var(--text-muted);">/100</span>`}</div>
            <div style="color: #8B5CF6; font-size: 11px; margin-top: 2px;">Stored account scores</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: #10B981; font-weight: 700; font-size: 10px;">${escapeHtml(ov.bd_health_label)}</span>
            <span style="color: var(--text-muted); font-size: 9px; display: block; margin-top: 2px;">${escapeHtml(ov.health_source || '')}</span>
          </div>
        </div>
      </div>

      <!-- Section Row 1: Funnel, Engagement, Top Regions -->
      <div class="reports-section-grid">
        <!-- Pipeline Funnel -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Pipeline Funnel</h3>
            <span style="font-size: 11px; color: var(--text-muted);">Current workspace snapshot</span>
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
              <a href="#relationships" style="font-size: 11px; font-weight: 700;">View Full Funnel →</a>
            </div>
          </div>
        </div>

        <!-- Engagement Overview -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Engagement Overview</h3>
            <span style="font-size: 11px; color: var(--text-muted);">This Month ▾</span>
          </div>
          <div class="card-body">
            <div class="engagement-compare-grid">
              <!-- LinkedIn Box -->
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

              <!-- Email Box -->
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
              <span style="font-size: 11px; color: var(--text-subtle);">Detailed channel drilldown is not implemented; counts come from stored activity records.</span>
            </div>
          </div>
        </div>

        <!-- Top Performing Regions -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Top Performing Regions</h3>
            <span style="font-size: 11px; color: var(--text-muted);">This Month ▾</span>
          </div>
          <div class="card-body" style="padding: 0;">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Region</th>
                  <th>Meetings</th>
                  <th>Clients</th>
                  <th>Revenue</th>
                </tr>
              </thead>
              <tbody>
                ${data.top_regions.map(r => `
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

      <!-- Section Row 2: Top Services, Monthly Trend, Outreach Summary -->
      <div class="reports-section-grid">
        <!-- Top Services -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Top Performing Services</h3>
            <span style="font-size: 11px; color: var(--text-muted);">This Month ▾</span>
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
                ${data.top_services.map(s => `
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

        <!-- Monthly Trend Chart -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Monthly Trend (Last 6 Months)</h3>
          </div>
          <div class="card-body">
            <div style="display: flex; gap: 12px; font-size: 11px; margin-bottom: 6px;">
              <span style="color: var(--primary); font-weight: 700;">◆ Revenue (single known currency)</span>
            </div>
            <!-- Interactive SVG Trend Chart -->
            ${trendChart}
            ${data.monthly_trend.some((point) => point.mixed_currency)
              ? '<p style="font-size: 10px; color: var(--text-subtle); margin-top: 6px;">Revenue is not summed for months containing mixed or unrecorded currencies.</p>'
              : ''}
          </div>
        </div>

        <!-- Outreach Summary -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Outreach Summary</h3>
            <span style="font-size: 11px; color: var(--text-muted);">This Month ▾</span>
          </div>
          <div class="card-body">
            <div style="display: flex; flex-direction: column; gap: 8px; font-size: 12px;">
              <div style="display: flex; justify-content: space-between;">
                <span>Outreach Target</span>
                <span style="font-weight: 700;">${Number(outreach.outreach_target || 0)}</span>
              </div>
              <div style="display: flex; justify-content: space-between;">
                <span>Completed</span>
                <span style="font-weight: 700; color: var(--primary);">${Number(outreach.completed || 0)} (${Number(outreach.completed_percentage || 0)}%)</span>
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

      <!-- Bottom Nova Monthly Analysis & Strategic Recommendations -->
      <div class="nova-reports-analysis-card">
        <div>
          <div style="display: flex; align-items: center; gap: 8px;">
            <div class="nova-robot-icon" style="width: 26px; height: 26px;">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"></path></svg>
            </div>
            <strong style="font-size: 14px; color: var(--text-main);">This Month Analysis by Nova</strong>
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
      return { x, y, label: String(point.month || '') };
    });
    const polyline = coords.map((point) => `${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(' ');
    return `
      <svg class="trend-chart-container" viewBox="0 0 320 100">
        <polyline fill="none" stroke="#6366F1" stroke-width="2.5" points="${polyline}" />
        ${coords.map((point) => `<circle cx="${point.x.toFixed(1)}" cy="${point.y.toFixed(1)}" r="3" fill="#6366F1" />`).join('')}
        ${coords.map((point) => `<text x="${point.x.toFixed(1)}" y="95" font-size="8" text-anchor="middle" fill="#94A3B8">${escapeHtml(point.label.slice(0, 3))}</text>`).join('')}
      </svg>
    `;
  }

  static openDetailedDrilldownDrawer() {
    const data = ReportsPage.lastData;
    if (!data) {
      Toast.show('Report data is not loaded yet.', 'error');
      return;
    }
    const ov = data.month_overview;
    const services = data.top_services || [];
    const recommendations = data.recommendations || [];
    const analysis = data.nova_analysis || [];

    DrawerManager.open({
      title: 'Detailed Monthly BD Performance Drilldown',
      contentHtml: `
        <div style="display: flex; flex-direction: column; gap: 16px;">
          <div class="card" style="padding: 14px;">
            <h4 style="font-size: 13px; font-weight: 700; color: var(--primary); margin-bottom: 6px;">Executive Summary</h4>
            <p style="font-size: 12px; color: var(--text-muted); line-height: 1.5;">
              Revenue recorded ${escapeHtml(formatMoney(ov.revenue_current))} against
              ${escapeHtml(formatMoney(ov.revenue_target))} (${Number(ov.revenue_percentage || 0)}%).
              Reply rate is ${Number(ov.reply_rate_current || 0)}%; BD health score is
              ${Number(ov.bd_health_score || 0)}/100 (${escapeHtml(ov.bd_health_label || 'Not rated')}).
            </p>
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
