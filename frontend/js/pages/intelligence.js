// Page 4: Deterministic workspace intelligence
class IntelligencePage {
  static async render(container) {
    NovaCopilotComponent.setContext('intelligence');

    container.innerHTML = `
      <div style="padding: 40px; text-align: center; color: var(--text-muted);">
        <svg style="animation: spin 1s linear infinite;" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        <p style="margin-top: 10px; font-size: 13px;">Evaluating workspace evidence and stored signals...</p>
      </div>
    `;

    try {
      const data = await ApiService.getIntelligence();
      this.renderContent(container, data);
    } catch (err) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load Intelligence</h3>
          <p style="font-size: 12px; margin-top: 6px;">${escapeHtml(err.message)}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="IntelligencePage.render(App.workspaceContainer())">Retry</button>
        </div>
      `;
    }
  }

  static severityBadge(severity) {
    const value = String(severity || 'info').toLowerCase();
    const cls = value === 'urgent' ? 'badge-high-priority'
      : value === 'high' ? 'badge-medium-priority'
        : value === 'medium' ? 'badge-in-conversation'
          : 'badge-active';
    return `<span class="badge ${cls}" style="font-size: 9px; text-transform: uppercase;">${escapeHtml(value)}</span>`;
  }

  static evidenceText(evidence) {
    if (!evidence || typeof evidence !== 'object') return 'No evidence details recorded.';
    const entries = Object.entries(evidence)
      .filter(([, value]) => value !== null && value !== undefined && value !== '')
      .slice(0, 4)
      .map(([key, value]) => {
        const rendered = typeof value === 'object' ? JSON.stringify(value) : String(value);
        return `${key}: ${rendered}`;
      });
    return entries.length ? entries.join(' · ') : 'No evidence details recorded.';
  }

  static signalCard(signal) {
    return `
      <div class="action-item-row" style="background: #FFFFFF; border: 1px solid var(--border-color); flex-direction: column; align-items: flex-start; gap: 6px; cursor: ${signal.action_route ? 'pointer' : 'default'};"
           title="Dedupe key: ${escapeHtml(signal.dedupe_key || '')}"
           ${signal.action_route ? `onclick="window.location.hash='${escapeHtml(String(signal.action_route))}'"` : ''}>
        <div style="display: flex; justify-content: space-between; width: 100%; gap: 8px;">
          ${this.severityBadge(signal.severity)}
          <span style="font-size: 9px; color: var(--text-subtle);">${escapeHtml(signal.signal_type || 'signal')}</span>
        </div>
        <div style="font-size: 12px; font-weight: 700; color: var(--text-main);">${escapeHtml(signal.title || 'Workspace signal')}</div>
        <div style="font-size: 11px; color: var(--text-muted); line-height: 1.4;">${escapeHtml(signal.reason || '')}</div>
        <div style="font-size: 10px; color: var(--text-subtle); line-height: 1.4;">Evidence: ${escapeHtml(this.evidenceText(signal.evidence))}</div>
        <div style="font-size: 10px; color: var(--primary); font-weight: 600;">Next: ${escapeHtml(signal.suggested_action || 'Review the record.')}</div>
      </div>
    `;
  }

  static renderContent(container, data) {
    const stats = data.market_stats || {};
    const activeSignals = data.active_signals || data.intelligence_items || [];
    const resolvedSignals = data.resolved_signals || [];
    const recommendations = data.smart_recommendations || [];

    container.innerHTML = `
      <div class="intel-banner-card">
        <div class="intel-banner-left">
          <div class="intel-sparkle-icon">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon></svg>
          </div>
          <div class="intel-banner-text">
            <h3>Workspace Intelligence & Opportunity Radar</h3>
            <p>${escapeHtml(data.today_summary)}</p>
            <p style="font-size: 10px; color: var(--text-subtle); margin-top: 4px;">Deterministic rules over workspace CRM records. No external AI provider or scraped LinkedIn data is used.</p>
          </div>
        </div>
        <div>
          <button class="btn btn-primary" onclick="IntelligencePage.refresh()" title="Reload stored workspace signals">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="23 4 23 10 17 10"></polyline><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"></path></svg>
            <span>Refresh stored signals</span>
          </button>
        </div>
      </div>

      <div class="reports-kpi-grid" style="grid-template-columns: repeat(4, minmax(0, 1fr));">
        <div class="report-kpi-card">
          <div class="report-kpi-header"><div class="report-kpi-icon purple">◉</div><span>Active rule signals</span></div>
          <div class="report-kpi-body"><div class="report-kpi-number">${Number(stats.active_rule_signals || activeSignals.length || 0)}</div></div>
          <div class="report-kpi-footer"><span style="font-size: 10px; color: var(--text-muted);">Deduplicated per current condition</span></div>
        </div>
        <div class="report-kpi-card">
          <div class="report-kpi-header"><div class="report-kpi-icon blue">▣</div><span>Active opportunities</span></div>
          <div class="report-kpi-body"><div class="report-kpi-number">${Number(stats.active_opportunities || 0)}</div></div>
          <div class="report-kpi-footer"><span style="font-size: 10px; color: var(--text-muted);">Current CRM snapshot</span></div>
        </div>
        <div class="report-kpi-card">
          <div class="report-kpi-header"><div class="report-kpi-icon amber">◷</div><span>Overdue tasks</span></div>
          <div class="report-kpi-body"><div class="report-kpi-number">${Number(stats.overdue_tasks || 0)}</div></div>
          <div class="report-kpi-footer"><span style="font-size: 10px; color: var(--text-muted);">Pending or in progress</span></div>
        </div>
        <div class="report-kpi-card">
          <div class="report-kpi-header"><div class="report-kpi-icon green">◎</div><span>Top recorded market</span></div>
          <div class="report-kpi-body"><div class="report-kpi-number" style="font-size: 18px;">${escapeHtml(stats.top_market || 'No data')}</div></div>
          <div class="report-kpi-footer"><span style="font-size: 10px; color: var(--text-muted);">Most frequent account country</span></div>
        </div>
      </div>

      <div class="ai-search-card">
        <div class="ai-search-box">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
          <input type="text" id="ai-intel-search-input" placeholder="Search names, stages, currencies, locations or filters such as hiring, overdue, inactive or closing" onkeydown="if(event.key==='Enter') IntelligencePage.executeSearch(this.value);" />
          <button class="btn btn-sm btn-primary" onclick="IntelligencePage.executeSearch(document.getElementById('ai-intel-search-input').value)">Search</button>
        </div>
        <div class="ai-chips-row">
          <span style="font-size: 11px; font-weight: 700; color: var(--text-muted);">Try:</span>
          <span class="ai-chip-prompt" onclick="IntelligencePage.executeSearch('hiring')">hiring</span>
          <span class="ai-chip-prompt" onclick="IntelligencePage.executeSearch('inactive 30 days')">inactive 30 days</span>
          <span class="ai-chip-prompt" onclick="IntelligencePage.executeSearch('closing soon')">closing soon</span>
          <span class="ai-chip-prompt" onclick="IntelligencePage.executeSearch('missing data')">missing data</span>
        </div>
        <div id="ai-search-results-box" style="margin-top: 14px; display: none;"></div>
      </div>

      <div class="intel-grid">
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">
              <span>Opportunity Radar</span>
              <span class="badge badge-in-conversation">Evidence ranked</span>
            </h3>
            <span style="font-size: 11px; color: var(--text-muted);">Accounts needing attention, ordered by latest recorded engagement</span>
          </div>
          <div class="card-body" style="padding: 0; overflow-x: auto;">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Rank & Studio</th>
                  <th>Recorded service</th>
                  <th>Evidence</th>
                  <th>Last engagement</th>
                  <th>Next action</th>
                </tr>
              </thead>
              <tbody>
                ${data.opportunity_radar.length === 0
                  ? '<tr><td colspan="5" style="text-align: center; color: var(--text-muted); font-size: 12px; padding: 24px;">No accounts in this workspace.</td></tr>'
                  : data.opportunity_radar.map((item, idx) => `
                    <tr>
                      <td>
                        <div style="display: flex; align-items: center; gap: 10px;">
                          <span style="font-weight: 800; color: var(--primary); font-size: 13px;">#${idx + 1}</span>
                          <div>
                            <a href="#accounts?id=${item.company_id}" style="font-weight: 700; color: var(--text-main);">${escapeHtml(item.company_name)}</a>
                            <div style="font-size: 11px; color: var(--text-muted);">${escapeHtml(item.country)}</div>
                          </div>
                        </div>
                      </td>
                      <td><span style="font-size: 12px; font-weight: 600;">${escapeHtml(item.fit_service || 'No recorded service')}</span></td>
                      <td>
                        <div style="font-size: 11px; color: var(--text-main);">${escapeHtml(item.recent_signal)}</div>
                        <div style="font-size: 10px; color: var(--text-subtle);">
                          ${Number((item.evidence && item.evidence.active_opportunity_count) || 0)} active opportunity(ies)
                          · score: not calculated
                        </div>
                      </td>
                      <td style="font-size: 11px; color: var(--text-muted);">
                        ${item.signal_days_ago === null || item.signal_days_ago === undefined ? 'No dated engagement' : `${Number(item.signal_days_ago)} days ago`}
                      </td>
                      <td><a href="${escapeHtml(item.next_action || `#accounts?id=${item.company_id}`)}" style="font-size: 11px; font-weight: 700;">${escapeHtml(item.outreach_recommendation)}</a></td>
                    </tr>
                  `).join('')}
              </tbody>
            </table>
          </div>
        </div>

        <div style="display: flex; flex-direction: column; gap: 20px;">
          <div class="card">
            <div class="card-header">
              <h3 class="card-title">Priority signals</h3>
            </div>
            <div class="card-body">
              <div style="display: flex; flex-direction: column; gap: 12px;">
                ${recommendations.length === 0
                  ? '<p style="font-size: 12px; color: var(--text-muted);">No active rule-based signals for this workspace.</p>'
                  : recommendations.map((signal) => this.signalCard(signal)).join('')}
              </div>
            </div>
          </div>

          <div class="card">
            <div class="card-header">
              <h3 class="card-title">Stored Studio Hiring Signals</h3>
            </div>
            <div class="card-body">
              ${data.hiring_signals.length === 0
                ? '<p style="font-size: 12px; color: var(--text-muted);">No hiring signals are stored for this workspace. Signal scanning is not connected.</p>'
                : `<div class="signal-stream">
                    ${data.hiring_signals.map(h => `
                      <div class="signal-card" onclick="window.location.hash='#accounts?id=${h.company_id}'" style="cursor: pointer;">
                        <div class="signal-tag-icon">💼</div>
                        <div class="signal-body">
                          <div class="signal-title-row">
                            <span class="signal-heading">${escapeHtml(h.title)}</span>
                            <span class="signal-relevance-pill">Stored relevance ${Number(h.relevance_score || 0)}</span>
                          </div>
                          <p class="signal-desc-text">${escapeHtml(h.description)}</p>
                          <div class="signal-action-footer">
                            <span style="color: var(--text-subtle);">Target: <strong>${escapeHtml(h.company_name || 'Unknown')}</strong></span>
                            ${safeUrl(h.source_url)
                              ? `<a href="${escapeHtml(safeUrl(h.source_url))}" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()">Open source →</a>`
                              : '<span style="color: var(--text-subtle);">No source URL</span>'}
                          </div>
                          <div style="font-size: 10px; color: var(--text-subtle); margin-top: 4px;">Stored relevance is not independently verified.</div>
                        </div>
                      </div>
                    `).join('')}
                  </div>`}
            </div>
          </div>
        </div>
      </div>

      <div class="card" style="margin-top: 20px;">
        <div class="card-header">
          <h3 class="card-title">All active workspace signals</h3>
          <span style="font-size: 11px; color: var(--text-muted);">${Number(activeSignals.length)} current condition(s)</span>
        </div>
        <div class="card-body">
          ${activeSignals.length === 0
            ? '<p style="font-size: 12px; color: var(--text-muted);">No active signals. Conditions clear automatically when the underlying record changes.</p>'
            : `<div style="display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px;">
                ${activeSignals.map((signal) => this.signalCard(signal)).join('')}
              </div>`}
        </div>
      </div>

      <div class="card" style="margin-top: 20px;">
        <div class="card-header">
          <h3 class="card-title">Recently resolved</h3>
          <span style="font-size: 11px; color: var(--text-muted);">Completed follow-up tasks</span>
        </div>
        <div class="card-body">
          ${resolvedSignals.length === 0
            ? '<p style="font-size: 12px; color: var(--text-muted);">No recently resolved follow-up tasks.</p>'
            : `<div style="display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px;">
                ${resolvedSignals.map((signal) => this.signalCard(signal)).join('')}
              </div>`}
        </div>
      </div>
    `;
  }

  static async executeSearch(query) {
    if (!query) return;
    const box = document.getElementById('ai-search-results-box');
    if (!box) return;

    box.style.display = 'block';
    box.innerHTML = `
      <div style="padding: 12px; background: #F8FAFC; border: 1px solid var(--border-color); border-radius: var(--radius-md);">
        <p style="font-size: 12px; color: var(--primary); font-weight: 600;">Searching recorded workspace fields...</p>
      </div>
    `;

    try {
      const res = await ApiService.intelligenceSearch(query);
      const companies = res.matched_companies || [];
      const leads = res.matched_leads || [];
      const opportunities = res.matched_opportunities || [];
      const signals = res.matched_signals || [];
      box.innerHTML = `
        <div style="padding: 14px; background: #FFFFFF; border: 1px solid var(--primary); border-radius: var(--radius-md); box-shadow: var(--shadow-sm);">
          <div style="font-size: 12px; font-weight: 700; color: var(--primary); margin-bottom: 6px;">
            Search interpretation: ${escapeHtml(res.ai_interpretation)}
          </div>
          <div style="font-size: 10px; color: var(--text-subtle); margin-bottom: 8px;">Deterministic search over recorded CRM fields. No external lookup was performed.</div>
          <div style="display: flex; gap: 8px; flex-wrap: wrap; margin-top: 8px;">
            ${companies.map(c => `
              <button class="filter-pill-btn active" onclick="window.location.hash='#accounts?id=${c.id}'">Account: ${escapeHtml(c.company_name)}</button>
            `).join('')}
            ${leads.map(l => `
              <button class="filter-pill-btn" onclick="window.location.hash='#relationships?id=${l.id}'">Contact: ${escapeHtml(l.full_name)}</button>
            `).join('')}
            ${opportunities.map(o => `
              <button class="filter-pill-btn" onclick="window.location.hash='#opportunities?id=${o.id}'">Opportunity: ${escapeHtml(o.title)}</button>
            `).join('')}
            ${signals.map(s => `
              <button class="filter-pill-btn" onclick="window.location.hash='#accounts?id=${s.company_id}'">Signal: ${escapeHtml(s.title)}</button>
            `).join('')}
          </div>
          ${companies.length + leads.length + opportunities.length + signals.length === 0
            ? '<p style="font-size: 12px; color: var(--text-muted); margin-top: 8px;">No recorded records matched this search.</p>'
            : ''}
          ${(res.filters || []).length
            ? `<div style="font-size: 10px; color: var(--text-subtle); margin-top: 8px;">Applied filters: ${escapeHtml(res.filters.join('; '))}</div>`
            : ''}
        </div>
      `;
    } catch (e) {
      box.innerHTML = '<div class="copilot-response-error"></div>';
      const errorBox = box.querySelector('.copilot-response-error');
      if (errorBox) errorBox.textContent = e.message || 'Search failed.';
    }
  }

  static refresh() {
    Toast.show('Reloading stored workspace signals.', 'info');
    IntelligencePage.render(App.workspaceContainer());
  }
}

window.IntelligencePage = IntelligencePage;
