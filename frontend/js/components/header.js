// Global top header: authenticated user, workspace switcher, search and honest status panels.
class HeaderComponent {
  static searchResults = [];
  static initialized = false;

  static init() {
    if (HeaderComponent.initialized) return;
    HeaderComponent.initialized = true;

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
          HeaderComponent.searchResults = [];
          return;
        }

        debounceTimeout = setTimeout(async () => {
          try {
            const results = await ApiService.search(q) || [];
            HeaderComponent.searchResults = results;
            HeaderComponent.renderSearchResults(results, searchDropdown);
          } catch (err) {
            HeaderComponent.searchResults = [];
            searchDropdown.innerHTML = `<div class="search-empty-state">${escapeHtml(err.message || 'Search failed.')}</div>`;
            searchDropdown.classList.add('active');
          }
        }, 200);
      });

      // Global keyboard shortcut: Ctrl+K or Cmd+K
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

      searchDropdown.addEventListener('click', (event) => {
        const item = event.target.closest('[data-result-index]');
        if (!item) return;
        HeaderComponent.openResult(parseInt(item.dataset.resultIndex, 10));
      });
    }

    const dateSelector = document.getElementById('header-date-selector');
    if (dateSelector) {
      dateSelector.addEventListener('click', () => HeaderComponent.openDateInfoModal());
    }

    const notifBtn = document.getElementById('notification-bell-btn');
    if (notifBtn) {
      notifBtn.addEventListener('click', () => HeaderComponent.openNotificationsModal());
    }

    const switcher = document.getElementById('workspace-switcher');
    if (switcher) {
      switcher.addEventListener('click', (event) => HeaderComponent.handleSwitcherClick(event));
    }

    document.addEventListener('click', (event) => {
      if (!event.target.closest('#workspace-switcher')) {
        HeaderComponent.closeWorkspaceMenu();
      }
    });

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') HeaderComponent.closeWorkspaceMenu();
    });
  }

  static updateUserAndWorkspace() {
    const user = AppState.user;
    if (!user) return;

    const userName = document.getElementById('header-user-name');
    const userRole = document.getElementById('header-user-role');
    const avatar = document.getElementById('header-user-avatar');
    if (userName) userName.textContent = user.name || 'Signed in';
    if (userRole) userRole.textContent = AppState.role || 'Workspace member';
    if (avatar) {
      avatar.textContent = initialsFor(user.name);
      avatar.title = user.email || user.name || '';
    }

    const sidebarName = document.getElementById('sidebar-user-name');
    const sidebarRole = document.getElementById('sidebar-user-role');
    const sidebarAvatar = document.getElementById('sidebar-user-avatar');
    if (sidebarName) sidebarName.textContent = user.name || 'Signed in';
    if (sidebarRole) sidebarRole.textContent = AppState.currentWorkspace
      ? `${AppState.role} • ${AppState.currentWorkspace.name}`
      : (AppState.role || 'Workspace member');
    if (sidebarAvatar) sidebarAvatar.textContent = initialsFor(user.name);

    HeaderComponent.renderWorkspaceSwitcher();
  }

  static renderWorkspaceSwitcher() {
    const switcher = document.getElementById('workspace-switcher');
    if (!switcher || !AppState.currentWorkspace) return;

    const current = AppState.currentWorkspace;
    const workspaces = AppState.workspaces || [];
    const items = workspaces.map((workspace) => `
      <button class="workspace-menu-item ${workspace.id === current.id ? 'current' : ''}"
              type="button" role="menuitemradio" aria-checked="${workspace.id === current.id ? 'true' : 'false'}"
              data-workspace-id="${workspace.id}">
        <span class="workspace-menu-avatar">${escapeHtml(initialsFor(workspace.name, 'W').slice(0, 2))}</span>
        <span class="workspace-menu-text">
          <strong>${escapeHtml(workspace.name)}</strong>
          <span>${escapeHtml(workspace.role)}${workspace.is_demo ? ' • Sample data' : ''}</span>
        </span>
        <span class="workspace-menu-check">${workspace.id === current.id ? '✓' : ''}</span>
      </button>
    `).join('');

    switcher.innerHTML = `
      <button class="workspace-switcher-trigger" id="workspace-switcher-trigger" type="button"
              aria-haspopup="menu" aria-expanded="false" title="Switch workspace">
        <span class="workspace-switcher-avatar">${escapeHtml(initialsFor(current.name, 'W').slice(0, 2))}</span>
        <span class="workspace-switcher-copy">
          <span class="workspace-switcher-name">${escapeHtml(current.name)}</span>
          <span class="workspace-switcher-role">${escapeHtml(AppState.role)}${current.is_demo ? ' • Sample data' : ''}</span>
        </span>
        <span class="workspace-switcher-chevron" aria-hidden="true">▾</span>
      </button>
      <div class="workspace-menu" id="workspace-menu" role="menu" aria-label="Workspace menu">
        <div class="workspace-menu-label">Workspaces</div>
        <div class="workspace-menu-list">
          ${items || '<div class="workspace-menu-empty">No workspaces available.</div>'}
        </div>
        <div class="workspace-menu-divider"></div>
        <button class="workspace-menu-action" type="button" data-action="create-workspace">
          <span class="workspace-menu-action-icon">＋</span>
          <span>Create workspace</span>
        </button>
        <button class="workspace-menu-action" type="button" data-action="team">
          <span class="workspace-menu-action-icon">👥</span>
          <span>Team & permissions</span>
        </button>
        <button class="workspace-menu-action workspace-menu-signout" type="button" data-action="logout">
          <span class="workspace-menu-action-icon">↩</span>
          <span>Sign out</span>
        </button>
      </div>
    `;
  }

  static handleSwitcherClick(event) {
    const trigger = event.target.closest('#workspace-switcher-trigger');
    if (trigger) {
      event.stopPropagation();
      const switcher = document.getElementById('workspace-switcher');
      const isOpen = switcher.classList.contains('open');
      HeaderComponent.toggleWorkspaceMenu(!isOpen);
      return;
    }

    const workspaceItem = event.target.closest('[data-workspace-id]');
    if (workspaceItem) {
      HeaderComponent.closeWorkspaceMenu();
      const id = parseInt(workspaceItem.dataset.workspaceId, 10);
      if (id && id !== AppState.workspaceId) {
        App.switchWorkspace(id);
      }
      return;
    }

    const action = event.target.closest('[data-action]');
    if (!action) return;
    HeaderComponent.closeWorkspaceMenu();
    if (action.dataset.action === 'create-workspace') {
      HeaderComponent.openCreateWorkspaceModal();
    } else if (action.dataset.action === 'team') {
      window.location.hash = '#team';
    } else if (action.dataset.action === 'logout') {
      App.logout();
    }
  }

  static toggleWorkspaceMenu(open) {
    const switcher = document.getElementById('workspace-switcher');
    const trigger = document.getElementById('workspace-switcher-trigger');
    if (!switcher) return;
    switcher.classList.toggle('open', Boolean(open));
    if (trigger) trigger.setAttribute('aria-expanded', open ? 'true' : 'false');
  }

  static closeWorkspaceMenu() {
    HeaderComponent.toggleWorkspaceMenu(false);
  }

  static openCreateWorkspaceModal() {
    ModalManager.open({
      title: 'Create a workspace',
      contentHtml: `
        <form id="header-create-workspace-form">
          <p class="workspace-modal-note">
            You will become the Owner of the new workspace. CRM data is isolated from your other workspaces.
          </p>
          <div class="form-group">
            <label class="form-label" for="header-new-workspace-name">Workspace name</label>
            <input id="header-new-workspace-name" class="form-input" type="text" maxlength="255" required />
          </div>
          <div id="header-create-workspace-error" class="team-inline-error auth-hidden"></div>
          <div style="display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px;">
            <button class="btn btn-secondary" type="button" onclick="ModalManager.close()">Cancel</button>
            <button id="header-create-workspace-submit" class="btn btn-primary" type="submit">Create workspace</button>
          </div>
        </form>
      `,
    });
    const form = document.getElementById('header-create-workspace-form');
    if (form) form.addEventListener('submit', HeaderComponent.handleCreateWorkspace);
    const input = document.getElementById('header-new-workspace-name');
    if (input) input.focus();
  }

  static async handleCreateWorkspace(event) {
    event.preventDefault();
    const input = document.getElementById('header-new-workspace-name');
    const button = document.getElementById('header-create-workspace-submit');
    const errorBox = document.getElementById('header-create-workspace-error');
    const name = input ? input.value.trim() : '';
    if (!name) return;

    if (button) {
      button.disabled = true;
      button.textContent = 'Creating...';
    }
    if (errorBox) {
      errorBox.textContent = '';
      errorBox.classList.add('auth-hidden');
    }

    try {
      await ApiService.createWorkspace(name);
      const current = await ApiService.getCurrentWorkspace();
      AppState.applyCurrent(current);
      AppState.workspaces = await ApiService.getWorkspaces();
      AppState.members = [];
      App.invalidateWorkspaceCaches();
      try {
        AppState.members = await ApiService.getMembers(AppState.workspaceId);
      } catch (error) {
        AppState.members = [];
      }
      ModalManager.close();
      HeaderComponent.updateUserAndWorkspace();
      window.history.replaceState(null, '', '#mission-control');
      App.handleRoute();
      Toast.show(`Workspace "${name}" created.`, 'success');
    } catch (error) {
      if (errorBox) {
        errorBox.textContent = error.message || 'Unable to create the workspace.';
        errorBox.classList.remove('auth-hidden');
      }
      if (button) {
        button.disabled = false;
        button.textContent = 'Create workspace';
      }
    }
  }

  static renderSearchResults(results, dropdown) {
    if (!results || results.length === 0) {
      dropdown.innerHTML = '<div class="search-empty-state">No results found in this workspace.</div>';
      dropdown.classList.add('active');
      return;
    }

    const grouped = {
      lead: results.filter((r) => r.type === 'lead'),
      company: results.filter((r) => r.type === 'company'),
      opportunity: results.filter((r) => r.type === 'opportunity'),
    };

    let html = '';
    const group = (title, items, badgeClass, badgeLabel) => {
      if (!items.length) return '';
      const rows = items.map((item) => {
        const currentIndex = results.indexOf(item);
        return `
          <div class="search-result-item" data-result-index="${currentIndex}">
            <div class="search-result-info">
              <span class="search-result-title">${escapeHtml(item.title)}</span>
              <span class="search-result-sub">${escapeHtml(item.subtitle)}</span>
            </div>
            <span class="badge ${badgeClass}">${escapeHtml(badgeLabel)}</span>
          </div>
        `;
      }).join('');
      return `<div class="search-result-group-title">${escapeHtml(title)}</div>${rows}`;
    };

    html += group('Decision Makers & Leads', grouped.lead, 'badge-in-conversation', 'Lead');
    html += group('Target Accounts', grouped.company, 'badge-active', 'Account');
    html += group('Active Opportunities', grouped.opportunity, 'badge-connected', 'Opportunity');

    dropdown.innerHTML = html;
    dropdown.classList.add('active');
  }

  static openResult(index) {
    const item = HeaderComponent.searchResults[index];
    const dropdown = document.getElementById('search-dropdown');
    if (dropdown) dropdown.classList.remove('active');
    if (!item || typeof item.route !== 'string') return;
    if (!item.route.startsWith('#')) return;
    window.location.hash = item.route;
  }

  static openDateInfoModal() {
    ModalManager.open({
      title: 'Dashboard date range',
      contentHtml: `
        <p class="workspace-modal-note" style="margin-bottom: 10px;">
          Mission Control currently calculates follow-ups, replies and pipeline counts from the
          workspace's trailing 7-day activity window. Custom date-range filters are not implemented in this slice.
        </p>
        <p class="workspace-modal-note">
          Reports show the current month from stored CRM records and workspace goals.
        </p>
      `,
      footerHtml: '<button class="btn btn-primary" type="button" onclick="ModalManager.close()">Got it</button>',
    });
  }

  static openNotificationsModal() {
    ModalManager.open({
      title: 'Notifications',
      contentHtml: `
        <div class="team-empty-state" style="padding: 24px 12px;">
          <h3>Notifications are not available yet</h3>
          <p>No notification service or message inbox is connected. Action items on Mission Control
          are calculated from workspace CRM records; LinkedIn and email activity are not imported.</p>
        </div>
      `,
      footerHtml: '<button class="btn btn-primary" type="button" onclick="ModalManager.close()">Close</button>',
    });
  }
}

window.HeaderComponent = HeaderComponent;
