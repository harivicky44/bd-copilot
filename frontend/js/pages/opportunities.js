// Pipeline / Opportunity workspace
class OpportunitiesPage {
  static filters = {
    search: '',
    owner_id: '',
    status: '',
    currency: '',
    sort_by: 'updated_at',
    sort_dir: 'desc',
  };
  static searchTimer = null;
  static currentDetail = null;
  static companies = [];
  static leads = [];
  static pagination = { page: 1, page_size: 25, total: 0, total_pages: 0 };
  static workspaceId = null;
  static stages = ['Qualification', 'Discovery', 'In Discussion', 'Proposal Sent', 'Pilot/Test', 'Won', 'Lost'];
  static currencies = ['USD', 'GBP', 'EUR', 'CAD', 'AUD', 'AED', 'INR', 'JPY', 'NZD', 'SGD'];

  static async render(container, params = {}) {
    if (this.workspaceId !== AppState.workspaceId) {
      this.workspaceId = AppState.workspaceId;
      this.pagination = { page: 1, page_size: 25, total: 0, total_pages: 0 };
    }
    if (Object.keys(params).length) {
      this.filters = {
        search: '',
        owner_id: '',
        status: '',
        currency: '',
        sort_by: 'updated_at',
        sort_dir: 'desc',
      };
    }
    if (params.owner_id) this.filters.owner_id = Number(params.owner_id);
    if (params.company_id) this.filters.company_id = Number(params.company_id);
    if (params.status) this.filters.status = params.status;
    NovaCopilotComponent.setContext('mission_control', null);
    container.innerHTML = `
      <div style="padding: 40px; text-align: center; color: var(--text-muted);">
        <svg style="animation: spin 1s linear infinite;" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>
        <p style="margin-top: 10px; font-size: 13px;">Loading pipeline...</p>
      </div>
    `;
    try {
      const query = {
        sort_by: this.filters.sort_by,
        sort_dir: this.filters.sort_dir,
        page: this.pagination.page,
        page_size: this.pagination.page_size,
      };
      if (this.filters.search) query.search = this.filters.search;
      if (this.filters.owner_id) query.owner_id = this.filters.owner_id;
      if (this.filters.status) query.status = this.filters.status;
      if (this.filters.currency) query.currency = this.filters.currency;
      if (this.filters.company_id) query.company_id = this.filters.company_id;
      const [result, companyResult, leadResult] = await Promise.all([
        ApiService.getOpportunities(query),
        ApiService.getCompanies({ page: 1, page_size: 100 }),
        ApiService.getLeads({ page: 1, page_size: 100 }),
      ]);
      const opportunities = ApiService.items(result);
      const companies = ApiService.items(companyResult);
      const leads = ApiService.items(leadResult);
      if (!Array.isArray(result)) {
        this.pagination = {
          page: result.page,
          page_size: result.page_size,
          total: result.total,
          total_pages: result.total_pages,
        };
      } else {
        this.pagination = {
          page: 1,
          page_size: opportunities.length || 25,
          total: opportunities.length,
          total_pages: opportunities.length ? 1 : 0,
        };
      }
      if (
        this.pagination.total_pages > 0 &&
        this.pagination.page > this.pagination.total_pages
      ) {
        this.pagination.page = this.pagination.total_pages;
        this.render(container, params);
        return;
      }
      this.companies = companies;
      this.leads = leads;
      this.renderPage(container, opportunities);
      if (params.id) {
        this.openDetail(Number(params.id));
      }
    } catch (error) {
      container.innerHTML = `
        <div class="card" style="padding: 24px; text-align: center; color: #DC2626;">
          <h3>Failed to load pipeline</h3>
          <p style="font-size: 12px; margin-top: 6px;">${escapeHtml(error.message)}</p>
          <button class="btn btn-primary" style="margin-top: 14px;" onclick="OpportunitiesPage.render(App.workspaceContainer())">Retry</button>
        </div>
      `;
    }
  }

  static ownerOptions(selectedId) {
    return [
      '<option value="">All owners</option>',
      ...AppState.activeMembers.map((member) => `
        <option value="${member.user_id}" ${Number(selectedId) === member.user_id ? 'selected' : ''}>${escapeHtml(member.name)}</option>
      `),
    ].join('');
  }

  static ownerSelectOptions(selectedId) {
    const canAssign = AppState.can('crm.assign');
    const currentUserId = AppState.user ? AppState.user.id : null;
    const members = AppState.activeMembers.filter(
      (member) => canAssign || member.user_id === currentUserId
    );
    if (!members.length && currentUserId) {
      return `<option value="${currentUserId}" selected>${escapeHtml(AppState.user.name || 'Current user')}</option>`;
    }
    return members.map((member) => `
      <option value="${member.user_id}" ${Number(selectedId) === member.user_id ? 'selected' : ''}>${escapeHtml(member.name)}</option>
    `).join('');
  }

