// StressFree BD Copilot - REST API Client
const API_BASE = '/api';

class ApiService {
  static async request(endpoint, options = {}) {
    const url = `${API_BASE}${endpoint}`;
    const headers = {
      'Content-Type': 'application/json',
      ...options.headers,
    };

    const config = {
      ...options,
      headers,
    };

    try {
      const response = await fetch(url, config);
      if (!response.ok) {
        let errDetail = 'An error occurred';
        try {
          const errData = await response.json();
          errDetail = errData.detail || errData.message || JSON.stringify(errData);
        } catch (e) {
          errDetail = response.statusText;
        }
        throw new Error(errDetail);
      }
      return await response.json();
    } catch (error) {
      console.error(`[API Error] ${endpoint}:`, error);
      throw error;
    }
  }

  // Dashboard
  static getDashboard(period = 'This Week') {
    return this.request(`/dashboard?period=${encodeURIComponent(period)}`);
  }

  // Leads & Relationships
  static getLeads(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.request(`/leads${query ? `?${query}` : ''}`);
  }

  static getLeadDetail(leadId) {
    return this.request(`/leads/${leadId}`);
  }

  static createLead(data) {
    return this.request('/leads', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  static updateLead(leadId, data) {
    return this.request(`/leads/${leadId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    });
  }

  static deleteLead(leadId) {
    return this.request(`/leads/${leadId}`, {
      method: 'DELETE',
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
    return this.request('/companies', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  static updateCompany(companyId, data) {
    return this.request(`/companies/${companyId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    });
  }

  // Activities
  static getActivities(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.request(`/activities${query ? `?${query}` : ''}`);
  }

  static logActivity(data) {
    return this.request('/activities', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  // Opportunities
  static getOpportunities(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.request(`/opportunities${query ? `?${query}` : ''}`);
  }

  static createOpportunity(data) {
    return this.request('/opportunities', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  static updateOpportunity(oppId, data) {
    return this.request(`/opportunities/${oppId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    });
  }

  // Tasks
  static getTasks(params = {}) {
    const query = new URLSearchParams(params).toString();
    return this.request(`/tasks${query ? `?${query}` : ''}`);
  }

  static createTask(data) {
    return this.request('/tasks', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  static updateTask(taskId, data) {
    return this.request(`/tasks/${taskId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    });
  }

  // Goals
  static getGoals() {
    return this.request('/goals');
  }

  static updateGoal(goalId, data) {
    return this.request(`/goals/${goalId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    });
  }

  // Nova Intelligence
  static getIntelligence() {
    return this.request('/intelligence');
  }

  static intelligenceSearch(query) {
    return this.request(`/intelligence/search?q=${encodeURIComponent(query)}`);
  }

  // Reports
  static getReports(period = 'May 1 – May 31, 2025') {
    return this.request(`/reports?period=${encodeURIComponent(period)}`);
  }

  // Settings
  static getSettings() {
    return this.request('/settings');
  }

  static updateSetting(key, data) {
    return this.request(`/settings/${key}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    });
  }

  static updateProfile(data) {
    return this.request('/settings/profile', {
      method: 'PUT',
      body: JSON.stringify(data),
    });
  }

  // AI & Nova Copilot
  static novaChat(payload) {
    return this.request('/ai/chat', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  static novaOutreach(payload) {
    return this.request('/ai/outreach', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  static novaCompany(payload) {
    return this.request('/ai/company', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  // Global Search
  static search(query) {
    return this.request(`/search?q=${encodeURIComponent(query)}`);
  }

  // Import / Export
  static async importFile(type, file) {
    const formData = new FormData();
    formData.append('file', file);
    const response = await fetch(`${API_BASE}/import-export/import/${type}`, {
      method: 'POST',
      body: formData,
    });
    return await response.json();
  }
}

window.ApiService = ApiService;
