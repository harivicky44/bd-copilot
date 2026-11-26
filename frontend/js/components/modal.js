// Modal Dialog Manager
class ModalManager {
  static open({ title, contentHtml, footerHtml = '', onConfirm = null }) {
    this.close();

    const backdrop = document.createElement('div');
    backdrop.className = 'modal-backdrop active';
    backdrop.id = 'active-modal';

    backdrop.innerHTML = `
      <div class="modal-container" onclick="event.stopPropagation()">
        <div class="card-header">
          <h3 class="card-title">${title}</h3>
          <button class="copilot-icon-btn" onclick="ModalManager.close()">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>
          </button>
        </div>
        <div class="card-body">
          ${contentHtml}
        </div>
        ${footerHtml ? `<div class="card-header" style="justify-content: flex-end; gap: 10px; background: #F8FAFC;">${footerHtml}</div>` : ''}
      </div>
    `;

    backdrop.addEventListener('click', () => this.close());
    document.body.appendChild(backdrop);
  }

  static close() {
    const existing = document.getElementById('active-modal');
    if (existing) {
      existing.remove();
    }
  }
}

window.ModalManager = ModalManager;
