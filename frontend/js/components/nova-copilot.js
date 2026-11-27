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
  static crmContextEnabled = false;
  static crmPreview = null;
  static crmFingerprint = null;
  static crmContextScope = 'workspace';
  static crmIncludeFreeText = false;
  static crmRedactSensitive = true;
  static crmUnredactedConfirmed = false;
  static crmLoading = false;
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
    if (this.currentPage !== page || this.currentEntityId !== entityId) {
      this.resetCrmContext();
    }
    this.currentPage = page;
    this.currentEntityId = entityId;
    this.render();
  }

  static resetCrmContext() {
    this.crmContextEnabled = false;
    this.crmPreview = null;
    this.crmFingerprint = null;
    this.crmContextScope = 'workspace';
    this.crmIncludeFreeText = false;
    this.crmRedactSensitive = true;
    this.crmUnredactedConfirmed = false;
  }

  static resetForWorkspaceChange() {
    if (this.isGenerating) this.cancelGeneration();
    this.resetCrmContext();
    this.mode = 'template';
    this.providerState = null;
    this.providerKey = 'gemini';
    this.modelId = null;
    this.sourceText = '';
    this.currentEntityId = null;
    this.lastContent = '';
    const target = document.getElementById('copilot-response-target');
    if (target) target.innerHTML = '';
  }

  static refreshContext() {
    this.render();
  }

  static modeControls() {
    const providerOptions = this.providerKeys().map((key) => {
      const available = this.providerAvailable(key);
      const label = this.providerLabel(key);
      return `<option id="nova-mode-${key}-option" value="${key}" ${this.mode === key ? 'selected' : ''} ${available ? '' : 'disabled'}>
        ${escapeHtml(label)} (external, CRM context optional)${available ? '' : ' — configure in Settings'}
      </option>`;
    }).join('');
    const provider = this.selectedProvider();
    const modelOptions = (provider?.allowed_models || []).map((modelId) => {
      const descriptor = (provider.available_models || []).find((model) => model.model_id === modelId);
      const label = descriptor ? descriptor.display_name : modelId;
      return `<option value="${escapeHtml(modelId)}" ${this.modelId === modelId ? 'selected' : ''}>${escapeHtml(label)}${descriptor?.is_preview ? ' (preview)' : ''}</option>`;
    }).join('');
    return `
      <div class="copilot-card">
        <div class="copilot-card-title"><span>Draft mode</span></div>
        <div class="form-group" style="margin: 0 0 8px 0;">
          <select id="nova-mode-select" class="form-select" onchange="NovaCopilotComponent.changeMode(this.value)">
            <option value="template" ${this.mode === 'template' ? 'selected' : ''}>Template (local, CRM-aware)</option>
            ${providerOptions}
          </select>
        </div>
        <div id="nova-mode-note" style="font-size: 10px; color: var(--text-muted); line-height: 1.5;">${escapeHtml(this.modeNote())}</div>
        <div id="nova-provider-controls" style="display: ${this.mode === 'template' ? 'none' : 'block'}; margin-top: 9px;">
          <div class="form-group" style="margin: 0 0 7px 0;">
            <label class="form-label" for="nova-model-select">Approved model</label>
            <select id="nova-model-select" class="form-select" onchange="NovaCopilotComponent.changeModel(this.value)">
              ${modelOptions || '<option value="">No approved model</option>'}
            </select>
          </div>
          <div class="form-group" style="margin: 0;">
            <label class="form-label" for="nova-source-text">Source text (optional unless requesting a record summary)</label>
            <textarea id="nova-source-text" class="form-input" rows="4" placeholder="Paste explicit text, or preview and approve CRM context below. Provider mode does not read CRM records without that approval." oninput="NovaCopilotComponent.updateSourceText(this.value)">${escapeHtml(this.sourceText)}</textarea>
          </div>
          <p id="nova-provider-privacy-note" style="font-size: 9.5px; color: #92400E; line-height: 1.45; margin-top: 6px;">${escapeHtml(this.providerPrivacyNote())}</p>
          <div id="nova-budget-note" style="font-size: 9.5px; color: var(--text-muted); line-height: 1.45; margin-top: 5px;">${escapeHtml(this.budgetNote())}</div>
          <div id="nova-crm-context-panel">${this.crmContextPanel()}</div>
        </div>
      </div>
    `;
  }

  static providerKeys() {
    return ['gemini', 'openai', 'anthropic'];
  }

  static providerByKey(providerKey) {
    return (this.providerState?.providers || []).find((provider) => provider.provider_key === providerKey) || null;
  }

  static providerLabel(providerKey) {
    if (providerKey === 'anthropic') return 'Claude';
    const provider = this.providerByKey(providerKey);
    return provider ? provider.display_name : providerKey;
  }

  static selectedProvider() {
    if (this.mode === 'template') return null;
    return this.providerByKey(this.mode);
  }

  static providerAvailable(providerKey) {
    const provider = this.providerByKey(providerKey);
    return Boolean(
      provider
      && provider.enabled
      && provider.generation_available !== false
      && (provider.allowed_models || []).length
    );
  }

  static modeNote() {
    if (this.mode === 'template') {
      return 'Template mode uses local deterministic drafts from workspace CRM records. It makes no external AI request.';
    }
    const provider = this.selectedProvider();
    if (!provider) return `Checking ${this.mode} availability...`;
    if (!provider.configured) return `${provider.display_name} is not configured. Ask a workspace Owner or Admin to configure it.`;
    if (!provider.enabled) return `${provider.display_name} is disabled for this workspace.`;
    if (!(provider.allowed_models || []).length) return `No ${provider.display_name} model is enabled for this workspace.`;
    if (provider.generation_available === false) return `${provider.display_name} generation is not implemented.`;
    const status = String(provider.status || 'configured').replace(/_/g, ' ');
    const crm = provider.crm_context || {};
    const contextReady = crm.effective && (crm.approved_models || []).includes(this.modelId);
    return `${provider.display_name} is ${status}. ${contextReady ? 'CRM context is approved for this model and requires a fresh preview.' : 'Explicit text only; CRM context is not approved for this model.'}`;
  }

  static budgetNote() {
    const budget = this.providerState?.budget || {};
    const policy = this.providerState?.spending_policy || {};
    if (!policy.enforced) return 'Workspace AI spending limits are not enforced for this provider yet.';
    const remaining = budget.remaining_estimated_usd;
    const used = budget.used_estimated_usd;
    const limit = budget.monthly_limit_usd;
    if (limit === null || limit === undefined) {
      return 'A non-spending AI budget is enforced. Provider requests may still be blocked by request or token limits.';
    }
    return `Workspace AI budget: $${Number(used || 0).toFixed(4)} of $${Number(limit).toFixed(2)} estimated this month; $${Number(remaining || 0).toFixed(4)} remaining.`;
  }

  static providerPrivacyNote() {    if (this.mode === 'openai') {
      return 'OpenAI mode sends only the text in this panel unless CRM context is separately approved and previewed. API content is not used for training by default, but abuse-monitoring logs may be retained for up to 30 days. store=false avoids application-state storage but is not a zero-retention guarantee.';
    }
    if (this.mode === 'anthropic') {
      return 'Claude mode sends only the text in this panel unless CRM context is separately approved and previewed. Anthropic retention depends on your organisation agreement and must not be assumed to be zero; Claude Fable 5.2 requires 30-day retention under current policy.';
    }
    if (this.mode === 'gemini') {
      return "Gemini mode sends only the text in this panel unless CRM context is separately approved and previewed. Google's free tier may use content to improve its products; do not send confidential CRM content unless the workspace has approved a paid-tier data policy.";
    }
    return 'Provider mode sends only the explicit text in this panel unless CRM context is separately approved and previewed.';
  }

  static contextRecordType() {
    return {
      relationships: 'lead',
      accounts: 'company',
      opportunities: 'opportunity',
      tasks: 'task',
    }[this.currentPage] || null;
  }

  static contextScope() {
    return this.currentEntityId && this.contextRecordType() ? 'selected' : 'workspace';
  }

  static crmContextPanel() {
    if (this.mode === 'template') return '';
    const provider = this.selectedProvider();
    if (!provider) return '';
    const policy = provider.crm_context || {};
    if (!policy.effective) {
      return `<div style="margin-top: 8px; padding: 8px; background: #F8FAFC; border-radius: 6px; font-size: 9.5px; color: var(--text-muted); line-height: 1.45;">
        <strong>CRM context unavailable.</strong> ${escapeHtml(policy.blocked_reason || 'An Owner or Admin must approve this provider/model for CRM context.')}
      </div>`;
    }
    if (!(policy.approved_models || []).includes(this.modelId)) {
      return `<div style="margin-top: 8px; padding: 8px; background: #F8FAFC; border-radius: 6px; font-size: 9.5px; color: var(--text-muted); line-height: 1.45;">
        <strong>CRM context unavailable for this model.</strong> An Owner or Admin must approve ${escapeHtml(this.modelId || 'the selected model')} for CRM context.
      </div>`;
    }
    const scope = this.contextScope();
    const scopeLabel = scope === 'selected'
      ? `${this.contextRecordType()} #${this.currentEntityId}`
      : 'bounded workspace summary';
    const preview = this.crmPreview;
    const sourceRows = preview
      ? preview.sources.slice(0, 20).map((source) => `
        <li style="font-size: 9.5px; margin-bottom: 3px;">
          ${escapeHtml(source.label)} <span style="color: var(--text-subtle);">(${escapeHtml(source.record_type)} #${escapeHtml(String(source.record_id))})</span>
        </li>`).join('')
      : '';
    const redactionRows = preview && (preview.redactions || []).length
      ? preview.redactions.slice(0, 20).map((item) => `
        <li style="font-size: 9.5px; margin-bottom: 2px;">
          ${escapeHtml(item.category)} in ${escapeHtml(item.record_type)} #${escapeHtml(String(item.record_id || ''))} (${escapeHtml(item.field)}) x${Number(item.count || 1)}
        </li>`).join('')
      : '';
    const freeTextExcluded = preview && (preview.free_text_excluded_fields || []).length
      ? `<div style="margin-top: 4px; color: #92400E;">Free-text fields excluded by default: ${escapeHtml(preview.free_text_excluded_fields.slice(0, 10).join(', '))}${preview.free_text_excluded_fields.length > 10 ? '...' : ''}</div>`
      : '';
    return `<div style="margin-top: 8px; padding: 9px; background: #F0FDF4; border: 1px solid #BBF7D0; border-radius: 6px;">
      <div style="font-size: 10px; font-weight: 700; color: #166534;">CRM context available for this provider/model</div>
      <div style="font-size: 9.5px; color: #166534; margin-top: 2px;">Scope: ${escapeHtml(scopeLabel)}. Structured email, phone, LinkedIn URL and internal metadata fields are excluded.</div>
      <label style="display: flex; gap: 6px; align-items: flex-start; font-size: 9.5px; color: #166534; margin-top: 7px;">
        <input id="nova-crm-free-text" type="checkbox" ${this.crmIncludeFreeText ? 'checked' : ''} onchange="NovaCopilotComponent.setCrmFreeText(this.checked)" />
        Include free-text notes and descriptions (off by default).
      </label>
      <label style="display: flex; gap: 6px; align-items: flex-start; font-size: 9.5px; color: #166534; margin-top: 5px;">
        <input id="nova-crm-redact" type="checkbox" ${this.crmRedactSensitive ? 'checked' : ''} onchange="NovaCopilotComponent.setCrmRedaction(this.checked)" />
        Redact detected email addresses, phone numbers and LinkedIn profile URLs.
      </label>
      <div style="display: flex; gap: 7px; flex-wrap: wrap; margin-top: 7px;">
        <button class="btn btn-sm btn-secondary" type="button" onclick="NovaCopilotComponent.previewCRMContext()" ${this.crmLoading ? 'disabled' : ''}>${this.crmLoading ? 'Loading preview...' : 'Preview CRM context'}</button>
        ${this.crmContextEnabled ? `<button class="btn btn-sm btn-secondary" type="button" onclick="NovaCopilotComponent.disableCRMContext()">Remove context</button>` : ''}
      </div>
      ${preview ? `<div style="margin-top: 7px; font-size: 9.5px; color: #166534;">
        <strong>${Number(preview.record_count || 0)} record(s)</strong> · ${Number(preview.estimated_chars || 0).toLocaleString()} characters · policy ${escapeHtml(preview.policy_version)}
        <div>Free text: <strong>${preview.free_text_included ? 'included' : 'excluded'}</strong> · Redaction: <strong>${preview.redaction_enabled ? 'on' : 'off'}</strong> · Redactions: <strong>${Number(preview.redacted_count || 0)}</strong></div>
        <ul style="margin: 4px 0 0 14px; padding: 0;">${sourceRows}</ul>
        ${redactionRows ? `<div style="margin-top: 4px; color: #92400E;">Sensitive-pattern detections:</div><ul style="margin: 3px 0 0 14px; padding: 0; color: #92400E;">${redactionRows}</ul>` : ''}
        ${freeTextExcluded}
        ${preview.records?.length ? `<details style="margin-top: 5px;"><summary style="font-size: 9.5px; cursor: pointer;">Inspect minimized fields to be sent</summary><pre style="font-size: 8.5px; white-space: pre-wrap; max-height: 180px; overflow: auto; background: #FFFFFF; border: 1px solid #BBF7D0; padding: 6px; border-radius: 4px;">${escapeHtml(JSON.stringify(preview.records, null, 2))}</pre></details>` : ''}
        ${preview.sensitive_fields_excluded?.length ? `<div style="margin-top: 4px; color: #92400E;">Excluded: ${escapeHtml(preview.sensitive_fields_excluded.join(', '))}</div>` : ''}
        ${preview.unredacted_confirmation_required ? `<label style="display: flex; gap: 6px; align-items: flex-start; font-size: 9.5px; color: #B91C1C; margin-top: 6px; padding: 6px; background: #FEF2F2; border-radius: 4px;">
          <input id="nova-crm-unredacted" type="checkbox" ${this.crmUnredactedConfirmed ? 'checked' : ''} onchange="NovaCopilotComponent.setCrmUnredactedConfirmed(this.checked)" />
          I reviewed these detections and explicitly approve sending this context unredacted.
        </label>` : ''}
        ${this.crmContextEnabled && this.crmFingerprint === preview.fingerprint
          ? '<div style="margin-top: 4px; font-weight: 700;">Context approved for the next send.</div>'
          : `<button class="btn btn-sm btn-primary" style="margin-top: 6px;" type="button" onclick="NovaCopilotComponent.useCRMContext()">Use this context</button>`}
      </div>` : ''}
    </div>`;
  }

  static setCrmFreeText(value) {
    this.crmIncludeFreeText = Boolean(value);
    this.crmPreview = null;
    this.crmFingerprint = null;
    this.crmContextEnabled = false;
    this.crmUnredactedConfirmed = false;
    this.updateModeControls();
  }

  static setCrmRedaction(value) {
    this.crmRedactSensitive = Boolean(value);
    this.crmPreview = null;
    this.crmFingerprint = null;
    this.crmContextEnabled = false;
    this.crmUnredactedConfirmed = false;
    this.updateModeControls();
  }

  static setCrmUnredactedConfirmed(value) {
    this.crmUnredactedConfirmed = Boolean(value);
  }

  static async previewCRMContext() {
    if (!this.providerReady(false)) return;
    this.crmLoading = true;
    this.updateModeControls();
    const recordType = this.contextRecordType();
    const scope = this.contextScope();
    try {
      const response = await ApiService.previewAIContext({
        provider: this.providerKey,
        model: this.modelId,
        context_page: this.currentPage,
        entity_id: this.currentEntityId || null,
        context_scope: scope,
        record_type: recordType,
        context_categories: [],
        include_free_text: this.crmIncludeFreeText,
        redact_sensitive: this.crmRedactSensitive,
      });
      this.crmPreview = response.context;
      this.crmFingerprint = null;
      this.crmContextEnabled = false;
      this.crmUnredactedConfirmed = false;
      this.updateModeControls();
    } catch (error) {
      Toast.show(error.message || 'Unable to preview CRM context.', 'error');
    } finally {
      this.crmLoading = false;
      this.updateModeControls();
    }
  }

  static useCRMContext() {
    if (!this.crmPreview || !this.crmPreview.fingerprint) {
      Toast.show('Preview the current CRM context before using it.', 'error');
      return;
    }
    if (this.crmPreview.unredacted_confirmation_required && !this.crmUnredactedConfirmed) {
      Toast.show('Review and confirm the unredacted sensitive content before using it.', 'error');
      return;
    }
    this.crmFingerprint = this.crmPreview.fingerprint;
    this.crmContextEnabled = true;
    this.updateModeControls();
    Toast.show('CRM context approved for the next request.', 'success');
  }

  static disableCRMContext() {
    this.crmContextEnabled = false;
    this.crmFingerprint = null;
    this.crmUnredactedConfirmed = false;
    this.updateModeControls();
  }

  static async loadProviderOptions() {
    if (!this.hasAccess()) return;
    try {
      const state = await ApiService.getAIProviders();
      this.providerState = state;
      if (this.mode !== 'template' && !this.providerAvailable(this.mode)) {
        this.mode = 'template';
      }
      if (this.mode === 'template') {
        this.modelId = null;
        this.resetCrmContext();
      } else {
        const provider = this.selectedProvider();
        if (!provider?.allowed_models?.includes(this.modelId)) {
          this.modelId = provider?.allowed_models?.[0] || null;
          this.resetCrmContext();
        }
        this.providerKey = this.mode;
        const policy = provider?.crm_context || {};
        const modelApproved = (policy.approved_models || []).includes(this.modelId);
        if (!policy.effective || !modelApproved) {
          this.crmPreview = null;
          this.crmContextEnabled = false;
          this.crmFingerprint = null;
        }
      }
      this.updateModeControls();
    } catch (error) {
      this.providerState = null;
      this.mode = 'template';
      this.modelId = null;
      this.resetCrmContext();
      this.updateModeControls();
    }
  }

  static updateModeControls() {
    const select = document.getElementById('nova-mode-select');
    const controls = document.getElementById('nova-provider-controls');
    const note = document.getElementById('nova-mode-note');
    const privacyNote = document.getElementById('nova-provider-privacy-note');
    const modelSelect = document.getElementById('nova-model-select');
    this.providerKeys().forEach((key) => {
      const option = document.getElementById(`nova-mode-${key}-option`);
      if (!option) return;
      const available = this.providerAvailable(key);
      const label = this.providerLabel(key);
      option.disabled = !available;
      option.textContent = `${label} (external, CRM context optional)${available ? '' : ' — configure in Settings'}`;
    });
    if (select) select.value = this.mode;
    if (controls) controls.style.display = this.mode === 'template' ? 'none' : 'block';
    if (note) note.textContent = this.modeNote();
    if (privacyNote) privacyNote.textContent = this.providerPrivacyNote();
    const budgetNote = document.getElementById('nova-budget-note');
    if (budgetNote) budgetNote.textContent = this.budgetNote();
    const crmPanel = document.getElementById('nova-crm-context-panel');
    if (crmPanel) crmPanel.innerHTML = this.crmContextPanel();
    const provider = this.selectedProvider();
    if (modelSelect) {
      const options = (provider?.allowed_models || []).map((modelId) => {
        const descriptor = (provider.available_models || []).find((model) => model.model_id === modelId);
        const label = descriptor ? descriptor.display_name : modelId;
        return `<option value="${escapeHtml(modelId)}" ${this.modelId === modelId ? 'selected' : ''}>${escapeHtml(label)}${descriptor?.is_preview ? ' (preview)' : ''}</option>`;
      });
      modelSelect.innerHTML = options.length
        ? options.join('')
        : '<option value="">No approved model</option>';
    }
  }

  static changeMode(value) {
    if (value === 'template') {
      this.mode = 'template';
      this.providerKey = 'gemini';
      this.modelId = null;
      this.updateModeControls();
      return;
    }
    if (!this.providerKeys().includes(value)) {
      this.mode = 'template';
      this.modelId = null;
      this.updateModeControls();
      return;
    }
    const provider = this.providerByKey(value);
    if (!this.providerAvailable(value)) {
      Toast.show(`${this.providerLabel(value)} is not enabled for this workspace. Configure it in Settings.`, 'error');
      this.mode = 'template';
      this.modelId = null;
      this.updateModeControls();
      return;
    }
    this.mode = value;
    this.providerKey = value;
    this.resetCrmContext();
    if (!this.modelId || !(provider.allowed_models || []).includes(this.modelId)) {
      this.modelId = provider.allowed_models[0];
    }
    this.updateModeControls();
  }

  static changeModel(modelId) {
    this.modelId = modelId;
    this.resetCrmContext();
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
    } else if (this.currentPage === 'opportunities') {
      body = this.currentEntityId
        ? this.actionGrid('Opportunity intelligence', [
          { key: 'analysis', label: 'Explain this opportunity' },
          { key: 'meeting_agenda', label: 'Prepare a meeting brief' },
          { key: 'follow_up', label: 'Suggest the next follow-up' },
        ])
        : `<div class="copilot-card"><p style="font-size: 12px; color: var(--text-muted);">Open an opportunity to offer it as CRM context.</p></div>`;
    } else if (this.currentPage === 'tasks') {
      body = this.actionGrid('Task assistance', [
        { key: 'situation', label: 'Prioritize pending work' },
        { key: 'analysis', label: 'Explain task relationships' },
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
          Template mode uses local deterministic drafts from workspace CRM records. Gemini, OpenAI and Claude
          provider modes send explicit text by default. CRM records are sent only after an Owner/Admin policy
          approval and a per-request preview. Nova is read-only: it never sends messages or changes CRM records.
          Treat every draft and source note as unverified text and review it before use.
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
    const provider = this.selectedProvider();
    if (!provider || !provider.enabled) {
      Toast.show('The selected AI provider is not enabled for this workspace.', 'error');
      return false;
    }
    if (provider.generation_available === false) {
      Toast.show(`${provider.display_name} generation is not implemented.`, 'error');
      return false;
    }
    if (!this.modelId || !(provider.allowed_models || []).includes(this.modelId)) {
      Toast.show('Select an approved model.', 'error');
      return false;
    }
    if (requireSource && !this.crmContextEnabled && !(this.sourceText || '').trim()) {
      Toast.show('Paste source text or preview and approve CRM context first.', 'error');
      return false;
    }
    if (this.crmContextEnabled && !this.crmFingerprint) {
      Toast.show('Preview and approve the current CRM context before sending.', 'error');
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
    if (this.crmContextEnabled) {
      payload.crm_context = true;
      payload.context_scope = this.contextScope();
      payload.context_record_type = this.contextRecordType();
      payload.context_fingerprint = this.crmFingerprint;
      payload.include_free_text = this.crmIncludeFreeText;
      payload.redact_sensitive = this.crmRedactSensitive;
      payload.confirm_unredacted_sensitive = this.crmUnredactedConfirmed;
      payload.max_tool_calls = 6;
      if (this.currentEntityId) payload.entity_id = this.currentEntityId;
    }
    return payload;
  }

  static async triggerAction(actionType) {
    if (!this.hasAccess()) {
      Toast.show('Nova drafting is unavailable for your role.', 'error');
      return;
    }
    if (this.isGenerating) return;
    if ((this.currentPage === 'relationships' || this.currentPage === 'accounts') && !this.currentEntityId && this.mode === 'template') {
      Toast.show('Select a record before asking Nova.', 'error');
      return;
    }

    if (this.mode !== 'template') {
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

    if (this.mode !== 'template') {
      if (!this.providerReady(false)) return;
      input.value = '';
      await this.startStream(
        this.providerPayload({ custom_message: msg }),
        `Nova ${this.selectedProvider()?.display_name || 'provider'} draft`,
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
        <div id="nova-sources" style="margin-top: 9px;"></div>
        <div id="nova-stream-warning" style="display: none; font-size: 10px; color: #92400E; margin-top: 8px;"></div>
        <div id="nova-stream-error" style="display: none; font-size: 11px; color: #DC2626; margin-top: 8px;"></div>
        <div style="display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-top: 9px;">
          <span class="copilot-disclaimer" style="margin: 0;">Draft only. Review all names, claims and figures before using. No message is sent by this app.</span>
          <button id="nova-cancel-stream" class="btn btn-sm btn-secondary" type="button" onclick="NovaCopilotComponent.cancelGeneration()">Cancel</button>
        </div>
      </div>
    `;
    const heading = target.querySelector('.copilot-response-heading');
    if (heading) heading.textContent = title || 'Nova provider draft';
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
        this.setStreamError(error.message || 'Provider generation failed.');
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
      this.setStreamError(event.error?.message || 'The provider refused or failed the request.');
    } else if (event.type === 'done') {
      this.streamMeta = { ...(this.streamMeta || {}), completed: true };
      if (event.sources && event.sources.length) {
        this.setSources(event.sources);
      }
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
      box.textContent = message || 'Provider generation failed.';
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
    this.setSources(res.sources || []);

    target.scrollIntoView({ behavior: 'smooth' });
  }

  static setSources(sources) {
    const container = document.getElementById('nova-sources');
    if (!container) return;
    if (!sources || !sources.length) {
      container.innerHTML = '';
      return;
    }
    container.innerHTML = `
      <div style="font-size: 10px; font-weight: 700; color: var(--text-subtle); text-transform: uppercase;">CRM sources used</div>
      <ul style="margin: 5px 0 0 14px; padding: 0;">
        ${sources.map((source) => {
          const label = escapeHtml(source.label || source.record_type || 'CRM record');
          const recordId = source.record_id === null || source.record_id === undefined ? '' : `#${escapeHtml(String(source.record_id))}`;
          const route = source.route && String(source.route).startsWith('#') ? escapeHtml(source.route) : null;
          const text = `${label} ${recordId} · ${escapeHtml(source.record_type || 'record')}`;
          return `<li style="font-size: 9.5px; color: var(--text-muted); margin-bottom: 3px;">${route ? `<a href="${route}" style="color: #1D4ED8;">${text}</a>` : text}${source.occurred_at ? ` · ${escapeHtml(formatDateTime(source.occurred_at))}` : ''}</li>`;
        }).join('')}
      </ul>
      <p style="font-size: 9px; color: var(--text-subtle); margin-top: 5px;">Server-generated references. Nova's interpretation may be incomplete; verify against the record.</p>
    `;
  }

  static copyLast() {
    if (!this.lastContent) return;
    navigator.clipboard.writeText(this.lastContent)
      .then(() => Toast.show('Copied to clipboard.', 'success'))
      .catch(() => Toast.show('Unable to copy. Select the text manually.', 'error'));
  }
}

window.NovaCopilotComponent = NovaCopilotComponent;