  static renderPage(container, opportunities) {
    const grouped = new Map(this.stages.map((stage) => [stage, []]));
    const unassigned = [];
    opportunities.forEach((opportunity) => {
      if (grouped.has(opportunity.stage)) {
        grouped.get(opportunity.stage).push(opportunity);
      } else {
        unassigned.push(opportunity);
      }
    });
    const columns = unassigned.length
      ? [['Not recorded', unassigned], ...grouped.entries()]
      : [...grouped.entries()];
    const totalValue = opportunities.length;

    container.innerHTML = `
      <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; margin-bottom: 18px;">
        <div class="page-header-block" style="margin: 0;">
          <h1 class="page-main-title">Pipeline</h1>
          <p class="page-subtitle">Track commercial opportunities through validated stages. Values are shown only when recorded.</p>
        </div>
        ${AppState.canCreateCrm
          ? '<button class="btn btn-primary" type="button" onclick="OpportunitiesPage.openCreateModal()">+ New Opportunity</button>'
          : '<span class="badge badge-no_benefit">Read-only</span>'}
      </div>

      <div class="card" style="margin-bottom: 16px;">
        <div class="card-body" style="display: flex; gap: 10px; flex-wrap: wrap; align-items: end;">
          <div class="form-group" style="flex: 2; min-width: 220px; margin: 0;">
            <label class="form-label">Search</label>
            <input id="opp-search" class="form-input" value="${escapeHtml(this.filters.search)}" placeholder="Title, company or contact..." oninput="OpportunitiesPage.onSearchInput(this.value)" />
          </div>
          <div class="form-group" style="min-width: 150px; margin: 0;">
            <label class="form-label">Owner</label>
            <select class="form-select" onchange="OpportunitiesPage.onFilterChange('owner_id', this.value)">${this.ownerOptions(this.filters.owner_id)}</select>
          </div>
          <div class="form-group" style="min-width: 130px; margin: 0;">
            <label class="form-label">Status</label>
            <select class="form-select" onchange="OpportunitiesPage.onFilterChange('status', this.value)">
              <option value="">All statuses</option>
              ${['Active', 'Paused', 'Won', 'Lost'].map((status) => `<option value="${status}" ${this.filters.status === status ? 'selected' : ''}>${status}</option>`).join('')}
            </select>
          </div>
          <div class="form-group" style="min-width: 115px; margin: 0;">
            <label class="form-label">Currency</label>
            <select class="form-select" onchange="OpportunitiesPage.onFilterChange('currency', this.value)">
              <option value="">All</option>
              ${this.currencies.map((currency) => `<option value="${currency}" ${this.filters.currency === currency ? 'selected' : ''}>${currency}</option>`).join('')}
            </select>
          </div>
          <div class="form-group" style="min-width: 150px; margin: 0;">
            <label class="form-label">Sort</label>
            <select class="form-select" onchange="OpportunitiesPage.onSortChange(this.value)">
              <option value="updated_at:desc" ${this.filters.sort_by === 'updated_at' ? 'selected' : ''}>Recently updated</option>
              <option value="expected_close_date:asc" ${this.filters.sort_by === 'expected_close_date' ? 'selected' : ''}>Closing date</option>
              <option value="estimated_value:desc" ${this.filters.sort_by === 'estimated_value' ? 'selected' : ''}>Value</option>
              <option value="title:asc" ${this.filters.sort_by === 'title' ? 'selected' : ''}>Title</option>
            </select>
          </div>
        </div>
      </div>

      ${opportunities.length === 0
        ? `<div class="card"><div class="card-body team-empty-state">
             <h3>No opportunities match these filters</h3>
             <p>Create an opportunity from an account or adjust the pipeline filters.</p>
             ${AppState.canCreateCrm ? '<button class="btn btn-primary" style="margin-top: 12px;" onclick="OpportunitiesPage.openCreateModal()">Create opportunity</button>' : ''}
           </div></div>`
        : `<div id="opportunity-board" style="display: grid; grid-template-columns: repeat(${columns.length}, minmax(210px, 1fr)); gap: 12px; overflow-x: auto; padding-bottom: 8px;">
            ${columns.map(([stage, items]) => `
              <div class="card" data-opp-stage="${escapeHtml(stage)}" style="min-height: 240px;">
                <div class="card-header" style="padding: 12px 14px;">
                  <h3 class="card-title" style="font-size: 12px;">${escapeHtml(stage)}</h3>
                  <span class="badge badge-active">${items.length}</span>
                </div>
                <div class="card-body" style="padding: 10px; display: flex; flex-direction: column; gap: 9px; background: #F8FAFC;">
                  ${items.length === 0
                    ? '<p style="font-size: 11px; color: var(--text-subtle); text-align: center; padding: 18px 0;">No opportunities</p>'
                    : items.map((opportunity) => this.renderCard(opportunity)).join('')}
                </div>
              </div>
            `).join('')}
          </div>`}
      <p style="font-size: 11px; color: var(--text-subtle); margin-top: 12px;">${Number(this.pagination.total || totalValue)} opportunit${Number(this.pagination.total || totalValue) === 1 ? 'y' : 'ies'} match the current filters. Amounts without a recorded currency are never combined into one monetary total.</p>
      ${PaginationComponent.render(this.pagination, 'OpportunitiesPage.goToPage', 'OpportunitiesPage.changePageSize')}
    `;
  }

