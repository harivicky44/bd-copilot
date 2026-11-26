// Left sidebar navigation and authenticated account footer.
class SidebarComponent {
  static init() {
    window.addEventListener('hashchange', () => {
      SidebarComponent.updateActiveNav();
    });

    const logoutButton = document.getElementById('sidebar-logout-btn');
    if (logoutButton) {
      logoutButton.addEventListener('click', () => App.logout());
    }

    SidebarComponent.updateActiveNav();
  }

  static updateActiveNav() {
    const rawHash = window.location.hash || '#mission-control';
    const pageRoute = rawHash.split('?')[0].replace('#', '') || 'mission-control';

    const links = document.querySelectorAll('.sidebar-nav .nav-link');
    links.forEach((link) => {
      const linkTarget = link.getAttribute('data-route');
      if (linkTarget === pageRoute) {
        link.classList.add('active');
      } else {
        link.classList.remove('active');
      }
    });
  }
}

window.SidebarComponent = SidebarComponent;
