// StressFree BD Copilot - authenticated REST API client
const API_BASE = '/api';
const UNSAFE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

class ApiError extends Error {
  constructor(message, status = 0, data = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
  }
}

class ApiService {
  static csrfToken = null;

  static items(result) {
    return Array.isArray(result) ? result : (result && Array.isArray(result.items) ? result.items : []);
  }

  static getCookie(name) {
    if (!document.cookie) return null;
    const prefix = `${name}=`;
    const row = document.cookie.split('; ').find((entry) => entry.startsWith(prefix));
    return row ? decodeURIComponent(row.slice(prefix.length)) : null;
  }

  static getCsrfToken() {
    return this.csrfToken || this.getCookie('bd_csrf');
  }

  static setCsrfToken(token) {
    this.csrfToken = token || null;
  }

  static clearCsrfToken() {
    this.csrfToken = null;
  }

  static _errorMessage(data, fallback) {
    if (!data) return fallback;
    const detail = data.detail ?? data.message;
    if (Array.isArray(detail)) {
      return detail.map((item) => item.msg || item.message || JSON.stringify(item)).join('; ');
    }
    if (typeof detail === 'string' && detail) return detail;
    if (detail && typeof detail === 'object') {
      if (typeof detail.message === 'string' && detail.message) return detail.message;
      if (typeof detail.detail === 'string' && detail.detail) return detail.detail;
    }
    if (typeof data.message === 'string' && data.message) return data.message;
    return fallback;
  }

  static async request(endpoint, options = {}) {
    const url = `${API_BASE}${endpoint}`;
    const { suppressAuthEvent = false, headers: optionHeaders, ...fetchOptions } = options;
    const method = (fetchOptions.method || 'GET').toUpperCase();
    const isFormData = fetchOptions.body instanceof FormData;
    const headers = { ...(optionHeaders || {}) };

    if (fetchOptions.body && !isFormData) {
      headers['Content-Type'] = 'application/json';
    }
    if (UNSAFE_METHODS.has(method)) {
      const csrf = ApiService.getCsrfToken();
      if (csrf) headers['X-CSRF-Token'] = csrf;
    }

    let response;
    try {
      response = await fetch(url, {
        ...fetchOptions,
        method,
        headers,
        credentials: 'include',
      });
    } catch (networkError) {
      throw new ApiError('Unable to reach the server. Check that the application is running.', 0);
    }

    let data = null;
    const contentType = response.headers.get('content-type') || '';
    if (response.status !== 204) {
      try {
        data = contentType.includes('application/json') ? await response.json() : await response.text();
      } catch (parseError) {
        data = null;
      }
    }

    if (!response.ok) {
      const message = ApiService._errorMessage(
        typeof data === 'object' ? data : null,
        response.statusText || 'Request failed',
      );
      const error = new ApiError(message, response.status, data);
      if (response.status === 401 && !suppressAuthEvent) {
        window.dispatchEvent(new CustomEvent('auth:required', { detail: { message } }));
      }
      throw error;
    }
    return data;
  }