  static renderCard(opportunity) {
    const closeDate = opportunity.expected_close_date
      ? `Close ${formatDate(opportunity.expected_close_date)}`
      : 'Close date not recorded';
    return `
      <button type="button" class="top-opp-card" data-opportunity-id="${opportunity.id}" onclick="OpportunitiesPage.openDetail(${opportunity.id})" style="width: 100%; text-align: left; cursor: pointer; border: 1px solid var(--border-color);">
        <div class="top-opp-left" style="align-items: flex-start;">
          <div class="top-opp-rank">◆</div>
          <div>
            <div class="top-opp-title">${escapeHtml(opportunity.title)}</div>
            <div class="top-opp-brief">${escapeHtml(opportunity.company_name || 'Company not recorded')}${opportunity.lead_name ? ` • ${escapeHtml(opportunity.lead_name)}` : ''}</div>
            <div class="top-opp-brief" style="margin-top: 4px;">${escapeHtml(formatDealValue(opportunity.estimated_value, opportunity.currency))}</div>
            <div style="font-size: 10px; color: var(--text-subtle); margin-top: 4px;">${escapeHtml(closeDate)} • ${escapeHtml(opportunity.owner_name || 'Unassigned')}</div>
          </div>
        </div>
        ${opportunity.probability !== null && opportunity.probability !== undefined
          ? `<span class="top-opp-fit-badge">${Number(opportunity.probability)}%</span>`
          : ''}
      </button>
    `;
  }

  static goToPage(page) {
    this.pagination.page = Math.max(1, Number(page || 1));
    this.render(App.workspaceContainer());
  }

  static changePageSize(size) {
    this.pagination.page_size = Number(size || 25);
    this.pagination.page = 1;
    this.render(App.workspaceContainer());
  }

  static resetPage() {
    this.pagination.page = 1;
  }

  static onSearchInput(value) {
    this.filters.search = String(value || '').trim();
    this.resetPage();
    window.clearTimeout(this.searchTimer);
    this.searchTimer = window.setTimeout(() => this.render(App.workspaceContainer()), 300);
  }

  static onFilterChange(key, value) {
    this.filters[key] = value;
    this.resetPage();
    this.render(App.workspaceContainer());
  }

  static onSortChange(value) {
    const [sortBy, sortDir] = String(value || 'updated_at:desc').split(':');
    this.filters.sort_by = sortBy;
    this.filters.sort_dir = sortDir || 'asc';
    this.resetPage();
    this.render(App.workspaceContainer());
  }

  static leadOptions(companyId, selectedId) {
    const leads = this.leads.filter((lead) => Number(lead.company_id) === Number(companyId));
    return [
      '<option value="">No linked contact</option>',
      ...leads.map((lead) => `<option value="${lead.id}" ${Number(selectedId) === lead.id ? 'selected' : ''}>${escapeHtml(lead.full_name)} — ${escapeHtml(lead.designation)}</option>`),
    ].join('');
  }

  static companyOptions(selectedId) {
    return this.companies.map((company) => `
      <option value="${company.id}" ${Number(selectedId) === company.id ? 'selected' : ''}>${escapeHtml(company.company_name)}</option>
    `).join('');
  }

  static stageOptions(selectedStage, includeClosed = false) {
    const stages = includeClosed ? this.stages : this.stages.filter((stage) => !['Won', 'Lost'].includes(stage));
    return [
      '<option value="">Not recorded</option>',
      ...stages.map((stage) => `<option value="${stage}" ${selectedStage === stage ? 'selected' : ''}>${escapeHtml(stage)}</option>`),
    ].join('');
  }

  static openCreateModal(companyId = null) {
    if (!AppState.canCreateCrm) {
      Toast.show('Your role cannot create opportunities.', 'error');
      return;
    }
    if (!this.companies.length) {
      Toast.show('Create a company before adding an opportunity.', 'error');
      return;
    }
    ModalManager.open({
      title: 'Create Opportunity',
      contentHtml: this.opportunityForm({
        company_id: companyId || this.companies[0].id,
        stage: 'Qualification',
        status: 'Active',
      }, true),
    });
  }

