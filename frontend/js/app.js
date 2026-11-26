// StressFree BD Copilot - Master App Controller
class App {
  static init() {
    console.log('[StressFree BD Copilot v1.0] Initializing...');

    // Initialize Global Components
    HeaderComponent.init();
    SidebarComponent.init();
    NovaCopilotComponent.init();
    Toast.init();

    // Setup Hash Routing
    window.addEventListener('hashchange', () => this.handleRoute());
    this.handleRoute();

    // Listen for custom global events
    window.addEventListener('periodChange', (e) => {
      this.handleRoute();
    });
  }

  static handleRoute() {
    const rawHash = window.location.hash || '#mission-control';
    const [path, queryString] = rawHash.replace('#', '').split('?');
    const params = Object.fromEntries(new URLSearchParams(queryString || ''));

    const workspace = document.getElementById('main-workspace');
    if (!workspace) return;

    switch (path) {
      case 'relationships':
      case 'leads':
        RelationshipsPage.render(workspace, params);
        break;
      case 'accounts':
      case 'companies':
        AccountsPage.render(workspace, params);
        break;
      case 'intelligence':
      case 'nova-intelligence':
        IntelligencePage.render(workspace, params);
        break;
      case 'reports':
        ReportsPage.render(workspace, params);
        break;
      case 'settings':
        SettingsPage.render(workspace, params);
        break;
      case 'mission-control':
      default:
        MissionControlPage.render(workspace, params);
        break;
    }
  }
}

document.addEventListener('DOMContentLoaded', () => {
  App.init();
});

window.App = App;
