// Page 5: Reports & Performance
class ReportsPage {
  static currentPeriod = 'May 1 – May 31, 2025';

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
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="ReportsPage.render(document.getElementById('main-workspace'))">Retry</button>
        </div>
      `;
    }
  }

  static renderContent(container, data) {
    const ov = data.month_overview;
    const eng = data.engagement;

    container.innerHTML = `
      <!-- Header Row -->
      <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 20px;">
        <div class="page-header-block" style="margin: 0;">
          <h1 class="page-main-title">Reports & Performance</h1>
          <p class="page-subtitle">Track, measure and improve your business development performance.</p>
        </div>

        <div style="display: flex; gap: 10px;">
          <button class="date-selector-btn" onclick="ReportsPage.changePeriodModal()">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>
            <span>${this.currentPeriod} ▾</span>
          </button>
          <a href="/api/import-export/export/reports" class="btn btn-secondary" style="font-size: 12px;" download>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
            <span>Export CSV</span>
          </a>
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
            <div class="progress-bar-container" style="flex: 1; margin-right: 8px;">
              <div class="progress-bar-fill progress-bar-success" style="width: ${ov.revenue_percentage}%;"></div>
            </div>
            <span style="color: #10B981;">${ov.revenue_percentage}%</span>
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
            <div class="progress-bar-container" style="flex: 1; margin-right: 8px;">
              <div class="progress-bar-fill" style="width: ${ov.intro_calls_percentage}%;"></div>
            </div>
            <span style="color: var(--primary);">${ov.intro_calls_percentage}%</span>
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
            <div class="progress-bar-container" style="flex: 1; margin-right: 8px;">
              <div class="progress-bar-fill progress-bar-warning" style="width: ${ov.pilot_projects_percentage}%;"></div>
            </div>
            <span style="color: var(--text-muted);">${ov.pilot_projects_percentage}%</span>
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
            <div class="progress-bar-container" style="flex: 1; margin-right: 8px;">
              <div class="progress-bar-fill progress-bar-success" style="width: ${ov.new_clients_percentage}%;"></div>
            </div>
            <span style="color: var(--text-muted);">${ov.new_clients_percentage}%</span>
          </div>
        </div>

        <!-- 5. Reply Rate -->
        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon purple">📊</div>
            <span>Reply Rate</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">${ov.reply_rate_current}%</div>
            <div class="report-kpi-target">vs last month 28%</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: #10B981; font-weight: 700;">↑ 8%</span>
          </div>
        </div>

        <!-- 6. BD Health Score -->
        <div class="report-kpi-card">
          <div class="report-kpi-header">
            <div class="report-kpi-icon purple">💜</div>
            <span>BD Health Score</span>
          </div>
          <div class="report-kpi-body">
            <div class="report-kpi-number">${ov.bd_health_score} <span style="font-size: 13px; color: var(--text-muted);">/100</span></div>
            <div style="color: #8B5CF6; font-size: 11px; margin-top: 2px;">★★★★★</div>
          </div>
          <div class="report-kpi-footer">
            <span style="color: #10B981; font-weight: 700;">${ov.bd_health_label}</span>
          </div>
        </div>
      </div>