  static openEditModal(opportunityId) {
    const opportunity = this.currentDetail && this.currentDetail.id === opportunityId
      ? this.currentDetail
      : null;
    if (!opportunity || !AppState.canEditRecord(opportunity)) {
      Toast.show('You cannot edit this opportunity.', 'error');
      return;
    }
    ModalManager.open({
      title: `Edit ${opportunity.title}`,
      contentHtml: this.opportunityForm(opportunity, false),
    });
  }

  static opportunityForm(opportunity, isCreate) {
    const companyId = opportunity.company_id || (this.companies[0] && this.companies[0].id);
    return `
      <form onsubmit="event.preventDefault(); OpportunitiesPage.saveOpportunity(${isCreate ? 'null' : opportunity.id});">
        <div class="form-group">
          <label class="form-label">Opportunity Title</label>
          <input id="opp-form-title" class="form-input" value="${escapeHtml(opportunity.title || '')}" required />
        </div>
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
          <div class="form-group">
            <label class="form-label">Type</label>
            <select id="opp-form-type" class="form-select">
              ${['Commercial VFX', '3D Asset Creation', 'AI Production', 'Paint & Roto', 'Animation', 'VR/XR', 'Other'].map((type) => `<option value="${type}" ${opportunity.opportunity_type === type ? 'selected' : ''}>${type}</option>`).join('')}
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">Subtype / Workflow</label>
            <input id="opp-form-subtype" class="form-input" value="${escapeHtml(opportunity.subtype || '')}" placeholder="Optional" />
          </div>
        </div>
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
          <div class="form-group">
            <label class="form-label">Company</label>
            <select id="opp-form-company" class="form-select" required onchange="OpportunitiesPage.refreshLeadOptions()">${this.companyOptions(companyId)}</select>
          </div>
          <div class="form-group">
            <label class="form-label">Linked Contact</label>
            <select id="opp-form-lead" class="form-select">${this.leadOptions(companyId, opportunity.lead_id)}</select>
          </div>
        </div>
        <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 12px;">
          <div class="form-group">
            <label class="form-label">Deal Value</label>
            <input id="opp-form-value" type="number" min="0" step="0.01" class="form-input" value="${opportunity.estimated_value ?? ''}" placeholder="Unknown" />
          </div>
          <div class="form-group">
            <label class="form-label">Currency</label>
            <select id="opp-form-currency" class="form-select">
              <option value="">Not recorded</option>
              ${this.currencies.map((currency) => `<option value="${currency}" ${opportunity.currency === currency ? 'selected' : ''}>${currency}</option>`).join('')}
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">Probability (%)</label>
            <input id="opp-form-probability" type="number" min="0" max="100" class="form-input" value="${opportunity.probability ?? ''}" placeholder="Optional" />
          </div>
        </div>
        <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 12px;">
          <div class="form-group">
            <label class="form-label">Expected Close</label>
            <input id="opp-form-close" type="datetime-local" class="form-input" value="${formatDateTimeInput(opportunity.expected_close_date)}" />
          </div>
          <div class="form-group">
            <label class="form-label">Initial Stage</label>
            <select id="opp-form-stage" class="form-select" ${isCreate ? '' : 'disabled'}>
              ${this.stageOptions(opportunity.stage, false)}
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">Owner</label>
            ${AppState.can('crm.assign')
              ? `<select id="opp-form-owner" class="form-select">${this.ownerSelectOptions(opportunity.owner_id)}</select>`
              : `<input class="form-input" value="${escapeHtml(AppState.user ? AppState.user.name : 'Current user')}" disabled />`}
          </div>
        </div>
        <div class="form-group">
          <label class="form-label">Next Action</label>
          <input id="opp-form-next" class="form-input" value="${escapeHtml(opportunity.next_action || '')}" placeholder="Optional" />
        </div>
        <div class="form-group">
          <label class="form-label">Description</label>
          <textarea id="opp-form-description" class="form-textarea" rows="3">${escapeHtml(opportunity.description || '')}</textarea>
        </div>
        <div style="text-align: right;">
          <button type="submit" class="btn btn-primary">${isCreate ? 'Create Opportunity' : 'Save Changes'}</button>
        </div>
      </form>
    `;
  }

  static refreshLeadOptions() {
    const companyId = Number(document.getElementById('opp-form-company').value);
    const leadSelect = document.getElementById('opp-form-lead');
    const current = Number(leadSelect.value);
    leadSelect.innerHTML = this.leadOptions(companyId, current);
  }

