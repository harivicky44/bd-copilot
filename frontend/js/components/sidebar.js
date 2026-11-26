// Left Sidebar Component
class SidebarComponent {
  static init() {
    window.addEventListener('hashchange', () => {
      SidebarComponent.updateActiveNav();
    });
    SidebarComponent.updateActiveNav();
  }

  static updateActiveNav() {
    const rawHash = window.location.hash || '#mission-control';
    const pageRoute = rawHash.split('?')[0].replace('#', '') || 'mission-control';

    const links = document.querySelectorAll('.sidebar-nav .nav-link');
    links.forEach(link => {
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
