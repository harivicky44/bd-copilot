const { test, expect, USERS, WORKSPACES, login } = require('./fixtures');

async function csrfHeader(page) {
  const cookie = (await page.context().cookies()).find((item) => item.name === 'bd_csrf');
  return { 'X-CSRF-Token': cookie.value };
}

async function apiJson(page, url, options = {}) {
  const response = await page.request.get(url, options);
  expect(response.status()).toBe(200);
  return response.json();
}

async function apiPost(page, url, data) {
  const response = await page.request.post(url, {
    headers: await csrfHeader(page),
    data,
  });
  expect(response.status()).toBe(200);
  return response.json();
}

async function expectToast(page, text) {
  await expect(page.locator('.toast', { hasText: text }).last()).toBeVisible();
}

test.describe('Pipeline, task and activity workflows', () => {
  test('opportunity pipeline stage transitions, outcome and archive', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const suffix = Date.now().toString().slice(-7);
    const company = await apiPost(page, '/api/companies', {
      company_name: `P2D Pipeline Company ${suffix}`,
    });
    const lead = await apiPost(page, '/api/leads', {
      first_name: 'P2D',
      last_name: `Pipeline ${suffix}`,
      designation: 'Producer',
      company_id: company.id,
    });
    const title = `P2D Browser Opportunity ${suffix}`;

    await page.goto('/#opportunities');
    await page.getByRole('button', { name: '+ New Opportunity' }).click();
    await page.fill('#opp-form-title', title);
    await page.selectOption('#opp-form-company', String(company.id));
    await page.selectOption('#opp-form-stage', 'Qualification');
    await page.fill('#opp-form-value', '12500');
    await page.selectOption('#opp-form-currency', 'GBP');
    await page.fill('#opp-form-probability', '55');
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'Opportunity created');

    const opportunities = await apiJson(page, '/api/opportunities');
    const opportunity = opportunities.find((item) => item.title === title);
    expect(opportunity).toBeTruthy();
    expect(opportunity.currency).toBe('GBP');

    await page.goto(`/#opportunities?id=${opportunity.id}`);
    await expect(page.locator('#active-modal')).toContainText(title);
    await page.selectOption('#opp-detail-stage', 'Discovery');
    await expectToast(page, 'stage updated');
    await expect(page.locator('#active-modal')).toContainText('Discovery');
    await apiPost(page, `/api/opportunities/${opportunity.id}/stage`, { stage: 'In Discussion' });
    await apiPost(page, `/api/opportunities/${opportunity.id}/stage`, { stage: 'Proposal Sent' });
    await page.goto('/#mission-control');
    await page.goto(`/#opportunities?id=${opportunity.id}`);
    await expect(page.locator('#active-modal')).toContainText('Proposal Sent');
    await page.getByRole('button', { name: 'Mark Won' }).click();
    await page.fill('#outcome-reason', 'Pilot approved in browser test');
    await page.locator('#active-modal form button[type="submit"]').click();
    await expectToast(page, 'marked Won');
    const outcomeDetail = await apiJson(page, `/api/opportunities/${opportunity.id}`);
    expect(outcomeDetail.status).toBe('Won');
    expect(outcomeDetail.estimated_value).toBe(12500);
    expect(outcomeDetail.currency).toBe('GBP');
    expect(outcomeDetail.stage_history.some((event) => event.event_type === 'outcome')).toBe(true);

    await expect(page.locator('#active-modal')).toContainText('Stage & Outcome History');
    await page.getByRole('button', { name: 'Archive' }).click();
    await expect(page.locator('#active-modal')).toContainText('Impact Review');
    await page.getByRole('button', { name: 'Archive Opportunity' }).click();
    await expectToast(page, 'history was preserved');
    expect((await page.request.get(`/api/opportunities/${opportunity.id}`)).status()).toBe(404);
  });

  test('task create, detail, complete, filter and archive', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const suffix = Date.now().toString().slice(-7);
    const company = await apiPost(page, '/api/companies', {
      company_name: `P2D Task Company ${suffix}`,
    });
    const lead = await apiPost(page, '/api/leads', {
      first_name: 'P2D',
      last_name: `Task ${suffix}`,
      designation: 'Producer',
      company_id: company.id,
    });
    const opportunity = await apiPost(page, '/api/opportunities', {
      company_id: company.id,
      lead_id: lead.id,
      opportunity_type: 'Commercial VFX',
      title: `P2D Task Opportunity ${suffix}`,
      stage: 'Qualification',
      status: 'Active',
    });
    const title = `P2D Browser Task ${suffix}`;

    await page.goto('/#tasks');
    await page.getByRole('button', { name: '+ New Task' }).click();
    await page.fill('#task-form-title', title);
    await page.selectOption('#task-form-company', String(company.id));
    await page.selectOption('#task-form-lead', String(lead.id));
    await page.selectOption('#task-form-opportunity', String(opportunity.id));
    await page.fill('#task-form-due', '2026-12-15T10:00');
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'Task created');
    await expect(page.locator('.action-item-row', { hasText: title })).toContainText('P2D Task Company');

    const tasks = await apiJson(page, '/api/tasks');
    const task = tasks.find((item) => item.title === title);
    expect(task).toBeTruthy();
    await page.locator('.action-item-row', { hasText: title }).getByRole('button', { name: 'Complete' }).click();
    await expectToast(page, 'completed');
    const completed = await apiJson(page, `/api/tasks/${task.id}`);
    expect(completed.status).toBe('Completed');
    expect(completed.completed_at).toBeTruthy();

    await page.goto('/#tasks?due=overdue');
    await expect(page.locator('#main-workspace')).toContainText('Tasks');
    await page.goto(`/#tasks?opportunity_id=${opportunity.id}`);
    await expect(page.locator('.action-item-row', { hasText: title })).toBeVisible();
  });

  test('activity edit and archive from a relationship timeline', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const suffix = Date.now().toString().slice(-7);
    const company = await apiPost(page, '/api/companies', {
      company_name: `P2D Activity Company ${suffix}`,
    });
    const lead = await apiPost(page, '/api/leads', {
      first_name: 'P2D',
      last_name: `Activity ${suffix}`,
      designation: 'Producer',
      company_id: company.id,
    });
    const activity = await apiPost(page, '/api/activities', {
      activity_type: 'Call',
      channel: 'Phone',
      subject: `P2D Call ${suffix}`,
      description: 'Initial call notes.',
      company_id: company.id,
      lead_id: lead.id,
      activity_date: '2026-10-10T10:00:00Z',
    });

    await page.goto(`/#relationships?id=${lead.id}`);
    await page.getByRole('button', { name: 'Timeline', exact: true }).click();
    await expect(page.locator('#relationship-tab-content')).toContainText(`P2D Call ${suffix}`);
    await page.locator('#relationship-tab-content').getByRole('button', { name: 'Edit' }).click();
    await page.fill('#activity-edit-description', 'Updated call notes.');
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'Activity updated');
    await expect(page.locator('#relationship-tab-content')).toContainText('Updated call notes.');

    await page.locator('#relationship-tab-content').getByRole('button', { name: 'Delete' }).click();
    await page.getByRole('button', { name: 'Archive Activity' }).click();
    await expectToast(page, 'Activity archived');
    expect((await page.request.get(`/api/activities/${activity.id}`)).status()).toBe(404);
  });
});