  static async saveOpportunity(opportunityId) {
    const valueRaw = document.getElementById('opp-form-value').value.trim();
    const currency = document.getElementById('opp-form-currency').value || null;
    if (valueRaw !== '' && !currency) {
      Toast.show('Select a currency when entering a deal value.', 'error');
      return;
    }
    if (valueRaw === '' && currency) {
      Toast.show('Clear the currency when clearing the deal value.', 'error');
      return;
    }
    const closeRaw = document.getElementById('opp-form-close').value;
    const payload = {
      title: document.getElementById('opp-form-title').value.trim(),
      opportunity_type: document.getElementById('opp-form-type').value,
      subtype: document.getElementById('opp-form-subtype').value.trim() || null,
      company_id: Number(document.getElementById('opp-form-company').value),
      lead_id: document.getElementById('opp-form-lead').value
        ? Number(document.getElementById('opp-form-lead').value)
        : null,
      estimated_value: valueRaw === '' ? null : Number(valueRaw),
      currency,
      probability: document.getElementById('opp-form-probability').value === ''
        ? null
        : Number(document.getElementById('opp-form-probability').value),
      expected_close_date: closeRaw ? zonedDateTimeToUtcISO(closeRaw) : null,
      next_action: document.getElementById('opp-form-next').value.trim() || null,
      description: document.getElementById('opp-form-description').value.trim() || null,
    };
    const ownerField = document.getElementById('opp-form-owner');
    if (ownerField && ownerField.value && AppState.can('crm.assign')) {
      payload.owner_id = Number(ownerField.value);
    }
    if (!opportunityId) {
      payload.stage = document.getElementById('opp-form-stage').value || null;
      payload.status = 'Active';
    }
    try {
      if (opportunityId) {
        await ApiService.updateOpportunity(opportunityId, {
          ...payload,
          ...expectedVersion(this.currentDetail),
        });
        Toast.show('Opportunity updated.', 'success');
        ModalManager.close();
        await this.openDetail(opportunityId);
      } else {
        const created = await ApiService.createOpportunity(payload);
        Toast.show('Opportunity created.', 'success');
        ModalManager.close();
        this.render(App.workspaceContainer());
        setTimeout(() => this.openDetail(created.id), 0);
      }
    } catch (error) {
      Toast.show(error.message || 'Unable to save the opportunity.', 'error');
    }
  }