      <!-- Section Row 1: Funnel, Engagement, Top Regions -->
      <div class="reports-section-grid">
        <!-- Pipeline Funnel -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Pipeline Funnel</h3>
            <span style="font-size: 11px; color: var(--text-muted);">This Month ▾</span>
          </div>
          <div class="card-body">
            <div class="funnel-container">
              ${data.pipeline_funnel.map(f => `
                <div class="funnel-stage-row">
                  <span class="funnel-stage-name">${f.stage_name}</span>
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
            <div style="margin-top: 14px; display: flex; justify-content: space-between;">
              <a href="javascript:void(0)" onclick="Toast.show('Drilling into LinkedIn metrics...', 'info')" style="font-size: 11px; font-weight: 700;">View LinkedIn Report →</a>
              <a href="javascript:void(0)" onclick="Toast.show('Drilling into Email metrics...', 'info')" style="font-size: 11px; font-weight: 700;">View Email Report →</a>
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
                    <td><strong>${r.region}</strong></td>
                    <td>${r.meetings}</td>
                    <td>${r.clients}</td>
                    <td style="font-weight: 700; color: #10B981;">$${r.revenue.toLocaleString()}</td>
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
                    <td><strong>${s.service}</strong></td>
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
              <span style="color: var(--primary); font-weight: 700;">◆ Revenue ($USD)</span>
              <span style="color: #3B82F6; font-weight: 700;">◆ Meetings</span>
              <span style="color: #10B981; font-weight: 700;">◆ New Clients</span>
            </div>
            <!-- Interactive SVG Trend Chart -->
            <svg class="trend-chart-container" viewBox="0 0 320 100">
              <polyline fill="none" stroke="rgba(99, 102, 241, 0.2)" stroke-width="2" points="10,70 60,60 120,65 180,45 240,55 300,30" />
              <polyline fill="none" stroke="#6366F1" stroke-width="2.5" points="10,70 60,60 120,65 180,45 240,55 300,30" />
              <circle cx="10" cy="70" r="3" fill="#6366F1" />
              <circle cx="60" cy="60" r="3" fill="#6366F1" />
              <circle cx="120" cy="65" r="3" fill="#6366F1" />
              <circle cx="180" cy="45" r="3" fill="#6366F1" />
              <circle cx="240" cy="55" r="3" fill="#6366F1" />
              <circle cx="300" cy="30" r="4" fill="#6366F1" />
              <text x="5" y="95" font-size="9" fill="#94A3B8">Dec</text>
              <text x="55" y="95" font-size="9" fill="#94A3B8">Jan</text>
              <text x="115" y="95" font-size="9" fill="#94A3B8">Feb</text>
              <text x="175" y="95" font-size="9" fill="#94A3B8">Mar</text>
              <text x="235" y="95" font-size="9" fill="#94A3B8">Apr</text>
              <text x="290" y="95" font-size="9" fill="#94A3B8">May</text>
            </svg>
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
                <span style="font-weight: 700;">100</span>
              </div>
              <div style="display: flex; justify-content: space-between;">
                <span>Completed</span>
                <span style="font-weight: 700; color: var(--primary);">68 (68%)</span>
              </div>
              <div class="progress-bar-container">
                <div class="progress-bar-fill" style="width: 68%;"></div>
              </div>
              <div style="display: flex; justify-content: space-between; margin-top: 4px;">
                <span>Follow-ups Pending</span>
                <span style="font-weight: 700;">24</span>
              </div>
              <div style="display: flex; justify-content: space-between;">
                <span>Overdue Follow-ups</span>
                <span style="font-weight: 700; color: #DC2626;">8</span>
              </div>
              <div style="display: flex; justify-content: space-between;">
                <span>New Connections</span>
                <span style="font-weight: 700; color: #10B981;">41</span>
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
                <span>${a}</span>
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
                <span>${r}</span>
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

  static openDetailedDrilldownDrawer() {
    DrawerManager.open({
      title: 'Detailed Monthly BD Performance Drilldown',
      contentHtml: `
        <div style="display: flex; flex-direction: column; gap: 16px;">
          <div class="card" style="padding: 14px;">
            <h4 style="font-size: 13px; font-weight: 700; color: var(--primary); margin-bottom: 6px;">Executive Summary</h4>
            <p style="font-size: 12px; color: var(--text-muted); line-height: 1.5;">
              Monthly Revenue closed at <strong>$14,200</strong> against the <strong>$20,000</strong> goal. 
              The UK market delivered 44% of total pipeline value driven by high demand for commercial clean-up and compositing burst capacity.
            </p>
          </div>

          <div class="card" style="padding: 14px;">
            <h4 style="font-size: 13px; font-weight: 700; color: var(--text-main); margin-bottom: 6px;">Service Conversion Breakdown</h4>
            <div style="display: flex; flex-direction: column; gap: 8px; font-size: 12px;">
              <div style="display: flex; justify-content: space-between;">
                <span>Traditional VFX</span>
                <strong>25.0% Win Rate (3 / 12)</strong>
              </div>
              <div style="display: flex; justify-content: space-between;">
                <span>3D Asset Creation</span>
                <strong>25.0% Win Rate (2 / 8)</strong>
              </div>
              <div style="display: flex; justify-content: space-between;">
                <span>AI Commercial Production</span>
                <strong>16.7% Win Rate (1 / 6)</strong>
              </div>
            </div>
          </div>

          <div class="card" style="padding: 14px;">
            <h4 style="font-size: 13px; font-weight: 700; color: var(--text-main); margin-bottom: 6px;">Strategic Action Plan</h4>
            <ul style="padding-left: 16px; font-size: 12px; color: var(--text-muted); line-height: 1.6;">
              <li>Secure 1 test project pilot with Canadian VFX prospects.</li>
              <li>Pitch AI Commercial style exploration to London agencies.</li>
              <li>Re-engage uncontacted Tier 1 US creative studios.</li>
            </ul>
          </div>
        </div>
      `
    });
  }

  static changePeriodModal() {
    ModalManager.open({
      title: 'Select Report Period',
      contentHtml: `
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
          <button class="btn btn-primary" onclick="ReportsPage.setReportPeriod('May 1 – May 31, 2025')">May 2025 (Current Demo)</button>
          <button class="btn btn-secondary" onclick="ReportsPage.setReportPeriod('April 1 – April 30, 2025')">April 2025</button>
          <button class="btn btn-secondary" onclick="ReportsPage.setReportPeriod('Q2 2025')">Q2 2025</button>
          <button class="btn btn-secondary" onclick="ReportsPage.setReportPeriod('Year to Date 2025')">YTD 2025</button>
        </div>
      `
    });
  }

  static setReportPeriod(period) {
    this.currentPeriod = period;
    ModalManager.close();
    Toast.show(`Loaded report for ${period}`, 'success');
    this.render(document.getElementById('main-workspace'));
  }
}

window.ReportsPage = ReportsPage;
