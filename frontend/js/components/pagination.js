// Shared server-side pagination controls.
class PaginationComponent {
  static render(pagination, pageHandler, sizeHandler) {
    const page = Number(pagination.page || 1);
    const pageSize = Number(pagination.page_size || 25);
    const total = Number(pagination.total || 0);
    const totalPages = Number(pagination.total_pages || 0);
    const lastPage = Math.max(totalPages, 1);
    return `
      <div class="pagination-bar" style="display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding: 12px 14px; border-top: 1px solid var(--border-light);">
        <div style="font-size: 11px; color: var(--text-muted);">
          ${total.toLocaleString()} result${total === 1 ? '' : 's'} · Page ${page} of ${lastPage}
        </div>
        <div style="display: flex; align-items: center; gap: 6px; flex-wrap: wrap;">
          <button class="btn btn-sm btn-secondary" type="button" ${page <= 1 ? 'disabled' : ''} onclick="${pageHandler}(${page - 1})">Previous</button>
          <span class="badge badge-active" style="font-size: 10px;">${page} / ${lastPage}</span>
          <button class="btn btn-sm btn-secondary" type="button" ${page >= lastPage ? 'disabled' : ''} onclick="${pageHandler}(${page + 1})">Next</button>
          <label style="font-size: 11px; color: var(--text-muted); display: flex; align-items: center; gap: 4px; margin-left: 6px;">
            Rows
            <select class="form-select" style="width: 72px; font-size: 11px; padding: 4px 6px;" onchange="${sizeHandler}(this.value)">
              ${[10, 25, 50, 100].map((size) => `<option value="${size}" ${size === pageSize ? 'selected' : ''}>${size}</option>`).join('')}
            </select>
          </label>
        </div>
      </div>
    `;
  }
}

window.PaginationComponent = PaginationComponent;
