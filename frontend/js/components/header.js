// Global Top Header Component
class HeaderComponent {
  static init() {
    const searchInput = document.getElementById('global-search-input');
    const searchDropdown = document.getElementById('search-dropdown');

    if (searchInput) {
      let debounceTimeout;
      searchInput.addEventListener('input', (e) => {
        clearTimeout(debounceTimeout);
        const q = e.target.value.trim();
        if (q.length < 2) {
          searchDropdown.classList.remove('active');
          searchDropdown.innerHTML = '';
          return;
        }

        debounceTimeout = setTimeout(async () => {
          try {
            const results = await ApiService.search(q);
            HeaderComponent.renderSearchResults(results, searchDropdown);
          } catch (err) {
            console.error('Search failed:', err);
          }
        }, 200);
      });

      // Global keyboard shortcut: Ctrl+K or ⌘K
      window.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
          e.preventDefault();
          searchInput.focus();
          searchInput.select();
        }
      });

      document.addEventListener('click', (e) => {
        if (!e.target.closest('.search-container')) {
          searchDropdown.classList.remove('active');
        }
      });
    }

    // Date selector click
    const dateSelector = document.getElementById('header-date-selector');
    if (dateSelector) {
      dateSelector.addEventListener('click', () => {
        HeaderComponent.openDateSelectorModal();
      });
    }

    // Notification click
    const notifBtn = document.getElementById('notification-bell-btn');
    if (notifBtn) {
      notifBtn.addEventListener('click', () => {
        HeaderComponent.openNotificationsModal();
      });
    }
  }

  static renderSearchResults(results, dropdown) {
    if (!results || results.length === 0) {
      dropdown.innerHTML = `<div style="padding: 16px; text-align: center; color: var(--text-muted); font-size: 13px;">No results found.</div>`;
      dropdown.classList.add('active');
      return;
    }

    let html = '';
    const grouped = {
      lead: results.filter(r => r.type === 'lead'),
      company: results.filter(r => r.type === 'company'),
      opportunity: results.filter(r => r.type === 'opportunity')
    };

    if (grouped.lead.length > 0) {
      html += `<div class="search-result-group-title">Decision Makers & Leads</div>`;
      grouped.lead.forEach(item => {
        html += `
          <div class="search-result-item" onclick="window.location.hash='${item.route}'; document.getElementById('search-dropdown').classList.remove('active');">
            <div class="search-result-info">
              <span class="search-result-title">${item.title}</span>
              <span class="search-result-sub">${item.subtitle}</span>
            </div>
            <span class="badge badge-in-conversation">Lead</span>
          </div>
        `;
      });
    }

    if (grouped.company.length > 0) {
      html += `<div class="search-result-group-title">Target Accounts</div>`;
      grouped.company.forEach(item => {
        html += `
          <div class="search-result-item" onclick="window.location.hash='${item.route}'; document.getElementById('search-dropdown').classList.remove('active');">
            <div class="search-result-info">
              <span class="search-result-title">${item.title}</span>
              <span class="search-result-sub">${item.subtitle}</span>
            </div>
            <span class="badge badge-active">Account</span>
          </div>
        `;
      });
    }

    if (grouped.opportunity.length > 0) {
      html += `<div class="search-result-group-title">Active Opportunities</div>`;
      grouped.opportunity.forEach(item => {
        html += `
          <div class="search-result-item" onclick="window.location.hash='${item.route}'; document.getElementById('search-dropdown').classList.remove('active');">
            <div class="search-result-info">
              <span class="search-result-title">${item.title}</span>
              <span class="search-result-sub">${item.subtitle}</span>
            </div>
            <span class="badge badge-connected">Opportunity</span>
          </div>
        `;
      });
    }

    dropdown.innerHTML = html;
    dropdown.classList.add('active');
  }

  static openDateSelectorModal() {
    ModalManager.open({
      title: 'Select Active Workspace Period',
      contentHtml: `
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
          <button class="btn btn-secondary" onclick="HeaderComponent.setDateFilter('Today')">Today</button>
          <button class="btn btn-primary" onclick="HeaderComponent.setDateFilter('This Week')">This Week</button>
          <button class="btn btn-secondary" onclick="HeaderComponent.setDateFilter('This Month')">This Month</button>
          <button class="btn btn-secondary" onclick="HeaderComponent.setDateFilter('Last Month')">Last Month</button>
          <button class="btn btn-secondary" onclick="HeaderComponent.setDateFilter('Q2 2025')">Quarter (Q2 2025)</button>
          <button class="btn btn-secondary" onclick="HeaderComponent.setDateFilter('Custom Period')">Custom Date Range...</button>
        </div>
      `
    });
  }

  static setDateFilter(period) {
    const label = document.getElementById('date-selector-label');
    if (label) label.textContent = period;
    ModalManager.close();
    Toast.show(`Filter updated to ${period}`, 'success');
    window.dispatchEvent(new CustomEvent('periodChange', { detail: { period } }));
  }

  static openNotificationsModal() {
    ModalManager.open({
      title: 'Actionable Alerts & Notifications (6)',
      contentHtml: `
        <div style="display: flex; flex-direction: column; gap: 10px;">
          <div class="action-item-row" onclick="window.location.hash='#relationships?id=1'; ModalManager.close();">
            <div class="action-item-left">
              <span style="font-size: 16px;">💬</span>
              <div>
                <div style="font-weight: 700; font-size: 13px;">Demo Contact 01 replied on LinkedIn</div>
                <div style="font-size: 11px; color: var(--text-muted);">Demo Studio Bravo • 2 days ago • Follow-up due</div>
              </div>
            </div>
            <span class="badge badge-high-priority">Urgent</span>
          </div>

          <div class="action-item-row" onclick="window.location.hash='#intelligence'; ModalManager.close();">
            <div class="action-item-left">
              <span style="font-size: 16px;">⚡</span>
              <div>
                <div style="font-weight: 700; font-size: 13px;">Demo Studio Bravo posted 2 Senior Compositor Openings</div>
                <div style="font-size: 11px; color: var(--text-muted);">London Office • High Overflow Match</div>
              </div>
            </div>
            <span class="badge badge-active">Hiring Signal</span>
          </div>

          <div class="action-item-row" onclick="window.location.hash='#relationships?id=5'; ModalManager.close();">
            <div class="action-item-left">
              <span style="font-size: 16px;">⏰</span>
              <div>
                <div style="font-weight: 700; font-size: 13px;">Follow-up due today with Demo Contact 05</div>
                <div style="font-size: 11px; color: var(--text-muted);">Demo Studio Golf • Rate card follow-up</div>
              </div>
            </div>
            <span class="badge badge-follow-up">Follow-up</span>
          </div>

          <div class="action-item-row" onclick="window.location.hash='#accounts?id=1'; ModalManager.close();">
            <div class="action-item-left">
              <span style="font-size: 16px;">📄</span>
              <div>
                <div style="font-weight: 700; font-size: 13px;">Proposal feedback pending from Demo Contact 06</div>
                <div style="font-size: 11px; color: var(--text-muted);">Demo Studio Alpha • Q3 Commercials</div>
              </div>
            </div>
            <span class="badge badge-connected">Proposal</span>
          </div>
        </div>
      `
    });
  }
}

window.HeaderComponent = HeaderComponent;
