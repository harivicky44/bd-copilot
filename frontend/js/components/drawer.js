// Slide-over Drawer Manager
class DrawerManager {
  static open({ title, contentHtml, footerHtml = '' }) {
    this.close();

    const backdrop = document.createElement('div');
    backdrop.className = 'drawer-backdrop active';
    backdrop.id = 'active-drawer';

    backdrop.innerHTML = `
      <div class="drawer-panel" onclick="event.stopPropagation()">
        <div class="card-header" style="padding: 18px 24px;">
          <h3 class="card-title" style="font-size: 16px;">${title}</h3>
          <button class="copilot-icon-btn" onclick="DrawerManager.close()">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>
          </button>
        </div>
        <div class="drawer-content-body">
          ${contentHtml}
        </div>
        ${footerHtml ? `<div class="drawer-footer-actions">${footerHtml}</div>` : ''}
      </div>
    `;

    backdrop.addEventListener('click', () => this.close());
    document.body.appendChild(backdrop);
  }

  static close() {
    const existing = document.getElementById('active-drawer');
    if (existing) {
      existing.remove();
    }
  }
}

window.DrawerManager = DrawerManager;
