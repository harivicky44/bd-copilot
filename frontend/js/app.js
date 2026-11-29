// StressFree BD Copilot - master app controller
class App {
  static componentsInitialized = false;
  static routingBound = false;
  static switchingWorkspace = false;

  static init() {
    Toast.init();

    if (!this.routingBound) {
      window.addEventListener('hashchange', () => {
        if (window.location.hash.startsWith('#invite')) {
          AuthPage.renderInvitation();
          return;
        }
        if (window.location.hash.startsWith('#verify-email')) {
          AuthPage.handleEmailVerificationLink();
          return;
        }
        if (window.location.hash.startsWith('#reset-password')) {
          AuthPage.renderResetPassword(new URLSearchParams(window.location.hash.split('?')[1] || '').get('token') || '');
          return;
        }
        if (!AppState.ready) return;
        AuthPage.hide();
        this.handleRoute();
      });
      window.addEventListener('auth:required', () => this.handleAuthRequired());
      this.routingBound = true;
    }

    this.bootstrap();
  }

  static async bootstrap() {
    const rawHash = window.location.hash || '';
    if (rawHash.startsWith('#invite')) {
      await AuthPage.renderInvitation();
      return;
    }
    if (rawHash.startsWith('#verify-email')) {
      await AuthPage.handleEmailVerificationLink();
      return;
    }
    if (rawHash.startsWith('#reset-password')) {
      AuthPage.renderResetPassword(new URLSearchParams(rawHash.split('?')[1] || '').get('token') || '');
      return;
    }

    AuthPage.renderLoading('Starting your workspace...');
    try {
      try {
        AppState.user = await ApiService.getMe();
      } catch (error) {
        if (error.status === 401) {
          AuthPage.renderLogin();
          return;
        }
        throw error;
      }
      await this.loadWorkspaceAndEnter();
    } catch (error) {
      AuthPage.renderFatalError(error.message || 'Unable to load the application.');
    }
  }

  static async startAfterLogin() {
    AuthPage.renderLoading('Loading your workspaces...');
    try {
      await this.loadWorkspaceAndEnter();
    } catch (error) {
      AuthPage.renderFatalError(error.message || 'Unable to load your workspaces.');
    }
  }

  static async loadWorkspaceAndEnter() {
    AppState.workspaces = await ApiService.getWorkspaces();
    if (!AppState.workspaces.length) {
      AuthPage.renderWorkspaceChooser([], 'Create your first workspace to begin.');
      return;
    }

    try {
      const current = await ApiService.getCurrentWorkspace();
      AppState.applyCurrent(current);
    } catch (error) {
      if (error.status === 409 || error.status === 403) {
        AuthPage.renderWorkspaceChooser(
          AppState.workspaces,
          error.status === 409
            ? 'Choose which workspace to open.'
            : 'Your current workspace is no longer available. Choose another workspace.',
        );
        return;
      }
      throw error;
    }

    try {
      AppState.members = await ApiService.getMembers(AppState.workspaceId);
    } catch (error) {
      AppState.members = [];
    }
    await this.enterApp();
  }

  static async enterApp() {
    AppState.ready = true;
    AuthPage.hide();

    if (!this.componentsInitialized) {
      HeaderComponent.init();
      SidebarComponent.init();
      NovaCopilotComponent.init();
      this.componentsInitialized = true;
    }

    HeaderComponent.updateUserAndWorkspace();
    SidebarComponent.updateActiveNav();

    const path = (window.location.hash || '').replace('#', '').split('?')[0];
    if (!path || path === 'login' || path === 'invite') {
      window.history.replaceState(null, '', '#mission-control');
    }
    this.handleRoute();
  }

  static workspaceContainer() {
    return document.getElementById('route-view') || document.getElementById('main-workspace');
  }

  static handleRoute() {
    if (!AppState.ready || !AppState.currentWorkspace || this.switchingWorkspace) return;

    const rawHash = window.location.hash || '#mission-control';
    const [path, queryString] = rawHash.replace('#', '').split('?');
    const params = Object.fromEntries(new URLSearchParams(queryString || ''));
    const main = document.getElementById('main-workspace');
    if (!main) return;

    if (path === 'invite' || path === 'login') {
      window.history.replaceState(null, '', '#mission-control');
      return this.handleRoute();
    }

    // Every route gets a fresh container. An in-flight request from the
    // previous page can finish later, but it can only write into its now
    // detached container instead of replacing the current page.
    main.innerHTML = '';
    const workspace = document.createElement('div');
    workspace.id = 'route-view';
    workspace.className = 'route-view';
    main.appendChild(workspace);

    switch (path) {
      case 'relationships':
      case 'leads':
        RelationshipsPage.render(workspace, params);
        break;
      case 'accounts':
      case 'companies':
        AccountsPage.render(workspace, params);
        break;
      case 'opportunities':
      case 'pipeline':
        OpportunitiesPage.render(workspace, params);
        break;
      case 'tasks':
        TasksPage.render(workspace, params);
        break;
      case 'intelligence':
      case 'nova-intelligence':
        IntelligencePage.render(workspace, params);
        break;
      case 'reports':
        ReportsPage.render(workspace, params);
        break;
      case 'team':
        TeamPage.render(workspace, params);
        break;
      case 'settings':
        SettingsPage.render(workspace, params);
        break;
      case 'mission-control':
      default:
        MissionControlPage.render(workspace, params);
        break;
    }
    SidebarComponent.updateActiveNav();
  }

