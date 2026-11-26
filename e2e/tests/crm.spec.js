const { test, expect, USERS, WORKSPACES, login, switchWorkspace, capture } = require('./fixtures');

async function csrfHeader(page) {
  const cookie = (await page.context().cookies()).find((item) => item.name === 'bd_csrf');
  return { 'X-CSRF-Token': cookie.value };
}

async function apiJson(page, url, options = {}) {
  const response = await page.request.get(url, options);
  expect(response.status()).toBe(200);
  return response.json();
}

async function expectToast(page, text) {
  await expect(page.locator('.toast', { hasText: text }).last()).toBeVisible();
}

test.describe('CRM workspace verification', () => {
  test('Mission Control loads real goals and completes a newly created task', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#mission-control');
    await expect(page.locator('#main-workspace')).toContainText('Good morning, Olivia!');
    await expect(page.locator('#main-workspace')).toContainText('Revenue Target');
    await expect(page.locator('#main-workspace')).toContainText('Overdue Follow-ups');
    await capture(page, '11-mission-control');

    const title = '1F Browser Mission Task';
    await page.locator('.card', { hasText: 'ACTION ITEMS' }).getByRole('button', { name: '+ Add' }).click();
    await page.fill('#task-title', title);
    await page.locator('#new-task-form button[type="submit"]').click();
    await expectToast(page, 'Task created');

    let tasks = await apiJson(page, '/api/tasks');
    const created = tasks.find((task) => task.title === title);
    expect(created).toBeTruthy();
    expect(created.status).toBe('Pending');

    await page.getByRole('link', { name: 'View All Tasks' }).click();
    const row = page.locator('.action-item-row', { hasText: title });
    await row.getByRole('button', { name: 'Done' }).click();
    await expectToast(page, 'completed');
    tasks = await apiJson(page, '/api/tasks');
    expect(tasks.find((task) => task.title === title).status).toBe('Completed');
  });

  test('Relationships supports filters, search, lead creation and record workflows', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#relationships');
    await expect(page.locator('.master-list-panel')).toContainText('Alice Alpha');
    await page.locator('.master-list-panel input[placeholder="Search leads..."]').fill('Alice');
    await expect(page.locator('.master-items-scroll .master-item-row:visible', { hasText: 'Alice Alpha' })).toBeVisible();
    await expect(page.locator('.master-items-scroll .master-item-row:visible', { hasText: 'Adam Alpha' })).toHaveCount(0);
    await page.locator('.master-list-panel input[placeholder="Search leads..."]').fill('');

    await page.locator('.filter-pill-btn', { hasText: 'In Conversation' }).click();
    await expect(page.locator('.master-items-scroll')).toContainText('Alice Alpha');
    await expect(page.locator('.master-items-scroll')).not.toContainText('Adam Alpha');
    await page.locator('.filter-pill-btn', { hasText: 'All (' }).click();

    const leadName = '1F Browser Lead';
    await page.locator('.master-list-panel').getByRole('button', { name: '+ New' }).click();
    await page.fill('#lead-fn', 'Browser');
    await page.fill('#lead-ln', 'Lead');
    await page.selectOption('#lead-comp-id', { label: '1F Alpha Harbour' });
    await page.fill('#lead-desig', 'E2E Producer');
    await page.fill('#lead-email', 'browser.lead@e2e.test');
    await page.locator('#lead-linkedin').fill('https://www.linkedin.com/in/browser-lead-e2e');
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'created');
    await expect(page.locator('.lead-title-name')).toHaveText('Browser Lead');

    let leads = await apiJson(page, '/api/leads');
    const lead = leads.find((item) => item.full_name === 'Browser Lead');
    expect(lead).toBeTruthy();
    expect(lead.company_name).toBe('1F Alpha Harbour');

    await page.locator('.lead-status-control-box select').selectOption('Connected');
    await expectToast(page, 'Stage updated');
    leads = await apiJson(page, '/api/leads');
    expect(leads.find((item) => item.id === lead.id).relationship_stage).toBe('Connected');

    await page.getByRole('button', { name: 'Notes' }).click();
    await page.getByRole('button', { name: 'Edit Notes' }).click();
    await page.fill('#lead-notes-input', 'Browser note saved through the UI.');
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'Notes saved');

    await page.getByRole('button', { name: 'Overview' }).click();
    await page.getByRole('button', { name: '+ Log Activity' }).click();
    await page.selectOption('#act-type', 'Meeting');
    await page.fill('#act-subject', 'Browser activity');
    await page.fill('#act-desc', 'Activity created by the browser suite.');
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'Activity logged');
    const detail = await apiJson(page, `/api/leads/${lead.id}`);
    expect(detail.recent_activities.some((activity) => activity.subject === 'Browser activity')).toBe(true);

    await page.getByRole('button', { name: /Tasks/ }).click();
    await page.getByRole('button', { name: '+ Add Task' }).click();
    await page.fill('#lead-task-title', '1F Browser Lead Task');
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'Task created');

    await page.getByRole('button', { name: /Opportunities/ }).click();
    await page.getByRole('button', { name: '+ Add Opportunity' }).click();
    await page.fill('#opp-title', '1F Browser Lead Opportunity');
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'Opportunity created');

    await page.locator('#global-search-input').fill('Browser Lead');
    await expect(page.locator('#search-dropdown.active')).toBeVisible();
    await page.locator('.search-result-item', { hasText: 'Browser Lead' }).first().click();
    await expect(page.locator('.lead-title-name')).toHaveText('Browser Lead');
  });

  test('Accounts supports account tabs, company edits and opportunity creation', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#accounts');
    await expect(page.locator('.master-list-panel')).toContainText('1F Alpha Harbour');
    await page.locator('.master-list-panel input[placeholder="Search accounts..."]').fill('Harbour');
    await expect(page.locator('.master-items-scroll')).toContainText('1F Alpha Harbour');
    await expect(page.locator('.master-items-scroll .master-item-row:visible', { hasText: '1F Alpha Northlight' })).toHaveCount(0);
    await page.locator('.master-list-panel input[placeholder="Search accounts..."]').fill('');

    await page.locator('.master-list-panel').getByRole('button', { name: '+ New' }).click();
    await page.fill('#new-comp-name', '1F Browser Account');
    await page.fill('#new-comp-code', 'BRW1');
    await page.selectOption('#new-comp-country', 'Canada');
    await page.fill('#new-comp-website', 'https://browser-account.e2e.test');
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'created');
    await expect(page.locator('.company-name-heading')).toHaveText('1F Browser Account');

    const companies = await apiJson(page, '/api/companies');
    const company = companies.find((item) => item.company_name === '1F Browser Account');
    expect(company).toBeTruthy();
    await page.locator('.company-identity-info .company-code-badge').click();
    await page.fill('#edit-comp-code-input', 'BRW2');
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'Company Code updated');
    const updatedCompanies = await apiJson(page, '/api/companies');
    expect(updatedCompanies.find((item) => item.id === company.id).company_code).toBe('BRW2');

    await page.getByRole('button', { name: /Opportunities/ }).click();
    await page.getByRole('button', { name: '+ Add Opportunity' }).click();
    await page.fill('#opp-title', '1F Browser Account Opportunity');
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'Opportunity created');
    const detail = await apiJson(page, `/api/companies/${company.id}`);
    expect(detail.opportunities.some((opportunity) => opportunity.title === '1F Browser Account Opportunity')).toBe(true);

    await page.getByRole('button', { name: 'Activity Timeline' }).click();
    await expect(page.locator('#account-tab-content')).toContainText('No activities recorded');
    await page.getByRole('button', { name: 'Notes' }).click();
    await expect(page.locator('#account-tab-content')).toContainText('No account description');
    await capture(page, '12-account-workspace');
  });

  test('Reports, Intelligence and Settings load and act on stored workspace data', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });

    await page.goto('/#reports');
    await expect(page.locator('#main-workspace')).toContainText('Reports & Performance');
    await expect(page.locator('#main-workspace')).toContainText('Revenue');
    await page.getByRole('button', { name: 'View Detailed Analysis →' }).click();
    await expect(page.locator('#active-drawer')).toContainText('Executive Summary');
    await expect(page.locator('#active-drawer')).toContainText('Stored Analysis');
    await page.evaluate(() => DrawerManager.close());
    await capture(page, '13-reports');

    await page.goto('/#intelligence');
    await expect(page.locator('#main-workspace')).toContainText('Opportunity Radar');
    await expect(page.locator('#main-workspace')).toContainText('1F Alpha Harbour hiring compositors');
    await page.fill('#ai-intel-search-input', 'Alpha Harbour');
    await page.getByRole('button', { name: 'Search' }).click();
    await expect(page.locator('#ai-search-results-box')).toContainText('1F Alpha Harbour');
    await page.getByRole('button', { name: 'Refresh stored signals' }).click();
    await expect(page.locator('#main-workspace')).toContainText('Opportunity Radar');
    await capture(page, '14-intelligence');

    await page.goto('/#settings');
    await page.waitForSelector('.settings-cards-grid');
    await page.locator('.settings-card', { hasText: 'Profile' }).click();
    await expect(page.locator('#prof-name')).toHaveValue(USERS.owner.name);
    await page.fill('#prof-desig', 'E2E Owner');
    await page.getByRole('button', { name: 'Save Profile' }).click();
    await expectToast(page, 'Profile updated');
    let settings = await apiJson(page, '/api/settings');
    expect(settings.profile.designation).toBe('E2E Owner');

    await page.locator('.settings-card', { hasText: 'Business Goals' }).click();
    const revenueGoal = settings.business_goals.find((goal) => goal.goal_key === 'monthly_revenue');
    await page.fill(`#goal-target-${revenueGoal.id}`, '22000');
    await page.getByRole('button', { name: 'Save Goals' }).click();
    await expectToast(page, 'Business goals updated');
    settings = await apiJson(page, '/api/settings');
    expect(settings.business_goals.find((goal) => goal.id === revenueGoal.id).target_value).toBe(22000);

    await page.locator('.settings-card', { hasText: 'Target Markets' }).click();
    await page.fill('#market-input', 'United Kingdom, Canada, Germany');
    await page.getByRole('button', { name: 'Save Markets' }).click();
    await expectToast(page, 'Target markets updated');
    settings = await apiJson(page, '/api/settings');
    expect(settings.target_markets).toContain('Germany');

    await page.locator('.settings-card', { hasText: 'Data Import & Export' }).click();
    await page.locator('#import-comp-file').setInputFiles({
      name: 'companies.csv',
      mimeType: 'text/csv',
      buffer: Buffer.from('company_name,company_code\n1F Browser Imported Co,BRIMP\n', 'utf8'),
    });
    await page.getByRole('button', { name: 'Upload & Import' }).first().click();
    await expectToast(page, 'Import complete');
    const companies = await apiJson(page, '/api/companies');
    expect(companies.some((company) => company.company_name === '1F Browser Imported Co')).toBe(true);
    await capture(page, '15-settings');
  });
});