  // Authentication and sessions
  static login(email, password) {
    return this.request('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
      suppressAuthEvent: true,
    });
  }

  static getMe(options = {}) {
    return this.request('/auth/me', { suppressAuthEvent: true, ...options });
  }

  static logout() {
    return this.request('/auth/logout', { method: 'POST' });
  }

  static rotateSession() {
    return this.request('/auth/session/rotate', { method: 'POST' }).then((result) => {
      this.setCsrfToken(result.csrf_token);
      return result;
    });
  }

  static changePassword(currentPassword, newPassword, confirmPassword) {
    return this.request('/auth/password', {
      method: 'POST',
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      }),
      suppressAuthEvent: true,
    });
  }

  static revokeOtherSessions() {
    return this.request('/auth/sessions/revoke-others', { method: 'POST' });
  }

  static requestEmailVerification() {
    return this.request('/auth/email-verification/request', { method: 'POST' });
  }

  static confirmEmailVerification(token) {
    return this.request('/auth/email-verification/confirm', {
      method: 'POST',
      body: JSON.stringify({ token }),
      suppressAuthEvent: true,
    });
  }

  static requestEmailChange(newEmail, currentPassword) {
    return this.request('/auth/email-change/request', {
      method: 'POST',
      body: JSON.stringify({
        new_email: newEmail,
        current_password: currentPassword,
      }),
    });
  }

  static requestPasswordReset(email) {
    return this.request('/auth/password-reset/request', {
      method: 'POST',
      body: JSON.stringify({ email }),
      suppressAuthEvent: true,
    });
  }

  static confirmPasswordReset(token, newPassword, confirmPassword) {
    return this.request('/auth/password-reset/confirm', {
      method: 'POST',
      body: JSON.stringify({
        token,
        new_password: newPassword,
        confirm_password: confirmPassword,
      }),
      suppressAuthEvent: true,
    });
  }

  static async download(endpoint) {
    const response = await fetch(`${API_BASE}${endpoint}`, {
      method: 'GET',
      credentials: 'include',
      headers: {},
    });
    if (!response.ok) {
      let data = null;
      try {
        data = await response.json();
      } catch (error) {
        data = null;
      }
      const message = ApiService._errorMessage(data, response.statusText || 'Download failed');
      if (response.status === 401) {
        window.dispatchEvent(new CustomEvent('auth:required', { detail: { message } }));
      }
      throw new ApiError(message, response.status, data);
    }
    const disposition = response.headers.get('content-disposition') || '';
    const match = disposition.match(/filename="?([^";]+)"?/i);
    return {
      blob: await response.blob(),
      filename: match ? match[1] : 'download.zip',
    };
  }

  static requestWorkspaceExport() {
    return this.request('/exports/workspace', { method: 'POST' });
  }

  static requestAccountExport() {
    return this.request('/exports/account', { method: 'POST' });
  }

  static getExports() {
    return this.request('/exports');
  }

  static getExport(exportId) {
    return this.request(`/exports/${encodeURIComponent(exportId)}`);
  }

  static downloadExport(exportId) {
    return this.download(`/exports/${encodeURIComponent(exportId)}/download`);
  }

  static cancelExport(exportId) {
    return this.request(`/exports/${encodeURIComponent(exportId)}`, { method: 'DELETE' });
  }

  static getWorkspaceDeletionPreview() {
    return this.request('/data-lifecycle/workspace/deletion/preview');
  }

  static requestWorkspaceDeletion(payload) {
    return this.request('/data-lifecycle/workspace/deletion/request', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  static cancelWorkspaceDeletion(workspaceId) {
    return this.request(`/data-lifecycle/workspaces/${workspaceId}/deletion/cancel`, {
      method: 'POST',
    });
  }

  static getAccountDeletionPreview() {
    return this.request('/data-lifecycle/account/deletion/preview');
  }

  static requestAccountDeletion(payload) {
    return this.request('/data-lifecycle/account/deletion/request', {
      method: 'POST',
      body: JSON.stringify(payload),
      suppressAuthEvent: true,
    });
  }

  // Workspaces and team
  static getWorkspaces() {
    return this.request('/workspaces');
  }

  static createWorkspace(name) {
    return this.request('/workspaces', {
      method: 'POST',
      body: JSON.stringify({ name }),
    });
  }

  static getCurrentWorkspace() {
    return this.request('/workspaces/current');
  }

  static selectWorkspace(workspaceId) {
    return this.request(`/workspaces/${workspaceId}/select`, { method: 'POST' });
  }

  static archiveWorkspace(workspaceId) {
    return this.request(`/workspaces/${workspaceId}/archive`, { method: 'POST' });
  }

  static getMembers(workspaceId) {
    return this.request(`/workspaces/${workspaceId}/members`);
  }

  static getMember(workspaceId, userId) {
    return this.request(`/workspaces/${workspaceId}/members/${userId}`);
  }

  static updateMember(workspaceId, userId, data) {
    return this.request(`/workspaces/${workspaceId}/members/${userId}`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    });
  }

  static removeMember(workspaceId, userId) {
    return this.request(`/workspaces/${workspaceId}/members/${userId}`, { method: 'DELETE' });
  }

  static transferOwnership(workspaceId, userId) {
    return this.request(`/workspaces/${workspaceId}/transfer-ownership`, {
      method: 'POST',
      body: JSON.stringify({ user_id: userId }),
    });
  }

  static getAudit(workspaceId, params = {}) {
    const normalized = typeof params === 'number' ? { limit: params } : params;
    const query = new URLSearchParams(
      Object.entries(normalized).filter(([, value]) => value !== '' && value !== null && value !== undefined)
    ).toString();
    return this.request(`/workspaces/${workspaceId}/audit${query ? `?${query}` : ''}`);
  }

  // Invitations
  static getInvitations(workspaceId) {
    return this.request(`/workspaces/${workspaceId}/invitations`);
  }

  static createInvitation(workspaceId, email, role) {
    return this.request(`/workspaces/${workspaceId}/invitations`, {
      method: 'POST',
      body: JSON.stringify({ email, role }),
    });
  }

  static revokeInvitation(workspaceId, invitationId) {
    return this.request(`/workspaces/${workspaceId}/invitations/${invitationId}/revoke`, {
      method: 'POST',
    });
  }

  static resendInvitation(workspaceId, invitationId) {
    return this.request(`/workspaces/${workspaceId}/invitations/${invitationId}/resend`, {
      method: 'POST',
    });
  }

  static acceptInvitation(payload) {
    return this.request('/invitations/accept', {
      method: 'POST',
      body: JSON.stringify(payload),
      suppressAuthEvent: true,
    });
  }

  // Dashboard
  static getDashboard(period = 'This Week', startDate = null, endDate = null) {
    const query = new URLSearchParams();
    query.set('period', period);
    if (startDate && endDate) {
      query.set('start_date', startDate);
      query.set('end_date', endDate);
    }
    return this.request(`/dashboard?${query.toString()}`);
  }

  // Leads & Relationships
  static getLeads(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.request(`/leads${query ? `?${query}` : ''}`);
  }

  static getLeadSummary() {
    return this.request('/leads/summary');
  }

  static getLeadDetail(leadId) {
    return this.request(`/leads/${leadId}`);
  }

  static createLead(data) {
    return this.request('/leads', { method: 'POST', body: JSON.stringify(data) });
  }

  static updateLead(leadId, data) {
    return this.request(`/leads/${leadId}`, { method: 'PUT', body: JSON.stringify(data) });
  }

  static deleteLead(leadId, confirm = false) {
    return this.request(`/leads/${leadId}${confirm ? '?confirm=true' : ''}`, { method: 'DELETE' });
  }

  static getLeadDeletionImpact(leadId) {
    return this.request(`/leads/${leadId}/deletion-impact`);
  }

  static checkLeadDuplicates(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.request(`/leads/duplicates${query ? `?${query}` : ''}`);
  }

  static addLeadNote(leadId, text) {
    return this.request(`/leads/${leadId}/notes`, {
      method: 'POST',
      body: JSON.stringify({ text }),
    });
  }

  // Companies & Accounts
  static getCompanies(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.request(`/companies${query ? `?${query}` : ''}`);
  }

  static getCompanyDetail(companyId) {
    return this.request(`/companies/${companyId}`);
  }

  static createCompany(data) {
    return this.request('/companies', { method: 'POST', body: JSON.stringify(data) });
  }

  static updateCompany(companyId, data) {
    return this.request(`/companies/${companyId}`, { method: 'PUT', body: JSON.stringify(data) });
  }

  static deleteCompany(companyId, confirm = false) {
    return this.request(`/companies/${companyId}${confirm ? '?confirm=true' : ''}`, { method: 'DELETE' });
  }

  static getCompanyDeletionImpact(companyId) {
    return this.request(`/companies/${companyId}/deletion-impact`);
  }

  static checkCompanyDuplicates(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.request(`/companies/duplicates${query ? `?${query}` : ''}`);
  }

  static addCompanyNote(companyId, text) {
    return this.request(`/companies/${companyId}/notes`, {
      method: 'POST',
      body: JSON.stringify({ text }),
    });
  }

  // Activities
  static getActivities(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.request(`/activities${query ? `?${query}` : ''}`);
  }

  static logActivity(data) {
    return this.request('/activities', { method: 'POST', body: JSON.stringify(data) });
  }

  static getActivityDetail(activityId) {
    return this.request(`/activities/${activityId}`);
  }

  static updateActivity(activityId, data) {
    return this.request(`/activities/${activityId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    });
  }

  static deleteActivity(activityId) {
    return this.request(`/activities/${activityId}`, { method: 'DELETE' });
  }

  // Opportunities
  static getOpportunities(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.request(`/opportunities${query ? `?${query}` : ''}`);
  }

  static getOpportunityDetail(oppId) {
    return this.request(`/opportunities/${oppId}`);
  }

  static createOpportunity(data) {
    return this.request('/opportunities', { method: 'POST', body: JSON.stringify(data) });
  }

  static updateOpportunity(oppId, data) {
    return this.request(`/opportunities/${oppId}`, { method: 'PUT', body: JSON.stringify(data) });
  }

  static transitionOpportunityStage(oppId, data) {
    return this.request(`/opportunities/${oppId}/stage`, {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  static recordOpportunityOutcome(oppId, data) {
    return this.request(`/opportunities/${oppId}/outcome`, {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  static getOpportunityDeletionImpact(oppId) {
    return this.request(`/opportunities/${oppId}/deletion-impact`);
  }

  static deleteOpportunity(oppId) {
    return this.request(`/opportunities/${oppId}`, { method: 'DELETE' });
  }

  // Tasks
  static getTasks(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.request(`/tasks${query ? `?${query}` : ''}`);
  }

  static getTaskDetail(taskId) {
    return this.request(`/tasks/${taskId}`);
  }

  static createTask(data) {
    return this.request('/tasks', { method: 'POST', body: JSON.stringify(data) });
  }

  static updateTask(taskId, data) {
    return this.request(`/tasks/${taskId}`, { method: 'PUT', body: JSON.stringify(data) });
  }

  static deleteTask(taskId) {
    return this.request(`/tasks/${taskId}`, { method: 'DELETE' });
  }

  // Goals
  static getGoals(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.request(`/goals${query ? `?${query}` : ''}`);
  }

  static createGoal(data) {
    return this.request('/goals', { method: 'POST', body: JSON.stringify(data) });
  }

  static getGoalDetail(goalId) {
    return this.request(`/goals/${goalId}`);
  }

  static updateGoal(goalId, data) {
    return this.request(`/goals/${goalId}`, { method: 'PUT', body: JSON.stringify(data) });
  }

  static archiveGoal(goalId) {
    return this.request(`/goals/${goalId}`, { method: 'DELETE' });
  }

  static restoreCompany(companyId) {
    return this.request(`/companies/${companyId}/restore`, { method: 'POST' });
  }

  static restoreLead(leadId) {
    return this.request(`/leads/${leadId}/restore`, { method: 'POST' });
  }

  static restoreOpportunity(opportunityId) {
    return this.request(`/opportunities/${opportunityId}/restore`, { method: 'POST' });
  }

  static restoreTask(taskId) {
    return this.request(`/tasks/${taskId}/restore`, { method: 'POST' });
  }

  static restoreActivity(activityId) {
    return this.request(`/activities/${activityId}/restore`, { method: 'POST' });
  }

  static restoreGoal(goalId) {
    return this.request(`/goals/${goalId}/restore`, { method: 'POST' });
  }

  static restoreSignal(signalId) {
    return this.request(`/intelligence/signals/${signalId}/restore`, { method: 'POST' });
  }

  // Nova Intelligence
  static getIntelligence() {
    return this.request('/intelligence');
  }

  static getSignals(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.request(`/intelligence/signals${query ? `?${query}` : ''}`);
  }

  static intelligenceSearch(query) {
    return this.request(`/intelligence/search?q=${encodeURIComponent(query)}`);
  }

  // Reports
  static getReports(period = 'This Month', startDate = null, endDate = null) {
    const query = new URLSearchParams();
    query.set('period', period);
    if (startDate && endDate) {
      query.set('start_date', startDate);
      query.set('end_date', endDate);
    }
    return this.request(`/reports?${query.toString()}`);
  }

  // Settings
  static getSettings() {
    return this.request('/settings');
  }

  static updateSetting(key, data) {
    return this.request(`/settings/${key}`, { method: 'PUT', body: JSON.stringify(data) });
  }

  static updateProfile(data) {
    return this.request('/settings/profile', { method: 'PUT', body: JSON.stringify(data) });
  }

  // AI & Nova Copilot
  static novaChat(payload) {
    return this.request('/ai/chat', { method: 'POST', body: JSON.stringify(payload) });
  }

  static novaOutreach(payload) {
    return this.request('/ai/outreach', { method: 'POST', body: JSON.stringify(payload) });
  }

  static async novaStream(payload, onEvent, options = {}) {
    const headers = { 'Content-Type': 'application/json' };
    const csrf = this.getCsrfToken();
    if (csrf) headers['X-CSRF-Token'] = csrf;

    let response;
    try {
      response = await fetch(`${API_BASE}/ai/chat/stream`, {
        method: 'POST',
        headers,
        credentials: 'include',
        body: JSON.stringify(payload),
        signal: options.signal,
      });
    } catch (error) {
      if (error.name === 'AbortError') throw error;
      throw new ApiError('Unable to reach the server. Check that the application is running.', 0);
    }

    if (!response.ok) {
      let data = null;
      try {
        data = await response.json();
      } catch (error) {
        data = null;
      }
      const message = this._errorMessage(data, response.statusText || 'Nova streaming failed');
      if (response.status === 401) {
        window.dispatchEvent(new CustomEvent('auth:required', { detail: { message } }));
      }
      throw new ApiError(message, response.status, data);
    }

    const reader = response.body?.getReader();
    if (!reader) {
      throw new ApiError('Streaming is not supported by this browser.', 0);
    }
    const decoder = new TextDecoder();
    let buffer = '';
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let boundary = buffer.indexOf('\n\n');
        while (boundary >= 0) {
          const block = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          const dataLines = block
            .split('\n')
            .filter((line) => line.startsWith('data:'))
            .map((line) => line.slice(5).trimStart());
          if (dataLines.length) {
            try {
              onEvent(JSON.parse(dataLines.join('\n')));
            } catch (error) {
              // Ignore malformed transport fragments; the next server event is authoritative.
            }
          }
          boundary = buffer.indexOf('\n\n');
        }
      }
    } finally {
      try {
        reader.releaseLock();
      } catch (error) {
        // Reader may already be closed by an abort.
      }
    }
  }

  static novaCompany(payload) {
    return this.request('/ai/company', { method: 'POST', body: JSON.stringify(payload) });
  }

  static getAIProviders() {
    return this.request('/ai/providers');
  }

  static updateAIProvider(providerKey, payload) {
    return this.request(`/ai/providers/${encodeURIComponent(providerKey)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  }

  static deleteAIProviderCredential(providerKey) {
    return this.request(`/ai/providers/${encodeURIComponent(providerKey)}/credential`, {
      method: 'DELETE',
    });
  }

  static verifyAIProvider(providerKey, model = null) {
    const query = model ? `?model=${encodeURIComponent(model)}` : '';
    return this.request(
      `/ai/providers/${encodeURIComponent(providerKey)}/verify${query}`,
      { method: 'POST' },
    );
  }

  static validateAISelection(payload) {
    return this.request('/ai/selection/validate', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  static previewAIContext(payload) {
    return this.request('/ai/context/preview', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  static updateAIContextPolicy(providerKey, payload) {
    return this.request(`/ai/context-policies/${encodeURIComponent(providerKey)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  }

  static revokeAIContextPolicy(providerKey) {
    return this.request(`/ai/context-policies/${encodeURIComponent(providerKey)}`, {
      method: 'DELETE',
    });
  }

  static getAIEvaluations() {
    return this.request('/ai/evaluations');
  }

  static runAIEvaluation(payload) {
    return this.request('/ai/evaluations/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  static reencryptAICredentials() {
    return this.request('/ai/encryption/reencrypt', { method: 'POST' });
  }

  static getAIUsage() {
    return this.request('/ai/usage');
  }

  static updateAIUsagePolicy(payload) {
    return this.request('/ai/usage-policy', {
      method: 'PUT',
      body: JSON.stringify(payload),
    });
  }

  // LinkedIn OpenID Connect (own member account only)
  static getLinkedInStatus() {
    return this.request('/integrations/linkedin/status');
  }

  static startLinkedInConnect(payload) {
    return this.request('/integrations/linkedin/connect', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  static getLinkedInProfile() {
    return this.request('/integrations/linkedin/profile');
  }

  static disconnectLinkedIn() {
    return this.request('/integrations/linkedin/connection', { method: 'DELETE' });
  }

  static getLinkedInPublishingStatus() {
    return this.request('/integrations/linkedin/publishing/status');
  }

  static authorizeLinkedInPublishing(payload) {
    return this.request('/integrations/linkedin/publishing/authorize', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  static publishLinkedInPost(payload) {
    return this.request('/integrations/linkedin/publishing/posts', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  static getLinkedInPublishingHistory() {
    return this.request('/integrations/linkedin/publishing/history');
  }

  static removeLinkedInPublishingPermission() {
    return this.request('/integrations/linkedin/publishing/remove', { method: 'POST' });
  }

  static generateLinkedInPostDraft(payload) {
    return this.request('/integrations/linkedin/publishing/draft', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  // Global Search
  static search(query) {
    return this.request(`/search?q=${encodeURIComponent(query)}`);
  }

  // Import / Export
  static importFile(type, file, { preview = false, allowDuplicates = false } = {}) {
    const formData = new FormData();
    formData.append('file', file);
    const query = new URLSearchParams();
    if (preview) query.set('preview', 'true');
    if (allowDuplicates) query.set('allow_duplicates', 'true');
    const suffix = query.toString();
    return this.request(`/import-export/import/${type}${suffix ? `?${suffix}` : ''}`, {
      method: 'POST',
      body: formData,
    });
  }
}

window.ApiError = ApiError;
window.ApiService = ApiService;
