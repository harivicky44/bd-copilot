// Page 4: Nova Intelligence Center
class IntelligencePage {
  static async render(container) {
    NovaCopilotComponent.setContext('intelligence');

    container.innerHTML = `
      <div style="padding: 40px; text-align: center; color: var(--text-muted);">
        <svg style="animation: spin 1s linear infinite;" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        <p style="margin-top: 10px; font-size: 13px;">Analyzing Market Signals & Hiring Intel...</p>
      </div>
    `;

    try {
      const data = await ApiService.getIntelligence();
      this.renderContent(container, data);
    } catch (err) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load Intelligence</h3>
          <p style="font-size: 12px; margin-top: 6px;">${err.message}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="IntelligencePage.render(App.workspaceContainer())">Retry</button>
        </div>
      `;
    }
  }

  static renderContent(container, data) {
    container.innerHTML = `
      <!-- Intelligence Banner -->
      <div class="intel-banner-card">
        <div class="intel-banner-left">
          <div class="intel-sparkle-icon">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon></svg>
          </div>
          <div class="intel-banner-text">
            <h3>Nova Market Intelligence & Opportunity Radar</h3>
            <p>${escapeHtml(data.today_summary)}</p>
          </div>
        </div>
        <div>
          <button class="btn btn-primary" onclick="IntelligencePage.refresh()" title="Reload stored workspace signals">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="23 4 23 10 17 10"></polyline><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"></path></svg>
            <span>Refresh stored signals</span>
          </button>
        </div>
      </div>

      <!-- Natural Language AI Search -->
      <div class="ai-search-card">
        <div class="ai-search-box">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
          <input type="text" id="ai-intel-search-input" placeholder="Ask Nova Intelligence: e.g. 'Show UK studios hiring compositors' or 'Which accounts haven\\'t been contacted in 30 days?'" onkeydown="if(event.key==='Enter') IntelligencePage.executeSearch(this.value);" />
          <button class="btn btn-sm btn-primary" onclick="IntelligencePage.executeSearch(document.getElementById('ai-intel-search-input').value)">Search</button>
        </div>
        <div class="ai-chips-row">
          <span style="font-size: 11px; font-weight: 700; color: var(--text-muted);">Try:</span>
          <span class="ai-chip-prompt" onclick="IntelligencePage.executeSearch('Show UK studios hiring compositors')">"Show UK studios hiring compositors"</span>
          <span class="ai-chip-prompt" onclick="IntelligencePage.executeSearch('Target accounts uncontacted in 30 days')">"Target accounts uncontacted in 30 days"</span>
          <span class="ai-chip-prompt" onclick="IntelligencePage.executeSearch('Find companies showing AI commercial activity')">"Find companies showing AI commercial activity"</span>
        </div>
        <div id="ai-search-results-box" style="margin-top: 14px; display: none;"></div>
      </div>

      <!-- 2-Column Intelligence Layout -->
      <div class="intel-grid">
        <!-- Opportunity Radar Table -->
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">
              <span>Opportunity Radar</span>
              <span class="badge badge-in-conversation">Stored ranking</span>
            </h3>
            <span style="font-size: 11px; color: var(--text-muted);">Ranked by Service Fit & Hiring Signals</span>
          </div>
          <div class="card-body" style="padding: 0;">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Rank & Studio</th>
                  <th>Recorded Service</th>
                  <th>Recent Signal</th>
                  <th>Stored Score</th>
                </tr>
              </thead>
              <tbody>
                ${data.opportunity_radar.length === 0
                  ? '<tr><td colspan="4" style="text-align: center; color: var(--text-muted); font-size: 12px; padding: 24px;">No opportunity radar records in this workspace.</td></tr>'
                  : data.opportunity_radar.map((item, idx) => `
                    <tr onclick="window.location.hash='#accounts?id=${item.company_id}'" style="cursor: pointer;">
                      <td>
                        <div style="display: flex; align-items: center; gap: 10px;">
                          <span style="font-weight: 800; color: var(--primary); font-size: 13px;">#${idx + 1}</span>
                          <div>
                            <div style="font-weight: 700; color: var(--text-main);">${escapeHtml(item.company_name)}</div>
                            <div style="font-size: 11px; color: var(--text-muted);">${escapeHtml(item.country)}</div>
                          </div>
                        </div>
                      </td>
                      <td><span style="font-size: 12px; font-weight: 600;">${escapeHtml(item.fit_service || 'Not assessed')}</span></td>
                      <td>
                        <div style="font-size: 11px; color: var(--text-main);">${escapeHtml(item.recent_signal)}</div>
                        <div style="font-size: 10px; color: var(--text-subtle);">${item.signal_days_ago === null || item.signal_days_ago === undefined ? 'No dated signal' : `${Number(item.signal_days_ago)} days ago`}</div>
                      </td>
                      <td>
                        <span class="top-opp-fit-badge" style="font-size: 13px;">${item.score === null || item.score === undefined ? 'N/A' : `${Number(item.score)}%`}</span>
                      </td>
                    </tr>
                  `).join('')}
              </tbody>
            </table>
          </div>
        </div>

        <!-- Hiring Signals & Smart Recommendations -->
        <div style="display: flex; flex-direction: column; gap: 20px;">
          <!-- Smart Recommendations Card -->
          <div class="card">
            <div class="card-header">
              <h3 class="card-title">Nova Smart Recommendations</h3>
            </div>
            <div class="card-body">
              <div style="display: flex; flex-direction: column; gap: 12px;">
                ${data.smart_recommendations.length === 0
                  ? '<p style="font-size: 12px; color: var(--text-muted);">No stored recommendations for this workspace.</p>'
                  : data.smart_recommendations.map(rec => `
                    <div class="action-item-row" style="background: #FFFFFF; border: 1px solid var(--border-color); flex-direction: column; align-items: flex-start; gap: 6px;" onclick="window.location.hash='#accounts?id=${rec.target_company_id}'">
                      <div style="display: flex; justify-content: space-between; width: 100%;">
                        <span class="badge badge-high-priority" style="font-size: 10px;">${escapeHtml(rec.type)}</span>
                        <span style="font-size: 10px; font-weight: 700; color: #10B981;">Confidence: ${escapeHtml(rec.confidence)}</span>
                      </div>
                      <div style="font-size: 12px; font-weight: 700; color: var(--text-main);">${escapeHtml(rec.title)}</div>
                      <div style="font-size: 11px; color: var(--text-muted); line-height: 1.4;">${escapeHtml(rec.action)}</div>
                    </div>
                  `).join('')}
              </div>
            </div>
          </div>

          <!-- Active Hiring Feed -->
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
                            <span class="signal-relevance-pill">${Number(h.relevance_score || 0)}% Match</span>
                          </div>
                          <p class="signal-desc-text">${escapeHtml(h.description)}</p>
                          <div class="signal-action-footer">
                            <span style="color: var(--text-subtle);">Target: <strong>${escapeHtml(h.company_name || 'Unknown')}</strong></span>
                            ${safeUrl(h.source_url)
                              ? `<a href="${escapeHtml(safeUrl(h.source_url))}" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()">Open source →</a>`
                              : '<span style="color: var(--text-subtle);">No source URL</span>'}
                          </div>
                        </div>
                      </div>
                    `).join('')}
                  </div>`}
            </div>
          </div>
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
        <p style="font-size: 12px; color: var(--primary); font-weight: 600;">Nova is processing natural language query...</p>
      </div>
    `;

    try {
      const res = await ApiService.intelligenceSearch(query);
      box.innerHTML = `
        <div style="padding: 14px; background: #FFFFFF; border: 1px solid var(--primary); border-radius: var(--radius-md); box-shadow: var(--shadow-sm);">
          <div style="font-size: 12px; font-weight: 700; color: var(--primary); margin-bottom: 6px;">
            Search interpretation: ${escapeHtml(res.ai_interpretation)}
          </div>
          <div style="display: flex; gap: 8px; flex-wrap: wrap; margin-top: 8px;">
            ${res.matched_companies.map(c => `
              <button class="filter-pill-btn active" onclick="window.location.hash='#accounts?id=${c.id}'">Studio: ${escapeHtml(c.company_name)}</button>
            `).join('')}
            ${res.matched_leads.map(l => `
              <button class="filter-pill-btn" onclick="window.location.hash='#relationships?id=${l.id}'">Contact: ${escapeHtml(l.full_name)}</button>
            `).join('')}
          </div>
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
