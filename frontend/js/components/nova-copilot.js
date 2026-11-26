// Global Nova AI Copilot right panel.
class NovaCopilotComponent {
  static currentPage = 'mission_control';
  static currentEntityId = null;
  static activeTab = 'assistant';
  static lastContent = '';
  static initialized = false;

  static init() {
    if (NovaCopilotComponent.initialized) return;
    NovaCopilotComponent.initialized = true;

    const input = document.getElementById('nova-chat-input');
    const sendBtn = document.getElementById('nova-send-btn');
    const closeBtn = document.getElementById('nova-close-btn');
    const refreshBtn = document.getElementById('nova-refresh-btn');
    const stream = document.getElementById('copilot-stream');

    if (sendBtn && input) {
      sendBtn.addEventListener('click', () => NovaCopilotComponent.handleSend());
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          NovaCopilotComponent.handleSend();
        }
      });
    }

    if (closeBtn) {
      closeBtn.addEventListener('click', () => {
        const root = document.getElementById('app-root');
        if (root) root.classList.toggle('copilot-collapsed');
      });
    }

    if (refreshBtn) {
      refreshBtn.addEventListener('click', () => {
        NovaCopilotComponent.render();
        Toast.show('Nova context refreshed.', 'info');
      });
    }

    if (stream) {
      stream.addEventListener('click', (event) => {
        const actionButton = event.target.closest('[data-nova-action]');
        if (actionButton) {
          NovaCopilotComponent.triggerAction(actionButton.dataset.novaAction);
        }
      });
    }

    const tabButtons = document.querySelectorAll('.copilot-tab-item');
    tabButtons.forEach((button) => {
      button.addEventListener('click', (event) => {
        tabButtons.forEach((item) => item.classList.remove('active'));
        event.currentTarget.classList.add('active');
        NovaCopilotComponent.activeTab = event.currentTarget.getAttribute('data-tab');
        NovaCopilotComponent.render();
      });
    });
  }

  static hasAccess() {
    return AppState.can('ai.use');
  }

  static setInputEnabled(enabled) {
    const input = document.getElementById('nova-chat-input');
    const sendBtn = document.getElementById('nova-send-btn');
    if (input) {
      input.disabled = !enabled;
      input.placeholder = enabled ? 'Ask Nova anything...' : 'Nova drafting is unavailable for your role';
    }
    if (sendBtn) sendBtn.disabled = !enabled;
    const area = document.getElementById('copilot-input-area');
    if (area) area.classList.toggle('copilot-input-disabled', !enabled);
  }

  static setContext(page, entityId = null) {
    this.currentPage = page;
    this.currentEntityId = entityId;
    this.render();
  }

  static refreshContext() {
    this.render();
  }

  static actionGrid(title, actions) {
    return `
      <div class="copilot-card">
        <div class="copilot-card-title"><span>${escapeHtml(title)}</span></div>
        <div class="copilot-prompt-actions-grid">
          ${actions.map((action) => `
            <button class="copilot-action-btn" type="button" data-nova-action="${escapeHtml(action.key)}">
              <span>${escapeHtml(action.label)}</span>
            </button>
          `).join('')}
        </div>
      </div>
    `;
  }

  static render() {
    const stream = document.getElementById('copilot-stream');
    if (!stream) return;

    if (!this.hasAccess()) {
      this.setInputEnabled(false);
      stream.innerHTML = `
        <div class="copilot-card">
          <div class="copilot-card-title"><span>Read-only access</span></div>
          <p style="font-size: 12px; color: var(--text-muted); line-height: 1.55;">
            Your Viewer role can read CRM records but cannot use Nova drafting.
            Ask a workspace Owner or Admin if you need drafting access.
          </p>
        </div>
      `;
      return;
    }

    this.setInputEnabled(true);

    let body = '';
    if (this.currentPage === 'relationships') {
      body = this.currentEntityId
        ? this.actionGrid('Draft for this decision maker', [
          { key: 'connection_note', label: 'Connection note' },
          { key: 'first_message', label: 'First message' },
          { key: 'follow_up', label: 'Follow-up draft' },
          { key: 'email_draft', label: 'Email draft' },
          { key: 'meeting_agenda', label: 'Meeting agenda' },
          { key: 'proposal_note', label: 'Proposal note' },
        ])
        : `<div class="copilot-card"><p style="font-size: 12px; color: var(--text-muted);">Select a lead to give Nova relationship context.</p></div>`;
    } else if (this.currentPage === 'accounts') {
      body = this.currentEntityId
        ? this.actionGrid('Company intelligence', [
          { key: 'company_intel', label: 'Company intelligence' },
          { key: 'best_services', label: 'Best services to pitch' },
          { key: 'who_to_contact', label: 'Who to contact first' },
          { key: 'hiring_signals', label: 'Hiring signals' },
        ])
        : `<div class="copilot-card"><p style="font-size: 12px; color: var(--text-muted);">Select an account to give Nova company context.</p></div>`;
    } else if (this.currentPage === 'reports') {
      body = this.actionGrid('Workspace performance', [
        { key: 'analysis', label: 'Summarize stored metrics' },
      ]);
    } else {
      body = this.actionGrid('Workspace brief', [
        { key: 'situation', label: 'Review current workspace priorities' },
      ]);
    }

    stream.innerHTML = `
      ${body}
      <div class="copilot-card">
        <div class="copilot-card-title"><span>How Nova works here</span></div>
        <p style="font-size: 11.5px; color: var(--text-muted); line-height: 1.55;">
          Nova drafts from workspace CRM records only. It cannot access LinkedIn, email or calendars,
          and it does not send messages. Treat every draft as unverified text and review it before use.
        </p>
      </div>
      <div id="copilot-response-target"></div>
    `;
  }

  static setLoading(message) {
    const target = document.getElementById('copilot-response-target');
    if (!target) return;
    target.innerHTML = `
      <div class="copilot-response-loading">
        <div class="auth-spinner" style="width: 18px; height: 18px; border-width: 2px; margin-bottom: 0;"></div>
        <span>${escapeHtml(message)}</span>
      </div>
    `;
  }

  static setError(message) {
    const target = document.getElementById('copilot-response-target');
    if (!target) return;
    target.innerHTML = '<div class="copilot-response-error"></div>';
    const box = target.querySelector('.copilot-response-error');
    if (box) box.textContent = message || 'Nova could not complete the request.';
  }

  static async triggerAction(actionType) {
    if (!this.hasAccess()) {
      Toast.show('Nova drafting is unavailable for your role.', 'error');
      return;
    }
    if ((this.currentPage === 'relationships' || this.currentPage === 'accounts') && !this.currentEntityId) {
      Toast.show('Select a record before asking Nova.', 'error');
      return;
    }

    this.setLoading('Nova is drafting from workspace records...');
    try {
      const payload = {
        context_page: this.currentPage,
        prompt_action: actionType,
      };
      if (this.currentEntityId) payload.entity_id = this.currentEntityId;
      const res = await ApiService.novaChat(payload);
      this.displayResponse(res);
    } catch (err) {
      this.setError(err.message);
    }
  }

  static async handleSend() {
    if (!this.hasAccess()) {
      Toast.show('Nova drafting is unavailable for your role.', 'error');
      return;
    }
    const input = document.getElementById('nova-chat-input');
    const msg = input.value.trim();
    if (!msg) return;

    input.value = '';
    this.setLoading('Nova is reviewing the workspace context...');
    try {
      const payload = {
        context_page: this.currentPage,
        custom_message: msg,
      };
      if (this.currentEntityId) payload.entity_id = this.currentEntityId;
      const res = await ApiService.novaChat(payload);
      this.displayResponse(res);
    } catch (err) {
      this.setError(err.message);
    }
  }

  static displayResponse(res) {
    const target = document.getElementById('copilot-response-target');
    if (!target) return;
    this.lastContent = res.content || '';

    target.innerHTML = `
      <div class="copilot-response-bubble">
        <div class="copilot-response-title">
          <span class="copilot-response-heading"></span>
          <button class="copilot-copy-btn" type="button" onclick="NovaCopilotComponent.copyLast()">Copy</button>
        </div>
        <div class="copilot-response-body"></div>
        <div class="copilot-disclaimer">
          Draft only. Review all names, claims and figures before using. No message is sent by this app.
        </div>
        ${res.suggested_actions && res.suggested_actions.length > 0 ? `
          <div class="copilot-suggestions">
            ${res.suggested_actions.map((action) => `
              <button class="filter-pill-btn" type="button" disabled title="External actions are not automated. Copy the draft and act manually.">${escapeHtml(action)}</button>
            `).join('')}
          </div>
        ` : ''}
      </div>
    `;

    const heading = target.querySelector('.copilot-response-heading');
    if (heading) heading.textContent = res.response_title || 'Nova draft';
    const body = target.querySelector('.copilot-response-body');
    if (body) body.textContent = this.lastContent;

    target.scrollIntoView({ behavior: 'smooth' });
  }

  static copyLast() {
    if (!this.lastContent) return;
    navigator.clipboard.writeText(this.lastContent)
      .then(() => Toast.show('Copied to clipboard.', 'success'))
      .catch(() => Toast.show('Unable to copy. Select the text manually.', 'error'));
  }
}

window.NovaCopilotComponent = NovaCopilotComponent;