  static invalidateWorkspaceCaches() {
    if (window.RelationshipsPage) {
      RelationshipsPage.selectedLeadId = null;
      RelationshipsPage.activeFilterStage = 'all';
      RelationshipsPage.currentTab = 'overview';
      RelationshipsPage.filters = {
        search: '',
        stage: 'all',
        owner_id: '',
        sort_by: 'updated_at',
        sort_dir: 'desc',
      };
    }
    if (window.AccountsPage) {
      AccountsPage.selectedCompanyId = null;
      AccountsPage.currentTab = 'overview';
      AccountsPage.filters = {
        search: '',
        owner_id: '',
        priority: '',
        relationship_status: '',
        sort_by: 'updated_at',
        sort_dir: 'desc',
      };
    }
    if (window.SettingsPage) {
      SettingsPage.resetLinkedInPublishingState();
    }
    if (window.OpportunitiesPage) {
      OpportunitiesPage.currentDetail = null;
      OpportunitiesPage.filters = {
        search: '',
        owner_id: '',
        status: '',
        currency: '',
        sort_by: 'updated_at',
        sort_dir: 'desc',
      };
    }
    if (window.TasksPage) {
      TasksPage.currentTask = null;
      TasksPage.filters = {
        search: '',
        status: '',
        priority: '',
        owner_id: '',
        due: '',
        sort_by: 'due_date',
        sort_dir: 'asc',
      };
    }
    if (window.ReportsPage) ReportsPage.currentPeriod = 'This Month';
    if (window.NovaCopilotComponent) {
      NovaCopilotComponent.resetForWorkspaceChange();
    }
    if (window.TeamPage) TeamPage.clearCache();
  }

  static showWorkspaceTransition(message = 'Switching workspace...') {
    const workspace = document.getElementById('main-workspace');
    if (workspace) {
      workspace.innerHTML = `
        <div class="workspace-transition">
          <div class="auth-spinner"></div>
          <p>${escapeHtml(message)}</p>
        </div>
      `;
    }
  }

  static async switchWorkspace(workspaceId) {
    if (!workspaceId || workspaceId === AppState.workspaceId || this.switchingWorkspace) return;
    this.switchingWorkspace = true;
    this.showWorkspaceTransition();
    try {
      const current = await ApiService.selectWorkspace(workspaceId);
      AppState.applyCurrent(current);
      AppState.workspaces = await ApiService.getWorkspaces();
      this.invalidateWorkspaceCaches();
      try {
        AppState.members = await ApiService.getMembers(AppState.workspaceId);
      } catch (error) {
        AppState.members = [];
      }
      HeaderComponent.updateUserAndWorkspace();
      window.history.replaceState(null, '', '#mission-control');
      this.switchingWorkspace = false;
      this.handleRoute();
      Toast.show(`Switched to ${AppState.currentWorkspace.name}`, 'success');
    } catch (error) {
      Toast.show(error.message || 'Unable to switch workspace.', 'error');
      try {
        AppState.workspaces = await ApiService.getWorkspaces();
        const current = await ApiService.getCurrentWorkspace();
        AppState.applyCurrent(current);
        HeaderComponent.updateUserAndWorkspace();
      } catch (stateError) {
        if (stateError.status === 403 || stateError.status === 409) {
          this.switchingWorkspace = false;
          AuthPage.renderWorkspaceChooser(AppState.workspaces, 'Choose a workspace to continue.');
          return;
        }
      }
      this.switchingWorkspace = false;
      this.handleRoute();
    }
  }

  static async handleWorkspaceArchived() {
    AppState.resetWorkspaceState();
    try {
      AppState.workspaces = await ApiService.getWorkspaces();
    } catch (error) {
      AuthPage.renderLogin('Your session has expired. Sign in again.');
      return;
    }
    AuthPage.renderWorkspaceChooser(AppState.workspaces, 'The workspace was archived. Choose another workspace or create a new one.');
  }

  static handleAuthRequired() {
    if (AuthPage.currentView === 'login') return;
    this.invalidateWorkspaceCaches();
    AppState.resetAll();
    AppState.ready = false;
    AuthPage.renderLogin('Your session expired. Sign in again to continue.');
  }

  static async logout() {
    try {
      await ApiService.logout();
    } catch (error) {
      if (error.status !== 401) {
        Toast.show(error.message || 'Unable to sign out. Please try again.', 'error');
        return;
      }
    }
    ApiService.clearCsrfToken();
    this.invalidateWorkspaceCaches();
    AppState.resetAll();
    AppState.ready = false;
    AuthPage.renderLogin('You have been signed out.');
  }
}

document.addEventListener('DOMContentLoaded', () => {
  App.init();
});

window.App = App;
