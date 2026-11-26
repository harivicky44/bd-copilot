const { test, expect, USERS, WORKSPACES, PASSWORD, login, capture } = require('./fixtures');

async function csrfHeader(page) {
  const cookie = (await page.context().cookies()).find((item) => item.name === 'bd_csrf');
  return { 'X-CSRF-Token': cookie.value };
}

test.describe('Failure handling and security', () => {
  test('slow requests show a loading state before the data arrives', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.route('**/api/leads*', async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 700));
      await route.continue();
    });
    await page.goto('/#relationships');
    await expect(page.locator('#main-workspace')).toContainText('Loading Relationship Workspace');
    await expect(page.locator('.master-list-panel')).toBeVisible({ timeout: 15000 });
    await page.unroute('**/api/leads*');
  });

  test('500, network and timeout failures show errors without fake success', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });

    await page.route('**/api/dashboard*', (route) => route.fulfill({
      status: 500,
      contentType: 'application/json',
      body: JSON.stringify({ detail: 'Synthetic dashboard failure' }),
    }));
    await page.reload();
    await expect(page.locator('#main-workspace')).toContainText('Failed to load Mission Control');
    await expect(page.locator('#main-workspace')).toContainText('Synthetic dashboard failure');
    await capture(page, '18-error-state');
    await page.unroute('**/api/dashboard*');

    await page.route('**/api/companies*', (route) => route.abort('failed'));
    await page.goto('/#accounts');
    await expect(page.locator('#main-workspace')).toContainText('Failed to load Accounts');
    await expect(page.locator('#main-workspace')).toContainText('Unable to reach the server');
    await page.unroute('**/api/companies*');

    await page.route('**/api/reports*', (route) => route.abort('timedout'));
    await page.goto('/#reports');
    await expect(page.locator('#main-workspace')).toContainText('Failed to load Reports');
    await expect(page.locator('#main-workspace')).toContainText('Unable to reach the server');
    await page.unroute('**/api/reports*');

    await page.route('**/api/tasks', async (route) => {
      if (route.request().method() === 'POST') {
        await route.fulfill({
          status: 500,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'Synthetic task failure' }),
        });
      } else {
        await route.continue();
      }
    });
    await page.goto('/#mission-control');
    await page.locator('.card', { hasText: 'ACTION ITEMS' }).getByRole('button', { name: '+ Add' }).click();
    await page.fill('#task-title', '1F Failed Task');
    await page.locator('#new-task-form button[type="submit"]').click();
    await expect(page.locator('.toast', { hasText: 'Synthetic task failure' })).toBeVisible();
    await expect(page.locator('.toast', { hasText: 'Task created' })).toHaveCount(0);
    const tasks = await (await page.request.get('/api/tasks')).json();
    expect(tasks.filter((task) => task.title === '1F Failed Task')).toHaveLength(0);
    await page.unroute('**/api/tasks');
  });

  test('untrusted CRM text is escaped and unsafe URLs are rejected', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });

    const unsafeCompany = await page.request.post('/api/companies', {
      headers: await csrfHeader(page),
      data: {
        company_name: 'Unsafe URL Co',
        website: 'javascript:window.__xss=2',
      },
    });
    expect(unsafeCompany.status()).toBe(422);

    const company = await page.evaluate(async () => ApiService.createCompany({
      company_name: '<img src=x onerror="window.__xss=1">1F XSS Co',
      company_code: 'XSS1',
      website: 'https://example.test/safe',
      country: 'United Kingdom',
      city: 'London',
    }));

    const unsafeLead = await page.request.post('/api/leads', {
      headers: await csrfHeader(page),
      data: {
        first_name: 'Unsafe',
        last_name: 'Lead',
        company_id: company.id,
        designation: 'E2E Tester',
        linkedin_url: 'javascript:window.__xss=3',
      },
    });
    expect(unsafeLead.status()).toBe(422);

    const lead = await page.evaluate(async (companyId) => ApiService.createLead({
      first_name: 'Xss',
      last_name: 'Lead',
      company_id: companyId,
      designation: 'E2E Tester',
      notes: '<script>window.__xss=4</script> safe note text',
    }), company.id);

    await page.goto(`/#accounts?id=${company.id}`);
    await expect(page.locator('.company-name-heading')).toContainText('<img src=x');
    await expect(page.locator('a[href*="__xss"]')).toHaveCount(0);
    await expect(page.locator('img[src="x"]')).toHaveCount(0);
    expect(await page.evaluate(() => window.__xss)).toBeUndefined();

    await page.goto(`/#relationships?id=${lead.id}`);
    await expect(page.locator('.lead-title-name')).toHaveText('Xss Lead');
    await expect(page.locator('a[href*="__xss"]')).toHaveCount(0);
    await expect(page.locator('.lead-channel-icon-btn.is-disabled')).toHaveCount(1);
    await page.getByRole('button', { name: 'Notes' }).click();
    await expect(page.locator('#relationship-tab-content')).toContainText('<script>window.__xss=4</script>');
    expect(await page.evaluate(() => window.__xss)).toBeUndefined();
  });

  test('invalid payloads and unknown settings get structured 4xx errors', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const headers = await csrfHeader(page);
    const invalidLead = await page.request.post('/api/leads', {
      headers,
      data: { first_name: '', last_name: '', company_id: 0 },
    });
    expect(invalidLead.status()).toBe(422);
    const invalidBody = await invalidLead.json();
    expect(Array.isArray(invalidBody.detail)).toBe(true);

    const unknownSetting = await page.request.put('/api/settings/not-a-setting', {
      headers,
      data: { value: true },
    });
    expect(unknownSetting.status()).toBe(400);

    const missingRecord = await page.request.get('/api/leads/9999999');
    expect(missingRecord.status()).toBe(404);

    const foreignWorkspace = await page.request.get('/api/workspaces/9999999/members');
    expect(foreignWorkspace.status()).toBe(404);
  });

  test('duplicate task submissions do not create duplicate records', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#mission-control');
    await page.locator('.card', { hasText: 'ACTION ITEMS' }).getByRole('button', { name: '+ Add' }).click();
    await page.fill('#task-title', '1F Duplicate Task');
    await page.locator('#new-task-form button[type="submit"]').dblclick();
    await page.waitForTimeout(800);
    const tasks = await (await page.request.get('/api/tasks')).json();
    expect(tasks.filter((task) => task.title === '1F Duplicate Task')).toHaveLength(1);
  });

  test('no password or invitation token is written to browser storage or console', async ({ page }) => {
    const consoleMessages = [];
    page.on('console', (message) => consoleMessages.push(message.text()));
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#team?tab=invitations');
    await page.waitForSelector('#team-invite-form');
    await page.fill('#team-invite-email', 'log-check@e2e.test');
    await page.click('#team-invite-submit');
    await expect(page.locator('tr', { hasText: 'log-check@e2e.test' })).toHaveCount(1);

    const storage = await page.evaluate(() => ({
      local: JSON.stringify(localStorage),
      session: JSON.stringify(sessionStorage),
      cookies: document.cookie,
    }));
    expect(storage.local).not.toContain('log-check@e2e.test');
    expect(storage.session).not.toContain('log-check@e2e.test');
    expect(storage.cookies).not.toContain('bd_session');
    for (const message of consoleMessages) {
      expect(message).not.toContain(PASSWORD);
      expect(message).not.toContain('bd_session');
    }
    expect(page.url()).not.toContain('token=');
  });
});