  static async openDetail(opportunityId) {
    try {
      const detail = await ApiService.getOpportunityDetail(opportunityId);
      // A duplicate hash/render request can arrive after the user has already
      // opened an edit or outcome modal. Do not replace that active modal, but
      // allow a newer version of the same record to update the data used by the
      // modal's next save. Never let a slower stale response lower the known
      // version.
      const activeModal = document.getElementById('active-modal');
      if (activeModal) {
        if (
          this.currentDetail &&
          detail.id === this.currentDetail.id &&
          detail.version >= this.currentDetail.version
        ) {
          this.currentDetail = detail;
        }
        return;
      }
      this.currentDetail = detail;
      if (window.NovaCopilotComponent) {
        NovaCopilotComponent.setContext('opportunities', detail.id);
      }
      const canEdit = AppState.canEditRecord(detail);
      const closed = ['Won', 'Lost'].includes(detail.status);
      const history = (detail.stage_history || []).map((event) => `
        <tr>
          <td>${escapeHtml(formatDateTime(event.occurred_at))}</td>
          <td>${escapeHtml(event.event_type.replace(/_/g, ' '))}</td>
          <td>${escapeHtml(event.from_stage || '—')} → ${escapeHtml(event.to_stage || '—')}</td>
          <td>${escapeHtml(AppState.memberName(event.actor_user_id))}</td>
          <td>${escapeHtml(event.outcome_reason || event.note || '')}</td>
        </tr>
      `).join('');
      const auditRows = (detail.audit_events || []).slice(0, 50).map((event) => {
        const changes = event.metadata && event.metadata.changes
          ? Object.keys(event.metadata.changes).join(', ')
          : 'Recorded event';
        return `
          <tr>
            <td>${escapeHtml(formatDateTime(event.created_at))}</td>
            <td>${escapeHtml(event.action)}</td>
            <td>${escapeHtml(event.actor_name || AppState.memberName(event.actor_user_id) || 'System')}</td>
            <td>${escapeHtml(changes)}</td>
          </tr>
        `;
      }).join('');
      const activities = (detail.activities || []).slice(0, 5).map((activity) => `
        <div class="action-item-row" style="background: #FFFFFF; border: 1px solid var(--border-color);">
          <div>
            <div style="font-weight: 700; font-size: 12px;">${escapeHtml(activity.subject || activity.activity_type)}</div>
            <div style="font-size: 11px; color: var(--text-muted);">${escapeHtml(formatDateTime(activity.activity_date))} • ${escapeHtml(AppState.memberName(activity.created_by_user_id))}</div>
          </div>
        </div>
      `).join('');
      const tasks = (detail.tasks || []).map((task) => `
        <div class="action-item-row" style="background: #FFFFFF; border: 1px solid var(--border-color);">
          <div>
            <div style="font-weight: 700; font-size: 12px;">${escapeHtml(task.title)}</div>
            <div style="font-size: 11px; color: var(--text-muted);">${escapeHtml(task.due_state.replace(/_/g, ' '))} • ${escapeHtml(task.owner_name || 'Unassigned')}</div>
          </div>
          <span class="badge ${task.is_overdue ? 'badge-high-priority' : 'badge-active'}">${escapeHtml(task.status || 'Pending')}</span>
        </div>
      `).join('');

      ModalManager.open({
        title: detail.title,
        contentHtml: `
          <div style="display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 14px;">
            <span class="badge badge-active">${escapeHtml(detail.stage || 'Stage not recorded')}</span>
            <span class="badge ${closed ? 'badge-medium-priority' : 'badge-active'}">${escapeHtml(detail.status || 'Status not recorded')}</span>
            ${detail.currency ? `<span class="badge badge-active">${escapeHtml(detail.currency)}</span>` : ''}
          </div>
          <div class="account-info-grid" style="margin-bottom: 14px;">
            <div class="account-info-item"><span class="info-item-label">Company</span><span class="info-item-val">${detail.company_id ? `<a href="#accounts?id=${detail.company_id}">${escapeHtml(detail.company_name || 'Open account')}</a>` : '—'}</span></div>
            <div class="account-info-item"><span class="info-item-label">Contact</span><span class="info-item-val">${detail.lead_id ? `<a href="#relationships?id=${detail.lead_id}">${escapeHtml(detail.lead_name || 'Open contact')}</a>` : 'Not linked'}</span></div>
            <div class="account-info-item"><span class="info-item-label">Owner</span><span class="info-item-val">${escapeHtml(detail.owner_name || 'Unassigned')}</span></div>
            <div class="account-info-item"><span class="info-item-label">Value</span><span class="info-item-val">${escapeHtml(formatDealValue(detail.estimated_value, detail.currency))}</span></div>
            <div class="account-info-item"><span class="info-item-label">Probability</span><span class="info-item-val">${detail.probability === null || detail.probability === undefined ? 'Not assessed' : `${Number(detail.probability)}%`}</span></div>
            <div class="account-info-item"><span class="info-item-label">Expected Close</span><span class="info-item-val">${escapeHtml(formatDate(detail.expected_close_date))}</span></div>
            <div class="account-info-item"><span class="info-item-label">Outcome</span><span class="info-item-val">${escapeHtml(detail.outcome_reason || 'Not recorded')}${detail.outcome_at ? ` • ${escapeHtml(formatDate(detail.outcome_at))}` : ''}</span></div>
            <div class="account-info-item"><span class="info-item-label">Created by</span><span class="info-item-val">${escapeHtml(detail.created_by_name || 'Not recorded')}</span></div>
          </div>
          ${detail.next_action ? `<p style="font-size: 12px; color: var(--text-muted);"><strong>Next action:</strong> ${escapeHtml(detail.next_action)}</p>` : ''}
          ${detail.description ? `<p style="font-size: 12px; color: var(--text-muted); white-space: pre-wrap;">${escapeHtml(detail.description)}</p>` : ''}

          ${canEdit && !closed ? `
            <div class="form-group" style="margin-bottom: 12px;">
              <label class="form-label">Move Stage</label>
              <select id="opp-detail-stage" class="form-select" onchange="OpportunitiesPage.changeStage(${detail.id}, this.value)">
                <option value="">Choose a stage...</option>
                ${this.stages.filter((stage) => !['Won', 'Lost'].includes(stage) && stage !== detail.stage).map((stage) => `<option value="${stage}">${stage}</option>`).join('')}
              </select>
            </div>
          ` : ''}

          <div style="display: flex; gap: 8px; flex-wrap: wrap; margin: 12px 0;">
            ${canEdit ? `<button class="btn btn-sm btn-secondary" onclick="OpportunitiesPage.openEditModal(${detail.id})">Edit</button>` : ''}
            ${canEdit && !closed ? `<button class="btn btn-sm btn-primary" onclick="OpportunitiesPage.openOutcomeModal(${detail.id}, 'Won')">Mark Won</button><button class="btn btn-sm btn-secondary" onclick="OpportunitiesPage.openOutcomeModal(${detail.id}, 'Lost')">Mark Lost</button>` : ''}
            ${AppState.canCreateCrm ? `<button class="btn btn-sm btn-ghost" onclick="OpportunitiesPage.openLogActivityModal(${detail.id})">+ Log Activity</button>` : ''}
            ${AppState.can('crm.delete') ? `<button class="btn btn-sm btn-secondary" style="color: #DC2626;" onclick="OpportunitiesPage.archiveOpportunity(${detail.id})">Archive</button>` : ''}
          </div>

          <div class="card" style="margin-top: 12px;"><div class="card-header"><h3 class="card-title">Stage & Outcome History</h3></div>
            <div class="card-body" style="padding: 0; max-height: 220px; overflow: auto;">
              <table class="data-table"><thead><tr><th>When</th><th>Event</th><th>Stage</th><th>Actor</th><th>Reason / note</th></tr></thead><tbody>
                ${history || '<tr><td colspan="5" style="text-align:center; color:var(--text-muted);">No history recorded.</td></tr>'}
              </tbody></table>
            </div>
          </div>
          <div class="card" style="margin-top: 12px;"><div class="card-header"><h3 class="card-title">Audit History</h3><span style="font-size: 10px; color: var(--text-muted);">Latest 50 events</span></div>
            <div class="card-body" style="padding: 0; max-height: 220px; overflow: auto;">
              <table class="data-table"><thead><tr><th>When</th><th>Action</th><th>Actor</th><th>Changed fields</th></tr></thead><tbody>
                ${auditRows || '<tr><td colspan="4" style="text-align:center; color:var(--text-muted);">No audit events recorded.</td></tr>'}
              </tbody></table>
            </div>
          </div>
          <div class="card" style="margin-top: 12px;"><div class="card-header"><h3 class="card-title">Recent Activities</h3></div><div class="card-body" style="display: flex; flex-direction: column; gap: 8px;">${activities || '<p style="font-size: 12px; color: var(--text-muted);">No activities recorded for this opportunity.</p>'}</div></div>
          <div class="card" style="margin-top: 12px;"><div class="card-header"><h3 class="card-title">Linked Tasks</h3><a href="#tasks?opportunity_id=${detail.id}" style="font-size: 11px; font-weight: 700;">Open Tasks →</a></div><div class="card-body" style="display: flex; flex-direction: column; gap: 8px;">${tasks || '<p style="font-size: 12px; color: var(--text-muted);">No tasks linked to this opportunity.</p>'}</div></div>
        `,
      });
      const opened = document.getElementById('active-modal');
      if (opened) opened.dataset.detailId = String(opportunityId);
    } catch (error) {
      Toast.show(error.message || 'Unable to load opportunity details.', 'error');
    }
  }

