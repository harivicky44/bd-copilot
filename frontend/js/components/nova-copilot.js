// Global Nova AI Copilot right panel.
class NovaCopilotComponent {
  static currentPage = 'mission_control';
  static currentEntityId = null;
  static activeTab = 'assistant';
  static lastContent = '';
  static initialized = false;
  static mode = 'template';
  static providerState = null;
  static providerKey = 'gemini';
  static modelId = null;
  static sourceText = '';
  static isGenerating = false;
  static activeStreamController = null;
  static streamBody = null;
  static streamMeta = null;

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
    const usable = Boolean(enabled) && !this.isGenerating;
    const input = document.getElementById('nova-chat-input');
    const sendBtn = document.getElementById('nova-send-btn');
    if (input) {
      input.disabled = !usable;
      input.placeholder = usable ? 'Ask Nova anything...' : 'Nova drafting is unavailable for your role';
    }
    if (sendBtn) sendBtn.disabled = !usable;
    const area = document.getElementById('copilot-input-area');
    if (area) area.classList.toggle('copilot-input-disabled', !usable);
  }

  static setContext(page, entityId = null) {
    if (this.isGenerating) this.cancelGeneration();
    this.currentPage = page;
    this.currentEntityId = entityId;
    this.render();
  }

  static refreshContext() {
    this.render();
  }

  static modeControls() {
    const gemini = this.geminiProvider();
    const available = Boolean(gemini && gemini.enabled && (gemini.allowed_models || []).length);
    const modelOptions = (gemini?.allowed_models || []).map((modelId) => {
      const descriptor = (gemini.available_models || []).find((model) => model.model_id === modelId);
      const label = descriptor ? descriptor.display_name : modelId;
      return `<option value="${escapeHtml(modelId)}" ${this.modelId === modelId ? 'selected' : ''}>${escapeHtml(label)}${descriptor?.is_preview ? ' (preview)' : ''}</option>`;
    }).join('');
    return `
      <div class="copilot-card">
        <div class="copilot-card-title"><span>Draft mode</span></div>
        <div class="form-group" style="margin: 0 0 8px 0;">
          <select id="nova-mode-select" class="form-select" onchange="NovaCopilotComponent.changeMode(this.value)">
            <option value="template" ${this.mode === 'template' ? 'selected' : ''}>Template (local, CRM-aware)</option>
            <option id="nova-mode-gemini-option" value="gemini" ${this.mode === 'gemini' ? 'selected' : ''} ${available ? '' : 'disabled'}>
              Gemini (external, explicit text only)${available ? '' : ' — configure in Settings'}
            </option>
          </select>
        </div>
        <div id="nova-mode-note" style="font-size: 10px; color: var(--text-muted); line-height: 1.5;">${escapeHtml(this.modeNote())}</div>
        <div id="nova-gemini-controls" style="display: ${this.mode === 'gemini' ? 'block' : 'none'}; margin-top: 9px;">
          <div class="form-group" style="margin: 0 0 7px 0;">
            <label class="form-label" for="nova-model-select">Approved model</label>
            <select id="nova-model-select" class="form-select" onchange="NovaCopilotComponent.changeModel(this.value)">
              ${modelOptions || '<option value="">No approved model</option>'}
            </select>
          </div>
          <div class="form-group" style="margin: 0;">
            <label class="form-label" for="nova-source-text">Source text (optional unless requesting a record summary)</label>
            <textarea id="nova-source-text" class="form-input" rows="4" placeholder="Paste synthetic or manually entered notes. Nova will not read CRM records in Gemini mode." oninput="NovaCopilotComponent.updateSourceText(this.value)">${escapeHtml(this.sourceText)}</textarea>
          </div>
          <p style="font-size: 9.5px; color: #92400E; line-height: 1.45; margin-top: 6px;">
            Gemini mode sends only the text in this panel. Google's free tier may use content to improve its products; do not paste confidential client CRM content unless your workspace has approved the paid-tier data policy.
          </p>
        </div>
      </div>
    `;
  }

  static geminiProvider() {
    return (this.providerState?.providers || []).find((provider) => provider.provider_key === 'gemini') || null;
  }

  static modeNote() {
    if (this.mode === 'template') {
      return 'Template mode uses local deterministic drafts from workspace CRM records. It makes no external AI request.';
    }
    const provider = this.geminiProvider();
    if (!provider) return 'Checking Gemini availability...';
    if (!provider.configured) return 'Gemini is not configured. Ask a workspace Owner or Admin to configure it.';
    if (!provider.enabled) return 'Gemini is disabled for this workspace.';
    if (!(provider.allowed_models || []).length) return 'No Gemini model is enabled for this workspace.';
    const status = String(provider.status || 'configured').replace(/_/g, ' ');
    return `Gemini is ${status}. Only the text in this panel is sent.`;
  }

  static async loadProviderOptions() {
    if (!this.hasAccess()) return;
    try {
      const state = await ApiService.getAIProviders();
      this.providerState = state;
      const gemini = this.geminiProvider();
      if (gemini && (gemini.allowed_models || []).length) {
        if (!gemini.allowed_models.includes(this.modelId)) {
          this.modelId = gemini.allowed_models[0];
        }
      } else {
        this.modelId = null;
        if (this.mode === 'gemini') this.mode = 'template';
      }
      this.updateModeControls();
    } catch (error) {
      this.providerState = null;
      if (this.mode === 'gemini') this.mode = 'template';
      this.updateModeControls();
    }
  }

  static updateModeControls() {
    const select = document.getElementById('nova-mode-select');
    const option = document.getElementById('nova-mode-gemini-option');
    const controls = document.getElementById('nova-gemini-controls');
    const note = document.getElementById('nova-mode-note');
    const modelSelect = document.getElementById('nova-model-select');
    const gemini = this.geminiProvider();
    const available = Boolean(
      gemini && gemini.enabled && (gemini.allowed_models || []).length
    );
    if (select) select.value = this.mode;
    if (option) {
      option.disabled = !available;
      option.textContent = `Gemini (external, explicit text only)${available ? '' : ' — configure in Settings'}`;
    }
    if (controls) controls.style.display = this.mode === 'gemini' ? 'block' : 'none';
    if (note) note.textContent = this.modeNote();
    if (modelSelect && gemini) {
      const options = (gemini.allowed_models || []).map((modelId) => {
        const descriptor = (gemini.available_models || []).find((model) => model.model_id === modelId);
        const label = descriptor ? descriptor.display_name : modelId;
        return `<option value="${escapeHtml(modelId)}" ${this.modelId === modelId ? 'selected' : ''}>${escapeHtml(label)}${descriptor?.is_preview ? ' (preview)' : ''}</option>`;
      });
      modelSelect.innerHTML = options.length
        ? options.join('')
        : '<option value="">No approved model</option>';
    }
  }

  static changeMode(value) {
    if (value === 'gemini') {
      const provider = this.geminiProvider();
      if (!provider || !provider.enabled || !(provider.allowed_models || []).length) {
        Toast.show('Gemini is not enabled for this workspace. Configure it in Settings.', 'error');
        this.mode = 'template';
        this.updateModeControls();
        return;
      }
      this.mode = 'gemini';
      if (!this.modelId || !provider.allowed_models.includes(this.modelId)) {
        this.modelId = provider.allowed_models[0];
      }
    } else {
      this.mode = 'template';
    }
    this.updateModeControls();
  }

  static changeModel(modelId) {
    this.modelId = modelId;
  }

  static updateSourceText(value) {
    this.sourceText = value || '';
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
      ${this.modeControls()}
      ${body}
      <div class="copilot-card">
        <div class="copilot-card-title"><span>How Nova works here</span></div>
        <p style="font-size: 11.5px; color: var(--text-muted); line-height: 1.55;">
          Template mode uses local deterministic drafts from workspace CRM records. Gemini mode sends
          only the text you explicitly paste into the source box and does not read CRM records. Nova
          cannot access LinkedIn, email or calendars, and it never sends messages. Treat every draft as
          unverified text and review it before use.
        </p>
      </div>
      <div id="copilot-response-target"></div>
    `;
    this.loadProviderOptions();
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

  static providerReady(requireSource = false) {
    const provider = this.geminiProvider();
    if (!provider || !provider.enabled) {
      Toast.show('Gemini is not enabled for this workspace.', 'error');
      return false;
    }
    if (!this.modelId || !(provider.allowed_models || []).includes(this.modelId)) {
      Toast.show('Select an approved Gemini model.', 'error');
      return false;
    }
    if (requireSource && !(this.sourceText || '').trim()) {
      Toast.show('Paste source text for Gemini mode. CRM records are not read automatically.', 'error');
      return false;
    }
    return true;
  }

  static providerPayload(extra = {}) {
    const payload = {
      context_page: this.currentPage,
      mode: 'provider',
      provider: this.providerKey,
      model: this.modelId,
      ...extra,
    };
    if ((this.sourceText || '').trim()) payload.source_text = this.sourceText.trim();
    return payload;
  }

  static async triggerAction(actionType) {
    if (!this.hasAccess()) {
      Toast.show('Nova drafting is unavailable for your role.', 'error');
      return;
    }
    if (this.isGenerating) return;
    if ((this.currentPage === 'relationships' || this.currentPage === 'accounts') && !this.currentEntityId && this.mode !== 'gemini') {
      Toast.show('Select a record before asking Nova.', 'error');
      return;
    }

    if (this.mode === 'gemini') {
      if (!this.providerReady(true)) return;
      const title = actionType.replace(/_/g, ' ');
      await this.startStream(
        this.providerPayload({ prompt_action: actionType }),
        `Nova ${title} draft`,
      );
      return;
    }

    this.setLoading('Nova is drafting from workspace records...');
    try {
      const payload = {
        context_page: this.currentPage,
        mode: 'template',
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
    if (this.isGenerating) return;
    const input = document.getElementById('nova-chat-input');
    const msg = input.value.trim();
    if (!msg) return;

    if (this.mode === 'gemini') {
      if (!this.providerReady(false)) return;
      input.value = '';
      await this.startStream(
        this.providerPayload({ custom_message: msg }),
        'Nova Gemini draft',
      );
      return;
    }

    input.value = '';
    this.setLoading('Nova is reviewing the workspace context...');
    try {
      const payload = {
        context_page: this.currentPage,
        mode: 'template',
        custom_message: msg,
      };
      if (this.currentEntityId) payload.entity_id = this.currentEntityId;
      const res = await ApiService.novaChat(payload);
      this.displayResponse(res);
    } catch (err) {
      this.setError(err.message);
    }
  }

  static prepareStreamTarget(title) {
    const target = document.getElementById('copilot-response-target');
    if (!target) return;
    this.lastContent = '';
    this.streamBody = null;
    this.streamMeta = { completed: false, failed: false };
    target.innerHTML = `
      <div class="copilot-response-bubble">
        <div class="copilot-response-title">
          <span class="copilot-response-heading"></span>
          <button class="copilot-copy-btn" type="button" onclick="NovaCopilotComponent.copyLast()">Copy</button>
        </div>
        <div class="copilot-response-body"></div>
        <div id="nova-stream-warning" style="display: none; font-size: 10px; color: #92400E; margin-top: 8px;"></div>
        <div id="nova-stream-error" style="display: none; font-size: 11px; color: #DC2626; margin-top: 8px;"></div>
        <div style="display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-top: 9px;">
          <span class="copilot-disclaimer" style="margin: 0;">Draft only. Review all names, claims and figures before using. No message is sent by this app.</span>
          <button id="nova-cancel-stream" class="btn btn-sm btn-secondary" type="button" onclick="NovaCopilotComponent.cancelGeneration()">Cancel</button>
        </div>
      </div>
    `;
    const heading = target.querySelector('.copilot-response-heading');
    if (heading) heading.textContent = title || 'Nova Gemini draft';
    this.streamBody = target.querySelector('.copilot-response-body');
    target.scrollIntoView({ behavior: 'smooth' });
  }

  static async startStream(payload, title) {
    if (this.isGenerating) return;
    this.isGenerating = true;
    this.setInputEnabled(true);
    this.prepareStreamTarget(title);
    this.activeStreamController = new AbortController();
    const controller = this.activeStreamController;
    try {
      await ApiService.novaStream(
        payload,
        (event) => this.handleStreamEvent(event),
        { signal: controller.signal },
      );
      if (!this.streamMeta?.completed && !this.streamMeta?.failed) {
        this.setStreamError('Nova streaming ended unexpectedly.');
      }
    } catch (error) {
      if (error.name === 'AbortError') {
        this.appendStreamText('\n\n[Generation cancelled]');
        this.setStreamWarning('Generation cancelled. No further provider output will be shown.');
      } else {
        this.setStreamError(error.message || 'Gemini generation failed.');
      }
    } finally {
      this.isGenerating = false;
      this.activeStreamController = null;
      this.setInputEnabled(true);
      const cancel = document.getElementById('nova-cancel-stream');
      if (cancel) cancel.disabled = true;
    }
  }

  static handleStreamEvent(event) {
    if (!this.streamBody) return;
    if (event.type === 'delta') {
      this.appendStreamText(event.delta || '');
    } else if (event.type === 'error') {
      this.streamMeta = { ...(this.streamMeta || {}), failed: true };
      this.setStreamError(event.error?.message || 'Gemini refused or failed the request.');
    } else if (event.type === 'done') {
      this.streamMeta = { ...(this.streamMeta || {}), completed: true };
      if (event.usage_recorded === false) {
        this.setStreamWarning(
          'The response was generated, but usage could not be recorded for this workspace.',
        );
      }
      const cancel = document.getElementById('nova-cancel-stream');
      if (cancel) cancel.disabled = true;
    } else if (event.type === 'usage' && event.usage) {
      this.streamMeta = { ...(this.streamMeta || {}), usage: event.usage };
    }
  }

  static appendStreamText(text) {
    if (!text) return;
    this.lastContent += text;
    if (this.streamBody) this.streamBody.textContent = this.lastContent;
    const target = document.getElementById('copilot-response-target');
    if (target) target.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }

  static setStreamError(message) {
    const box = document.getElementById('nova-stream-error');
    if (box) {
      box.textContent = message || 'Gemini generation failed.';
      box.style.display = 'block';
    }
  }

  static setStreamWarning(message) {
    const box = document.getElementById('nova-stream-warning');
    if (box) {
      box.textContent = message || '';
      box.style.display = message ? 'block' : 'none';
    }
  }

  static cancelGeneration() {
    if (this.activeStreamController) {
      this.activeStreamController.abort();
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
