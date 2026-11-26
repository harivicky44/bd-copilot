const { test, expect, USERS, WORKSPACES, login, openTeamTab, capture } = require('./fixtures');

async function csrfHeader(page) {
  const cookie = (await page.context().cookies()).find((item) => item.name === 'bd_csrf');
  return { 'X-CSRF-Token': cookie.value };
}

async function leadByName(page, name) {
  const response = await page.request.get('/api/leads');
  expect(response.status()).toBe(200);
  const leads = await response.json();
  return leads.find((lead) => lead.full_name === name);
}

test.describe('Role experiences', () => {
  test('Owner and Admin see team management and audit; Manager, Member and Viewer do not', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await openTeamTab(page, 'members');
    await expect(page.locator('[data-team-tab="invitations"]')).toHaveCount(1);
    await expect(page.locator('[data-team-tab="audit"]')).toHaveCount(1);
    await openTeamTab(page, 'workspace');
    await expect(page.getByRole('button', { name: 'Archive workspace' })).toHaveCount(1);

    for (const [user, canManage] of [
      [USERS.admin, true],
      [USERS.manager, false],
      [USERS.member, false],
      [USERS.viewer, false],
    ]) {
      const context = await page.context().browser().newContext();
      const rolePage = await context.newPage();
      await login(rolePage, user.email);
      await openTeamTab(rolePage, 'members');
      await rolePage.waitForSelector('.team-table');
      await expect(rolePage.locator('[data-team-tab="invitations"]')).toHaveCount(canManage ? 1 : 0);
      await expect(rolePage.locator('[data-team-tab="audit"]')).toHaveCount(canManage ? 1 : 0);
      if (canManage) {
        expect(await rolePage.locator('.team-role-select').count()).toBeGreaterThan(0);
      } else {
        await expect(rolePage.locator('.team-role-select')).toHaveCount(0);
      }
      if (canManage) {
        await openTeamTab(rolePage, 'workspace');
        await expect(rolePage.getByRole('button', { name: 'Archive workspace' })).toHaveCount(0);
      }
      await context.close();
    }
  });

  test('Settings permission presentation is accurate for every role', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#settings');
    await page.waitForSelector('.settings-cards-grid');
    await expect(page.locator('.team-permission-note')).toHaveCount(0);
    await expect(page.locator('.settings-card', { hasText: 'Target Markets' }).locator('.settings-card-action')).toContainText('Manage markets');
    await expect(page.locator('.settings-card', { hasText: 'Data Import & Export' })).toHaveCount(1);

    for (const [user, expectations] of [
      [USERS.admin, { restricted: false, importCard: true, markets: 'Manage markets' }],
      [USERS.manager, { restricted: true, importCard: true, markets: 'View markets' }],
      [USERS.member, { restricted: true, importCard: false, markets: 'View markets' }],
      [USERS.viewer, { restricted: true, importCard: false, markets: 'View markets' }],
    ]) {
      const context = await page.context().browser().newContext();
      const rolePage = await context.newPage();
      await login(rolePage, user.email);
      await rolePage.goto('/#settings');
      await rolePage.waitForSelector('.settings-cards-grid');
      await expect(rolePage.locator('.team-permission-note')).toHaveCount(expectations.restricted ? 1 : 0);
      await expect(rolePage.locator('.settings-card', { hasText: 'Data Import & Export' })).toHaveCount(expectations.importCard ? 1 : 0);
      await expect(rolePage.locator('.settings-card', { hasText: 'Target Markets' }).locator('.settings-card-action')).toContainText(expectations.markets);
      await context.close();
    }
  });

  test('viewer is read-only across CRM pages and Nova', async ({ page }) => {
    await login(page, USERS.viewer.email);
    await page.goto('/#relationships');
    await expect(page.locator('.master-list-panel .master-item-row').first()).toBeVisible();
    await expect(page.locator('.master-list-panel button', { hasText: 'New' })).toHaveCount(0);
    await expect(page.locator('.lead-status-control-box select')).toBeDisabled();
    await expect(page.locator('.lead-status-control-box')).toContainText('Read-only');
    await expect(page.getByRole('button', { name: 'Edit Notes' })).toHaveCount(0);
    await expect(page.locator('#nova-chat-input')).toBeDisabled();
    await expect(page.locator('#copilot-stream')).toContainText('Read-only access');

    await page.goto('/#accounts');
    await expect(page.locator('.company-code-badge').first()).toHaveAttribute('title', 'Your role cannot edit company codes');
    await expect(page.locator('.master-list-panel button', { hasText: 'New' })).toHaveCount(0);

    await page.goto('/#reports');
    await expect(page.locator('a[href="/api/import-export/export/reports"]')).toHaveCount(0);
    await page.goto('/#settings');
    await page.waitForSelector('.settings-cards-grid');
    await expect(page.locator('.team-permission-note')).toHaveCount(1);
    await capture(page, '20-viewer-readonly');
  });

  test('member can update own records but not another owner’s records', async ({ page }) => {
    await login(page, USERS.member.email);
    const adam = await leadByName(page, 'Adam Alpha');
    const alice = await leadByName(page, 'Alice Alpha');
    const headers = await csrfHeader(page);

    const ownUpdate = await page.request.put(`/api/leads/${adam.id}`, {
      headers,
      data: { relationship_stage: 'Connected' },
    });
    expect(ownUpdate.status()).toBe(200);

    const foreignUpdate = await page.request.put(`/api/leads/${alice.id}`, {
      headers,
      data: { relationship_stage: 'Connected' },
    });
    expect(foreignUpdate.status()).toBe(403);

    const memberCreate = await page.request.post('/api/leads', {
      headers,
      data: {
        first_name: 'Member',
        last_name: 'Created',
        company_id: adam.company_id,
        designation: 'Test Contact',
      },
    });
    expect(memberCreate.status()).toBe(200);
    const created = await memberCreate.json();
    const deleteAttempt = await page.request.delete(`/api/leads/${created.id}`, { headers });
    expect(deleteAttempt.status()).toBe(403);
  });

  test('manager permissions and viewer write denial are enforced by the API', async ({ page }) => {
    await login(page, USERS.manager.email);
    const headers = await csrfHeader(page);
    const exportResponse = await page.request.get('/api/import-export/export/leads');
    expect(exportResponse.status()).toBe(200);
    const goalResponse = await page.request.get('/api/goals');
    const goals = await goalResponse.json();
    const revenueGoal = goals.find((goal) => goal.goal_key === 'monthly_revenue');
    const goalUpdate = await page.request.put(`/api/goals/${revenueGoal.id}`, {
      headers,
      data: { target_value: 21000 },
    });
    expect(goalUpdate.status()).toBe(200);
    const marketUpdate = await page.request.put('/api/settings/target_markets', {
      headers,
      data: ['United Kingdom'],
    });
    expect(marketUpdate.status()).toBe(403);

    const viewerContext = await page.context().browser().newContext();
    const viewerPage = await viewerContext.newPage();
    await login(viewerPage, USERS.viewer.email);
    const viewerHeaders = await csrfHeader(viewerPage);
    const viewerExport = await viewerPage.request.get('/api/import-export/export/leads');
    expect(viewerExport.status()).toBe(403);
    const viewerWrite = await viewerPage.request.post('/api/tasks', {
      headers: viewerHeaders,
      data: { title: 'Viewer must not write', status: 'Pending' },
    });
    expect(viewerWrite.status()).toBe(403);
    await viewerContext.close();
  });

  test('admin cannot archive or transfer ownership', async ({ page }) => {
    await login(page, USERS.admin.email);
    const alphaId = await page.evaluate(() => AppState.workspaceId);
    const headers = await csrfHeader(page);
    const archive = await page.request.post(`/api/workspaces/${alphaId}/archive`, { headers });
    expect(archive.status()).toBe(403);
    const transfer = await page.request.post(`/api/workspaces/${alphaId}/transfer-ownership`, {
      headers,
      data: { user_id: 1 },
    });
    expect(transfer.status()).toBe(403);
  });
});