  static async changeStage(opportunityId, stage) {
    if (!stage) return;
    try {
      await ApiService.transitionOpportunityStage(opportunityId, {
        stage,
        ...expectedVersion(this.currentDetail),
      });
      Toast.show('Opportunity stage updated.', 'success');
      ModalManager.close();
      await this.openDetail(opportunityId);
      this.render(App.workspaceContainer());
    } catch (error) {
      if (!showVersionConflict(error, () => this.openDetail(opportunityId))) {
        Toast.show(error.message || 'Unable to change stage.', 'error');
      }
    }
  }

  static async openOutcomeModal(opportunityId, status) {
    // Fetch immediately before displaying the form so a background refresh
    // cannot leave the outcome submit using an older optimistic-concurrency
    // version. If the fetch fails, keep the current detail and show the error
    // instead of opening a form that cannot safely save.
    try {
      const latest = await ApiService.getOpportunityDetail(opportunityId);
      this.currentDetail = latest;
    } catch (error) {
      Toast.show(error.message || 'Unable to load the latest opportunity.', 'error');
      return;
    }
    const opportunity = this.currentDetail && this.currentDetail.id === opportunityId ? this.currentDetail : null;
    if (!opportunity) return;
    ModalManager.open({
      title: `Record ${status} Outcome`,
      contentHtml: `
        <p style="font-size: 12px; color: var(--text-muted);">The current recorded value is ${escapeHtml(formatDealValue(opportunity.estimated_value, opportunity.currency))}. It will be preserved.</p>
        <form onsubmit="event.preventDefault(); OpportunitiesPage.saveOutcome(${opportunityId}, '${escapeHtml(status)}');">
          <div class="form-group">
            <label class="form-label">Outcome Reason</label>
            <textarea id="outcome-reason" class="form-textarea" rows="3" required></textarea>
          </div>
          <div class="form-group">
            <label class="form-label">Outcome Date</label>
            <input id="outcome-date" type="datetime-local" class="form-input" value="${formatDateTimeInput(new Date().toISOString())}" required />
          </div>
          <div style="text-align: right;">
            <button type="submit" class="btn btn-primary">Record ${escapeHtml(status)}</button>
          </div>
        </form>
      `,
    });
  }

