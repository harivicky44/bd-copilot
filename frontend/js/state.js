// Shared authenticated application state and small safe-rendering helpers.
function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatDateTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function formatDate(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

function formatDateTimeInput(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 16);
}

function provenanceLabel(source) {
  const labels = {
    user_entered: 'User entered',
    imported: 'Imported',
    externally_verified: 'Externally verified',
    system_calculated: 'System calculated',
    legacy_unverified: 'Legacy / unverified',
    demonstration: 'Demonstration data',
  };
  return labels[source] || 'Source not recorded';
}

// Only absolute HTTP(S) URLs are safe to place in href/src attributes.
function safeUrl(value) {
  if (!value) return null;
  try {
    const url = new URL(String(value), window.location.origin);
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return null;
    return url.href;
  } catch (error) {
    return null;
  }
}

function initialsFor(name, fallback = '?') {
  const parts = String(name || '').trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return fallback;
  return (parts[0].charAt(0) + (parts.length > 1 ? parts[parts.length - 1].charAt(0) : '')).toUpperCase();
}

function formatMoney(value) {
  const amount = Number(value || 0);
  return `$${amount.toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
}

// Prevent accidental duplicate submissions from rapid double-clicks. The
// inline form handlers are asynchronous, so the browser's native submit event
// can otherwise fire more than once before a modal closes or a request ends.
function installSubmitGuard() {
  document.addEventListener('submit', (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement)) return;
    if (form.dataset.submitting === 'true') {
      event.preventDefault();
      event.stopImmediatePropagation();
      return;
    }
    form.dataset.submitting = 'true';
    const button = form.querySelector('button[type="submit"]');
    if (button) {
      button.dataset.originalLabel = button.textContent;
      button.disabled = true;
      button.textContent = 'Saving...';
    }
    window.setTimeout(() => {
      form.dataset.submitting = 'false';
      if (button && button.isConnected) {
        button.disabled = false;
        if (button.dataset.originalLabel) button.textContent = button.dataset.originalLabel;
      }
    }, 1500);
  }, true);
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', installSubmitGuard);
} else {
  installSubmitGuard();
}

class AppState {
  static user = null;
  static workspaces = [];
  static currentWorkspace = null;
  static role = null;
  static permissions = new Set();
  static members = [];
  static ready = false;

  static get isAuthenticated() {
    return Boolean(this.user);
  }

  static get workspaceId() {
    return this.currentWorkspace ? this.currentWorkspace.id : null;
  }

  static get isViewer() {
    return this.role === 'Viewer';
  }

  static get canCreateCrm() {
    return this.can('crm.create');
  }

  static get canWriteCrm() {
    return this.role !== 'Viewer';
  }

  static get canManageSettings() {
    return this.can('settings.manage');
  }

  static can(permission) {
    return this.permissions.has(permission);
  }

  static resetWorkspaceState() {
    this.currentWorkspace = null;
    this.role = null;
    this.permissions = new Set();
    this.members = [];
    this.ready = false;
  }

  static resetAll() {
    this.user = null;
    this.workspaces = [];
    this.resetWorkspaceState();
  }

  static applyCurrent(current) {
    this.currentWorkspace = current.workspace;
    this.role = current.role;
    this.permissions = new Set(current.permissions || []);
  }

  static memberName(userId) {
    if (!userId) return 'Unassigned';
    const member = this.members.find((item) => item.user_id === userId);
    return member ? member.name : `User #${userId}`;
  }

  static get activeMembers() {
    return this.members.filter((member) => member.status === 'active');
  }

  static canEditRecord(record) {
    if (!record) return false;
    if (this.can('crm.update')) return true;
    if (this.role !== 'Member' || !this.user) return false;
    return (
      record.created_by_user_id === this.user.id ||
      record.owner_id === this.user.id
    );
  }

  static async refreshWorkspaceState() {
    this.workspaces = await ApiService.getWorkspaces();
    const current = await ApiService.getCurrentWorkspace();
    this.applyCurrent(current);
    try {
      this.members = await ApiService.getMembers(this.workspaceId);
    } catch (error) {
      this.members = [];
    }
    return current;
  }

  static async refreshWorkspacesOnly() {
    this.workspaces = await ApiService.getWorkspaces();
    return this.workspaces;
  }
}

window.escapeHtml = escapeHtml;
window.formatDateTime = formatDateTime;
window.formatDate = formatDate;
window.safeUrl = safeUrl;
window.initialsFor = initialsFor;
window.formatMoney = formatMoney;
window.AppState = AppState;
