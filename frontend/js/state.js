// Shared authenticated application state and small safe-rendering helpers.
function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function currentUserTimezone() {
  return (typeof AppState !== 'undefined' && AppState.user && AppState.user.timezone)
    ? AppState.user.timezone
    : undefined;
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
    timeZone: currentUserTimezone(),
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
    timeZone: currentUserTimezone(),
  });
}

function zonedDateTimeToUtcISO(value, timeZone = currentUserTimezone()) {
  if (!value) return null;
  if (!timeZone) return new Date(value).toISOString();
  try {
    const [datePart, timePart] = value.split('T');
    const [year, month, day] = datePart.split('-').map(Number);
    const [hour, minute, second = '0'] = (timePart || '00:00').split(':');
    const targetUtc = Date.UTC(year, month - 1, day, Number(hour), Number(minute), Number(second));
    const formatter = new Intl.DateTimeFormat('en-US', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hourCycle: 'h23',
    });
    const offsetAt = (utcMs) => {
      const parts = Object.fromEntries(
        formatter.formatToParts(new Date(utcMs))
          .filter((part) => part.type !== 'literal')
          .map((part) => [part.type, Number(part.value)])
      );
      const represented = Date.UTC(
        parts.year,
        parts.month - 1,
        parts.day,
        parts.hour,
        parts.minute,
        parts.second
      );
      return represented - utcMs;
    };
    let utcMs = targetUtc - offsetAt(targetUtc);
    utcMs = targetUtc - offsetAt(utcMs);
    return new Date(utcMs).toISOString();
  } catch (error) {
    return new Date(value).toISOString();
  }
}

function formatDateTimeInput(value) {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  const timeZone = currentUserTimezone();
  if (!timeZone) {
    const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
    return local.toISOString().slice(0, 16);
  }
  try {
    const parts = Object.fromEntries(
      new Intl.DateTimeFormat('en-US', {
        timeZone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hourCycle: 'h23',
      }).formatToParts(date)
        .filter((part) => part.type !== 'literal')
        .map((part) => [part.type, part.value])
    );
    return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
  } catch (error) {
    const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
    return local.toISOString().slice(0, 16);
  }
}

function formatDealValue(value, currency) {
  if (value === null || value === undefined || value === '') return 'Value not recorded';
  const amount = Number(value);
  if (Number.isNaN(amount)) return 'Value not recorded';
  if (!currency) return `${amount.toLocaleString()} (currency not recorded)`;
  try {
    return new Intl.NumberFormat(undefined, {
      style: 'currency',
      currency,
      maximumFractionDigits: 2,
    }).format(amount);
  } catch (error) {
    return `${currency} ${amount.toLocaleString()}`;
  }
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

async function copyTextToClipboard(value) {
  const text = String(value || '');
  if (!text) return false;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (error) {
    // Fall back to a temporary text area when clipboard permissions are absent.
  }
  try {
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    const copied = document.execCommand('copy');
    document.body.removeChild(area);
    return copied;
  } catch (error) {
    return false;
  }
}

async function copyLinkedInUrl(value) {
  const copied = await copyTextToClipboard(value);
  Toast.show(
    copied ? 'LinkedIn URL copied.' : 'Unable to copy the LinkedIn URL.',
    copied ? 'success' : 'error'
  );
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

// Preserve the user's open form and offer an explicit reload when an
// optimistic-concurrency update is rejected.
function expectedVersion(record) {
  return record && record.version !== undefined && record.version !== null
    ? { expected_version: record.version }
    : {};
}

function showVersionConflict(error, reload) {
  const detail = error && error.data && error.data.detail ? error.data.detail : {};
  if (!error || error.status !== 409 || detail.code !== 'version_conflict') {
    return false;
  }
  document.getElementById('version-conflict-banner')?.remove();
  const banner = document.createElement('div');
  banner.id = 'version-conflict-banner';
  banner.style.cssText = 'padding: 10px 12px; margin-bottom: 12px; border-left: 4px solid #F59E0B; background: #FFFBEB; font-size: 11px; color: #92400E;';
  const text = document.createElement('div');
  text.textContent = detail.message || 'This record changed in another session. Reload the latest version before saving.';
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn btn-sm btn-secondary';
  button.style.marginTop = '6px';
  button.textContent = 'Reload latest';
  button.addEventListener('click', () => {
    ModalManager.close();
    if (typeof reload === 'function') reload();
  });
  banner.appendChild(text);
  banner.appendChild(button);

  const modalBody = document.querySelector('#active-modal .card-body');
  if (modalBody) {
    modalBody.prepend(banner);
  } else {
    ModalManager.open({
      title: 'Record changed elsewhere',
      contentHtml: '<p style="font-size: 12px; color: var(--text-muted);">The server has a newer version. Reload it before trying again.</p>',
      footerHtml: '<button type="button" class="btn btn-primary" onclick="window.__conflictReload && window.__conflictReload()">Reload latest</button>',
    });
    window.__conflictReload = () => {
      ModalManager.close();
      if (typeof reload === 'function') reload();
    };
  }
  return true;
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
window.copyTextToClipboard = copyTextToClipboard;
window.copyLinkedInUrl = copyLinkedInUrl;
window.initialsFor = initialsFor;
window.formatMoney = formatMoney;
window.AppState = AppState;
