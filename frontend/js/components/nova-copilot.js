// Global Nova AI Copilot Right Panel
class NovaCopilotComponent {
  static currentPage = 'mission_control';
  static currentEntityId = null;
  static activeTab = 'assistant';

  static init() {
    const input = document.getElementById('nova-chat-input');
    const sendBtn = document.getElementById('nova-send-btn');
    const closeBtn = document.getElementById('nova-close-btn');
    const refreshBtn = document.getElementById('nova-refresh-btn');

    if (sendBtn && input) {
      sendBtn.addEventListener('click', () => NovaCopilotComponent.handleSend());
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          NovaCopilotComponent.handleSend();
        }
      });
    }

    if (closeBtn) {
      closeBtn.addEventListener('click', () => {
        const root = document.getElementById('app-root');
        root.classList.toggle('copilot-collapsed');
      });
    }

    if (refreshBtn) {
      refreshBtn.addEventListener('click', () => {
        NovaCopilotComponent.refreshContext();
        Toast.show('Nova refreshed context', 'info');
      });
    }

    // Tab buttons
    const tabBtns = document.querySelectorAll('.copilot-tab-item');
    tabBtns.forEach(btn => {
      btn.addEventListener('click', (e) => {
        tabBtns.forEach(b => b.classList.remove('active'));
        e.target.classList.add('active');
        NovaCopilotComponent.activeTab = e.target.getAttribute('data-tab');
        NovaCopilotComponent.render();
      });
    });
  }

  static setContext(page, entityId = null) {
    this.currentPage = page;
    this.currentEntityId = entityId;
    this.render();
  }

  static refreshContext() {
    this.render();
  }

  static async render() {
    const stream = document.getElementById('copilot-stream');
    if (!stream) return;

    if (this.currentPage === 'relationships' && this.currentEntityId) {
      this.renderRelationshipsContext(stream);
    } else if (this.currentPage === 'accounts' && this.currentEntityId) {
      this.renderAccountsContext(stream);
    } else if (this.currentPage === 'reports') {
      this.renderReportsContext(stream);
    } else {
      this.renderMissionControlContext(stream);
    }
  }

  static renderRelationshipsContext(container) {
    container.innerHTML = `
      <div class="copilot-card">
        <div class="copilot-card-title">
          <span>What would you like to do?</span>
        </div>
        <div class="copilot-prompt-actions-grid">
          <button class="copilot-action-btn" onclick="NovaCopilotComponent.triggerAction('connection_note')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M16 8a6 6 0 0 1 6 6v7h-4v-7a2 2 0 0 0-2-2 2 2 0 0 0-2 2v7h-4v-7a6 6 0 0 1 6-6z"></path><rect x="2" y="9" width="4" height="12"></rect><circle cx="4" cy="4" r="2"></circle></svg>
            <span>Connection Note</span>
          </button>
          <button class="copilot-action-btn" onclick="NovaCopilotComponent.triggerAction('first_message')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg>
            <span>First Message</span>
          </button>
          <button class="copilot-action-btn" onclick="NovaCopilotComponent.triggerAction('follow_up')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="23 4 23 10 17 10"></polyline><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"></path></svg>
            <span>Follow-up Message</span>
          </button>
          <button class="copilot-action-btn" onclick="NovaCopilotComponent.triggerAction('email_draft')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"></path><polyline points="22,6 12,13 2,6"></polyline></svg>
            <span>Email Draft</span>
          </button>
          <button class="copilot-action-btn" onclick="NovaCopilotComponent.triggerAction('meeting_agenda')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>
            <span>Meeting Agenda</span>
          </button>
          <button class="copilot-action-btn" onclick="NovaCopilotComponent.triggerAction('proposal_note')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line><polyline points="10 9 9 9 8 9"></polyline></svg>
            <span>Proposal Note</span>
          </button>
        </div>
      </div>

      <div class="copilot-card">
        <div class="copilot-card-title">
          <span>Latest LinkedIn Activity</span>
          <a href="https://linkedin.com" target="_blank" style="font-size: 11px; font-weight: 600;">View on LinkedIn</a>
        </div>
        <div class="copilot-feed-item">
          <div class="feed-icon-circle">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3"></path></svg>
          </div>
          <div class="feed-content-wrap">
            <span class="feed-item-title">Demo liked a post</span>
            <span style="font-size: 11px; color: var(--text-muted);">Demo Studio Bravo shared behind-the-scenes from their latest project.</span>
            <span class="feed-item-time">2 days ago</span>
          </div>
        </div>

        <div class="copilot-feed-item">
          <div class="feed-icon-circle" style="background: #ECFDF5; color: #10B981;">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="7" width="20" height="14" rx="2" ry="2"></rect><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"></path></svg>
          </div>
          <div class="feed-content-wrap">
            <span class="feed-item-title">Demo Studio Bravo is hiring</span>
            <span style="font-size: 11px; color: var(--text-muted);">Senior Compositor (2 Openings in London)</span>
            <span class="feed-item-time">2 days ago</span>
          </div>
        </div>
      </div>

      <div id="copilot-response-target"></div>
    `;
  }

  static renderAccountsContext(container) {
    container.innerHTML = `
      <div class="copilot-card">
        <div class="copilot-card-title">
          <span>What would you like to explore?</span>
        </div>
        <div class="copilot-prompt-actions-grid">
          <button class="copilot-action-btn" onclick="NovaCopilotComponent.triggerAction('company_intel')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>
            <span>Company Intelligence</span>
          </button>
          <button class="copilot-action-btn" onclick="NovaCopilotComponent.triggerAction('best_services')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon></svg>
            <span>Best Services to Pitch</span>
          </button>
          <button class="copilot-action-btn" onclick="NovaCopilotComponent.triggerAction('who_to_contact')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path><circle cx="9" cy="7" r="4"></circle><path d="M23 21v-2a4 4 0 0 0-3-3.87"></path><path d="M16 3.13a4 4 0 0 1 0 7.75"></path></svg>
            <span>Who to Contact First</span>
          </button>
          <button class="copilot-action-btn" onclick="NovaCopilotComponent.triggerAction('outreach_strategy')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"></polygon></svg>
            <span>Outreach Strategy</span>
          </button>
          <button class="copilot-action-btn" onclick="NovaCopilotComponent.triggerAction('hiring_signals')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="7" width="20" height="14" rx="2" ry="2"></rect><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"></path></svg>
            <span>Hiring Signals</span>
          </button>
        </div>
      </div>

      <div class="copilot-card">
        <div class="copilot-card-title">
          <span>Latest Signals</span>
          <span style="font-size: 10px; color: var(--text-muted);">Active Monitor</span>
        </div>
        <div class="copilot-feed-item">
          <div class="feed-icon-circle" style="background: #ECFDF5; color: #10B981;">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="7" width="20" height="14" rx="2" ry="2"></rect><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"></path></svg>
          </div>
          <div class="feed-content-wrap">
            <span class="feed-item-title">Hiring: VFX Supervisor</span>
            <span style="font-size: 11px; color: var(--text-muted);">Recruiting in London for beverage commercial</span>
            <span class="feed-item-time">3 days ago</span>
          </div>
        </div>
        <div class="copilot-feed-item">
          <div class="feed-icon-circle" style="background: #EEF2FF; color: #6366F1;">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon></svg>
          </div>
          <div class="feed-content-wrap">
            <span class="feed-item-title">New Campaign Announced</span>
            <span style="font-size: 11px; color: var(--text-muted);">Global beverage brand campaign</span>
            <span class="feed-item-time">5 days ago</span>
          </div>
        </div>
      </div>

      <div id="copilot-response-target"></div>
    `;
  }

  static renderReportsContext(container) {
    container.innerHTML = `
      <div class="copilot-card">
        <div class="copilot-card-title">
          <span>Quick Insights</span>
        </div>
        <div style="display: flex; flex-direction: column; gap: 10px; font-size: 12px;">
          <div class="action-item-row" style="background: #FFFFFF;">
            <div class="action-item-left">
              <span style="color: #10B981;">📈</span>
              <span>Revenue is <strong>71%</strong> towards your $20K monthly goal.</span>
            </div>
          </div>
          <div class="action-item-row" style="background: #FFFFFF;">
            <div class="action-item-left">
              <span style="color: #6366F1;">💬</span>
              <span>Reply rate improved by <strong>8%</strong> compared to last month.</span>
            </div>
          </div>
          <div class="action-item-row" style="background: #FFFFFF;">
            <div class="action-item-left">
              <span style="color: #F59E0B;">🌍</span>
              <span><strong>UK</strong> is your best performing region this month.</span>
            </div>
          </div>
        </div>
      </div>

      <div class="copilot-card">
        <div class="copilot-card-title">
          <span>Recommended Actions</span>
        </div>
        <div style="display: flex; flex-direction: column; gap: 8px; font-size: 12px;">
          <div style="display: flex; gap: 8px; align-items: center;">
            <span style="color: var(--primary);">🎯</span>
            <span>Book 1 more intro call this week.</span>
          </div>
          <div style="display: flex; gap: 8px; align-items: center;">
            <span style="color: var(--primary);">✉️</span>
            <span>Follow up with 8 overdue prospects.</span>
          </div>
          <div style="display: gap: 8px; align-items: center;">
            <span style="color: var(--primary);">🇨🇦</span>
            <span>Focus more on Canadian studios.</span>
          </div>
        </div>
      </div>

      <div id="copilot-response-target"></div>
    `;
  }

  static renderMissionControlContext(container) {
    container.innerHTML = `
      <div class="copilot-card">
        <div class="copilot-card-title">
          <span>Good morning! ☀️</span>
        </div>
        <p style="font-size: 12px; color: var(--text-muted); line-height: 1.5; margin-bottom: 12px;">
          You have <strong>8 follow-ups due today</strong> and <strong>2 new replies</strong>.
        </p>
        <div style="display: flex; flex-direction: column; gap: 8px; font-size: 12px;">
          <div>
            <strong style="color: var(--text-main);">Top Priority</strong>
            <p style="color: var(--text-muted); font-size: 11px;">• Demo Studio Alpha (Demo replied yesterday. Best next action: Follow up.)</p>
          </div>
          <div>
            <strong style="color: var(--text-main);">Suggested Focus</strong>
            <p style="color: var(--text-muted); font-size: 11px;">• Reconnect with high-potential accounts<br>• Follow up on pending proposals</p>
          </div>
        </div>
      </div>

      <div id="copilot-response-target"></div>
    `;
  }

  static async triggerAction(actionType) {
    const target = document.getElementById('copilot-response-target');
    if (!target) return;

    target.innerHTML = `
      <div style="padding: 14px; text-align: center; color: var(--primary); font-size: 12px; font-weight: 600;">
        <svg style="animation: spin 1s linear infinite; display: inline-block; vertical-align: middle; margin-right: 6px;" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        Nova is analyzing database and drafting...
      </div>
    `;

    try {
      const payload = {
        context_page: this.currentPage,
        entity_id: this.currentEntityId || 1,
        prompt_action: actionType,
      };

      const res = await ApiService.novaChat(payload);
      this.displayResponse(res);
    } catch (err) {
      target.innerHTML = `<div style="color: #DC2626; font-size: 12px; padding: 10px;">Error: ${err.message}</div>`;
    }
  }

  static async handleSend() {
    const input = document.getElementById('nova-chat-input');
    const msg = input.value.trim();
    if (!msg) return;

    input.value = '';
    const target = document.getElementById('copilot-response-target');
    if (target) {
      target.innerHTML = `
        <div style="padding: 14px; text-align: center; color: var(--primary); font-size: 12px; font-weight: 600;">
          <svg style="animation: spin 1s linear infinite; display: inline-block; vertical-align: middle; margin-right: 6px;" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
          Nova is reasoning...
        </div>
      `;
    }

    try {
      const payload = {
        context_page: this.currentPage,
        entity_id: this.currentEntityId,
        custom_message: msg,
      };
      const res = await ApiService.novaChat(payload);
      this.displayResponse(res);
    } catch (err) {
      if (target) {
        target.innerHTML = `<div style="color: #DC2626; font-size: 12px; padding: 10px;">Error: ${err.message}</div>`;
      }
    }
  }

  static displayResponse(res) {
    const target = document.getElementById('copilot-response-target');
    if (!target) return;

    const safeContent = res.content.replace(/"/g, '&quot;');

    target.innerHTML = `
      <div class="copilot-response-bubble">
        <div class="copilot-response-title">
          <span>${res.response_title}</span>
          <button class="copilot-copy-btn" onclick="NovaCopilotComponent.copyText('${encodeURIComponent(res.content)}')">Copy</button>
        </div>
        <div class="copilot-response-body">${res.content}</div>
        ${res.suggested_actions && res.suggested_actions.length > 0 ? `
          <div style="display: flex; gap: 6px; flex-wrap: wrap; margin-top: 12px; border-top: 1px solid var(--border-light); padding-top: 10px;">
            ${res.suggested_actions.map(act => `<button class="filter-pill-btn" onclick="Toast.show('${act} triggered', 'info')">${act}</button>`).join('')}
          </div>
        ` : ''}
      </div>
    `;

    target.scrollIntoView({ behavior: 'smooth' });
  }

  static copyText(encodedText) {
    const text = decodeURIComponent(encodedText);
    navigator.clipboard.writeText(text).then(() => {
      Toast.show('Copied to clipboard!', 'success');
    });
  }
}

window.NovaCopilotComponent = NovaCopilotComponent;
