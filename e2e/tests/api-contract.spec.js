const { test, expect, USERS, WORKSPACES, login } = require('./fixtures');

async function csrfHeader(page) {
  const cookie = (await page.context().cookies()).find((item) => item.name === 'bd_csrf');
  return { 'X-CSRF-Token': cookie.value };
}

async function getJson(page, url) {
  const response = await page.request.get(url);
  expect(response.status(), `${url} should return 200`).toBe(200);
  return response.json();
}

test.describe('Frontend/backend API contract integrity', () => {
  test('all frontend-facing API paths and schemas respond as expected', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const headers = await csrfHeader(page);

    const health = await getJson(page, '/health');
    expect(health.status).toBe('healthy');

    const me = await getJson(page, '/api/auth/me');
    expect(me.email).toBe(USERS.owner.email);
    expect(me).not.toHaveProperty('password_hash');
    expect(me).not.toHaveProperty('hashed_password');

    const workspaces = await getJson(page, '/api/workspaces');
    expect(Array.isArray(workspaces)).toBe(true);
    expect(workspaces.map((workspace) => workspace.name)).toEqual(expect.arrayContaining([
      WORKSPACES.alpha,
      WORKSPACES.beta,
      WORKSPACES.empty,
    ]));
    const alpha = workspaces.find((workspace) => workspace.name === WORKSPACES.alpha);
    const current = await getJson(page, '/api/workspaces/current');
    expect(current.workspace.id).toBe(alpha.id);
    expect(current.permissions).toContain('members.manage');
    expect(current.permissions).toContain('crm.read');

    const members = await getJson(page, `/api/workspaces/${alpha.id}/members`);
    expect(members.length).toBeGreaterThanOrEqual(5);
    expect(members[0]).toEqual(expect.objectContaining({ user_id: expect.any(Number), role: expect.any(String), status: expect.any(String) }));
    const ownerMember = members.find((member) => member.role === 'Owner');
    const memberDetail = await getJson(page, `/api/workspaces/${alpha.id}/members/${ownerMember.user_id}`);
    expect(memberDetail.email).toBe(USERS.owner.email);

    const invitations = await page.request.get(`/api/workspaces/${alpha.id}/invitations`);
    expect(invitations.status()).toBe(200);
    expect(Array.isArray(await invitations.json())).toBe(true);

    const audit = await page.request.get(`/api/workspaces/${alpha.id}/audit?limit=10`);
    expect(audit.status()).toBe(200);
    expect(Array.isArray(await audit.json())).toBe(true);

    const dashboard = await getJson(page, '/api/dashboard?period=This%20Week');
    expect(dashboard).toEqual(expect.objectContaining({
      today_mission: expect.any(Object),
      pipeline_snapshot: expect.any(Array),
      business_goals: expect.any(Array),
      action_items: expect.any(Array),
      morning_brief: expect.any(Object),
    }));

    const leads = await getJson(page, '/api/leads');
    const alice = leads.find((lead) => lead.full_name === 'Alice Alpha');
    expect(alice).toBeTruthy();
    const leadDetail = await getJson(page, `/api/leads/${alice.id}`);
    expect(leadDetail.recent_activities).toEqual(expect.any(Array));
    expect(leadDetail.tasks).toEqual(expect.any(Array));
    expect(leadDetail.opportunities).toEqual(expect.any(Array));

    const companies = await getJson(page, '/api/companies');
    const harbour = companies.find((company) => company.company_name === '1F Alpha Harbour');
    expect(harbour).toBeTruthy();
    const companyDetail = await getJson(page, `/api/companies/${harbour.id}`);
    expect(companyDetail.decision_makers).toEqual(expect.any(Array));
    expect(companyDetail.activities).toEqual(expect.any(Array));

    const activities = await getJson(page, '/api/activities?limit=5');
    expect(Array.isArray(activities)).toBe(true);
    const opportunities = await getJson(page, '/api/opportunities');
    expect(Array.isArray(opportunities)).toBe(true);
    const tasks = await getJson(page, '/api/tasks');
    expect(Array.isArray(tasks)).toBe(true);
    const goals = await getJson(page, '/api/goals');
    expect(Array.isArray(goals)).toBe(true);

    const intelligence = await getJson(page, '/api/intelligence');
    expect(intelligence).toEqual(expect.objectContaining({
      opportunity_radar: expect.any(Array),
      hiring_signals: expect.any(Array),
      smart_recommendations: expect.any(Array),
    }));
    const intelligenceSearch = await getJson(page, '/api/intelligence/search?q=Alpha');
    expect(intelligenceSearch).toEqual(expect.objectContaining({
      ai_interpretation: expect.any(String),
      matched_companies: expect.any(Array),
      matched_leads: expect.any(Array),
    }));
    const signals = await getJson(page, '/api/intelligence/signals');
    expect(Array.isArray(signals)).toBe(true);

    const reports = await getJson(page, '/api/reports');
    expect(reports).toEqual(expect.objectContaining({
      month_overview: expect.any(Object),
      pipeline_funnel: expect.any(Array),
      top_services: expect.any(Array),
      recommendations: expect.any(Array),
    }));
    const settings = await getJson(page, '/api/settings');
    expect(settings.profile.email).toBe(USERS.owner.email);
    expect(settings.business_goals).toEqual(expect.any(Array));
    const search = await getJson(page, '/api/search?q=Alice');
    expect(search.some((result) => result.title.includes('Alice'))).toBe(true);

    const nova = await page.request.post('/api/ai/chat', {
      headers,
      data: { context_page: 'relationships', entity_id: alice.id, prompt_action: 'follow_up' },
    });
    expect(nova.status()).toBe(200);
    expect(await nova.json()).toEqual(expect.objectContaining({
      response_title: expect.any(String),
      content: expect.any(String),
    }));
    for (const [path, payload] of [
      ['/api/ai/outreach', { context_page: 'relationships', entity_id: alice.id, prompt_action: 'follow_up' }],
      ['/api/ai/company', { context_page: 'accounts', entity_id: harbour.id, prompt_action: 'company_intel' }],
      ['/api/ai/report-analysis', {}],
    ]) {
      const response = await page.request.post(path, { headers, data: payload });
      expect(response.status(), `${path} should return 200`).toBe(200);
      expect(await response.json()).toEqual(expect.objectContaining({
        response_title: expect.any(String),
        content: expect.any(String),
      }));
    }

    const timestamp = Date.now();
    const companyResponse = await page.request.post('/api/companies', {
      headers,
      data: { company_name: `1F Contract Co ${timestamp}`, company_code: `C${timestamp}`, country: 'Canada' },
    });
    expect(companyResponse.status()).toBe(200);
    const newCompany = await companyResponse.json();
    const companyUpdate = await page.request.put(`/api/companies/${newCompany.id}`, {
      headers,
      data: { company_code: `U${timestamp}` },
    });
    expect(companyUpdate.status()).toBe(200);

    const leadResponse = await page.request.post('/api/leads', {
      headers,
      data: {
        first_name: 'Contract',
        last_name: 'Lead',
        company_id: newCompany.id,
        designation: 'E2E Contact',
        relationship_stage: 'Prospects',
      },
    });
    expect(leadResponse.status()).toBe(200);
    const newLead = await leadResponse.json();
    const leadUpdate = await page.request.put(`/api/leads/${newLead.id}`, {
      headers,
      data: { relationship_stage: 'Connected' },
    });
    expect(leadUpdate.status()).toBe(200);

    const activityResponse = await page.request.post('/api/activities', {
      headers,
      data: {
        company_id: newCompany.id,
        lead_id: newLead.id,
        activity_type: 'Note',
        channel: 'System',
        subject: 'Contract activity',
        description: 'Contract test activity.',
      },
    });
    expect(activityResponse.status()).toBe(200);

    const taskResponse = await page.request.post('/api/tasks', {
      headers,
      data: { title: 'Contract Task', lead_id: newLead.id, company_id: newCompany.id, status: 'Pending' },
    });
    expect(taskResponse.status()).toBe(200);
    const task = await taskResponse.json();
    const taskUpdate = await page.request.put(`/api/tasks/${task.id}`, {
      headers,
      data: { status: 'Completed' },
    });
    expect(taskUpdate.status()).toBe(200);

    const opportunityResponse = await page.request.post('/api/opportunities', {
      headers,
      data: {
        company_id: newCompany.id,
        lead_id: newLead.id,
        opportunity_type: 'Commercial VFX',
        title: 'Contract Opportunity',
        estimated_value: 1000,
        currency: 'USD',
      },
    });
    expect(opportunityResponse.status()).toBe(200);
    const opportunity = await opportunityResponse.json();
    const opportunityUpdate = await page.request.put(`/api/opportunities/${opportunity.id}`, {
      headers,
      data: { stage: 'Proposal Sent' },
    });
    expect(opportunityUpdate.status()).toBe(200);

    const revenueGoal = goals.find((goal) => goal.goal_key === 'monthly_revenue');
    const goalUpdate = await page.request.put(`/api/goals/${revenueGoal.id}`, {
      headers,
      data: { target_value: 20000 },
    });
    expect(goalUpdate.status()).toBe(200);

    const settingUpdate = await page.request.put('/api/settings/target_markets', {
      headers,
      data: ['United Kingdom', 'Canada'],
    });
    expect(settingUpdate.status()).toBe(200);

    const profileUpdate = await page.request.put('/api/settings/profile', {
      headers,
      data: { designation: 'E2E Contract Owner' },
    });
    expect(profileUpdate.status()).toBe(200);

    const companiesExport = await page.request.get('/api/import-export/export/companies');
    expect(companiesExport.status()).toBe(200);
    expect(companiesExport.headers()['content-type']).toContain('text/csv');
    const leadsExport = await page.request.get('/api/import-export/export/leads');
    expect(leadsExport.status()).toBe(200);
    const reportExport = await page.request.get('/api/import-export/export/reports');
    expect(reportExport.status()).toBe(200);

    const importResponse = await page.request.post('/api/import-export/import/companies', {
      headers,
      multipart: {
        file: {
          name: 'contract.csv',
          mimeType: 'text/csv',
          buffer: Buffer.from('company_name,company_code\n1F Contract Import,CTIM\n', 'utf8'),
        },
      },
    });
    expect(importResponse.status()).toBe(200);
    expect((await importResponse.json()).imported_count).toBe(1);

    for (const [method, path] of [
      ['delete', `/api/opportunities/${opportunity.id}`],
      ['delete', `/api/tasks/${task.id}`],
      ['delete', `/api/leads/${newLead.id}?confirm=true`],
      ['delete', `/api/companies/${newCompany.id}?confirm=true`],
    ]) {
      const response = await page.request[method](path, { headers });
      expect(response.status()).toBe(200);
    }
  });
});