  static async saveOutcome(opportunityId, status) {
    const reason = document.getElementById('outcome-reason').value.trim();
    const dateInput = document.getElementById('outcome-date').value;
    if (!reason) {
      Toast.show('An outcome reason is required.', 'error');
      return;
    }
    try {
      await ApiService.recordOpportunityOutcome(opportunityId, {
        status,
        outcome_reason: reason,
        outcome_at: zonedDateTimeToUtcISO(dateInput),
        ...expectedVersion(this.currentDetail),
      });
      Toast.show(`Opportunity marked ${status}.`, 'success');
      ModalManager.close();
      await this.openDetail(opportunityId);
      this.render(App.workspaceContainer());
    } catch (error) {
      if (!showVersionConflict(error, () => this.openDetail(opportunityId))) {
        Toast.show(error.message || 'Unable to record outcome.', 'error');
      }
    }
  }

  static async archiveOpportunity(opportunityId) {
    if (!AppState.can('crm.delete')) {
      Toast.show('Your role cannot archive opportunities.', 'error');
      return;
    }
    try {
      const impact = await ApiService.getOpportunityDeletionImpact(opportunityId);
      ModalManager.open({
        title: 'Archive Opportunity — Impact Review',
        contentHtml: `
          <p style="font-size: 13px; color: var(--text-muted);">The opportunity will be archived. Its stage history, activities and tasks remain stored.</p>
          <ul style="font-size: 13px; line-height: 1.7;">${Object.entries(impact.counts || {}).map(([key, count]) => `<li>${escapeHtml(key)}: <strong>${count}</strong></li>`).join('') || '<li>No linked records.</li>'}</ul>
          <div style="display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px;">
            <button class="btn btn-secondary" onclick="ModalManager.close()">Cancel</button>
            <button class="btn btn-primary" style="background: #DC2626;" onclick="OpportunitiesPage.confirmArchive(${opportunityId})">Archive Opportunity</button>
          </div>
        `,
      });
    } catch (error) {
      Toast.show(error.message || 'Unable to load deletion impact.', 'error');
    }
  }

  static async confirmArchive(opportunityId) {
    try {
      await ApiService.deleteOpportunity(opportunityId);
      ModalManager.close();
      Toast.show('Opportunity archived. History was preserved.', 'success');
      this.currentDetail = null;
      this.render(App.workspaceContainer());
    } catch (error) {
      Toast.show(error.message || 'Unable to archive opportunity.', 'error');
    }
  }

  static openLogActivityModal(opportunityId) {
    const opportunity = this.currentDetail && this.currentDetail.id === opportunityId ? this.currentDetail : null;
    if (!opportunity || !AppState.canCreateCrm) return;
    ModalManager.open({
      title: 'Log Opportunity Activity',
      contentHtml: `
        <form onsubmit="event.preventDefault(); OpportunitiesPage.saveActivity(${opportunity.id});">
          <div class="form-group"><label class="form-label">Activity Type</label>
            <select id="opp-act-type" class="form-select">${['Call', 'Meeting', 'Email Sent', 'Email Reply', 'LinkedIn Message', 'LinkedIn Reply', 'Proposal', 'Follow-up', 'Note', 'Other'].map((type) => `<option value="${type}">${type}</option>`).join('')}</select>
          </div>
          <div class="form-group"><label class="form-label">Subject</label><input id="opp-act-subject" class="form-input" required /></div>
          <div class="form-group"><label class="form-label">Description</label><textarea id="opp-act-description" class="form-textarea" rows="4" required></textarea></div>
          <div style="text-align: right;"><button class="btn btn-primary" type="submit">Save Activity</button></div>
        </form>
      `,
    });
  }

  static async saveActivity(opportunityId) {
    const opportunity = this.currentDetail && this.currentDetail.id === opportunityId ? this.currentDetail : null;
    if (!opportunity) return;
    const activityType = document.getElementById('opp-act-type').value;
    try {
      await ApiService.logActivity({
        activity_type: activityType,
        channel: activityType.includes('Email') ? 'Email' : (activityType === 'Call' ? 'Phone' : (activityType === 'Meeting' ? 'Meeting' : 'LinkedIn')),
        subject: document.getElementById('opp-act-subject').value.trim(),
        description: document.getElementById('opp-act-description').value.trim(),
        company_id: opportunity.company_id,
        lead_id: opportunity.lead_id || null,
        opportunity_id: opportunity.id,
      });
      Toast.show('Activity logged.', 'success');
      ModalManager.close();
      await this.openDetail(opportunityId);
    } catch (error) {
      Toast.show(error.message || 'Unable to log activity.', 'error');
    }
  }
}

window.OpportunitiesPage = OpportunitiesPage;