test.describe('Empty workspace states', () => {
  test('all CRM pages render explicit empty states in an empty workspace', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await switchWorkspace(page, WORKSPACES.empty);

    await page.goto('/#mission-control');
    await expect(page.locator('#main-workspace')).toContainText('No goals are configured');
    await page.goto('/#relationships');
    await expect(page.locator('#main-workspace')).toContainText('No leads in this workspace');
    await page.goto('/#accounts');
    await expect(page.locator('#main-workspace')).toContainText('No accounts in this workspace');
    await page.goto('/#reports');
    await expect(page.locator('#main-workspace')).toContainText('Reports & Performance');
    await expect(page.locator('#main-workspace')).not.toContainText('Failed to load Reports');
    await page.goto('/#intelligence');
    await expect(page.locator('#main-workspace')).toContainText('Opportunity Radar');
    await expect(page.locator('#main-workspace')).not.toContainText('Failed to load Intelligence');
    await page.goto('/#settings');
    await expect(page.locator('#main-workspace')).toContainText('Workspace Settings');
    await expect(page.locator('.settings-cards-grid')).toBeVisible();
    await capture(page, '16-empty-workspace');

    await switchWorkspace(page, WORKSPACES.alpha);
    await expect(page.locator('#workspace-switcher')).toContainText(WORKSPACES.alpha);
  });
});
