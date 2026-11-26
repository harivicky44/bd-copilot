const { test, expect, USERS, WORKSPACES, login, switchWorkspace, waitForWorkspaceApp, capture } = require('./fixtures');

async function csrfHeader(page) {
  const cookie = (await page.context().cookies()).find((item) => item.name === 'bd_csrf');
  return { 'X-CSRF-Token': cookie.value };
}

async function workspaceId(page, name) {
  const response = await page.request.get('/api/workspaces');
  expect(response.status()).toBe(200);
  const workspaces = await response.json();
  return workspaces.find((workspace) => workspace.name === name).id;
}

test.describe('Workspace selection and isolation', () => {
  test('two-workspace switching refreshes CRM data without stale records', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#relationships');
    await expect(page.locator('.master-list-panel')).toContainText('Alice Alpha');
    await expect(page.locator('.master-list-panel')).not.toContainText('Bella Beta');
    await capture(page, '02-alpha-relationships');

    await switchWorkspace(page, WORKSPACES.beta);
    await page.goto('/#relationships');
    await expect(page.locator('.master-list-panel')).toContainText('Bella Beta');
    await expect(page.locator('.master-list-panel')).not.toContainText('Alice Alpha');
    await expect(page.locator('#workspace-switcher')).toContainText(WORKSPACES.beta);
    await capture(page, '03-beta-relationships');

    await switchWorkspace(page, WORKSPACES.alpha);
    await page.goto('/#relationships');
    await expect(page.locator('.master-list-panel')).toContainText('Alice Alpha');
    await expect(page.locator('.master-list-panel')).not.toContainText('Bella Beta');
  });

  test('a user cannot select a workspace they do not belong to', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const betaId = await workspaceId(page, WORKSPACES.beta);

    const adminContext = await page.context().browser().newContext();
    const adminPage = await adminContext.newPage();
    await login(adminPage, USERS.admin.email);
    const response = await adminPage.request.post(`/api/workspaces/${betaId}/select`, {
      headers: await csrfHeader(adminPage),
    });
    expect(response.status()).toBe(404);
    expect(await adminPage.evaluate(() => AppState.currentWorkspace.name)).toBe(WORKSPACES.alpha);
    await adminContext.close();
  });

  test('workspace creation and archive are real and update the session selection', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.click('#workspace-switcher-trigger');
    await page.click('[data-action="create-workspace"]');
    await page.fill('#header-new-workspace-name', '1F Browser Created Studio');
    await page.click('#header-create-workspace-submit');
    await waitForWorkspaceApp(page, '1F Browser Created Studio');
    await expect(page.locator('#workspace-switcher')).toContainText('1F Browser Created Studio');
    const createdId = await workspaceId(page, '1F Browser Created Studio');
    await capture(page, '04-created-workspace');

    await page.goto('/#team?tab=workspace');
    await page.waitForSelector('#team-tab-content');
    await page.getByRole('button', { name: 'Archive workspace' }).click();
    await page.fill('#team-archive-confirm', '1F Browser Created Studio');
    await page.click('#team-confirm-btn');
    await expect(page.locator('.workspace-choice').first()).toBeVisible({ timeout: 15000 });
    await expect(page.locator('#auth-root')).toContainText('archived');
    await expect(page.locator('.workspace-choice', { hasText: '1F Browser Created Studio' })).toHaveCount(0);
    const archivedSelect = await page.request.post(`/api/workspaces/${createdId}/select`, {
      headers: await csrfHeader(page),
    });
    expect(archivedSelect.status()).toBe(404);
    const workspaces = await (await page.request.get('/api/workspaces')).json();
    expect(workspaces.some((workspace) => workspace.id === createdId)).toBe(false);
    await capture(page, '21-workspace-archived-chooser');
  });
});

test.describe.serial('Team lifecycle and destructive actions', () => {
  test('role changes, suspension and removal refresh the member table', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#team');
    await page.waitForSelector('.team-table');
    await expect(page.locator('.team-table')).toContainText('Tara Temp');
    await capture(page, '05-team-members');

    const tempRow = page.locator('tr', { hasText: 'Tara Temp' });
    await tempRow.locator('select').selectOption('Manager');
    await page.click('#team-confirm-btn');
    await expect(page.locator('#active-modal')).toBeHidden({ timeout: 10000 });
    await expect(page.locator('tr', { hasText: 'Tara Temp' })).toContainText('Manager');

    const managerRow = page.locator('tr', { hasText: 'Tara Temp' });
    await managerRow.getByRole('button', { name: 'Suspend' }).click();
    await page.click('#team-confirm-btn');
    await expect(page.locator('tr', { hasText: 'Tara Temp' })).toContainText('Suspended');
    await page.locator('tr', { hasText: 'Tara Temp' }).getByRole('button', { name: 'Reactivate' }).click();
    await page.click('#team-confirm-btn');
    await expect(page.locator('tr', { hasText: 'Tara Temp' })).toContainText('Active');

    const removeRow = page.locator('tr', { hasText: 'Remy Remove' });
    await removeRow.getByRole('button', { name: 'Remove' }).click();
    await page.getByRole('button', { name: 'Cancel' }).click();
    await expect(page.locator('tr', { hasText: 'Remy Remove' })).toHaveCount(1);

    await page.locator('tr', { hasText: 'Remy Remove' }).getByRole('button', { name: 'Remove' }).click();
    await page.click('#team-confirm-btn');
    await expect(page.locator('tr', { hasText: 'Remy Remove' })).toHaveCount(0);
    await capture(page, '06-team-after-removal');
  });

  test('ownership transfer executes and demotes the previous owner', async ({ page }) => {
    await login(page, USERS.betaOwner.email, { choose: WORKSPACES.gamma });
    const gammaId = await workspaceId(page, WORKSPACES.gamma);
    const membersResponse = await page.request.get(`/api/workspaces/${gammaId}/members`);
    const gammaMembers = await membersResponse.json();
    const currentOwner = gammaMembers.find((member) => member.role === 'Owner');
    const target = gammaMembers.find((member) => member.name === 'Ben Beta');

    const demoteAttempt = await page.request.patch(`/api/workspaces/${gammaId}/members/${currentOwner.user_id}`, {
      headers: await csrfHeader(page),
      data: { role: 'Admin' },
    });
    expect(demoteAttempt.status()).toBe(403);
    const removeAttempt = await page.request.delete(`/api/workspaces/${gammaId}/members/${currentOwner.user_id}`, {
      headers: await csrfHeader(page),
    });
    expect(removeAttempt.status()).toBe(403);
    const selfTransfer = await page.request.post(`/api/workspaces/${gammaId}/transfer-ownership`, {
      headers: await csrfHeader(page),
      data: { user_id: currentOwner.user_id },
    });
    expect(selfTransfer.status()).toBe(400);

    await page.goto('/#team');
    await page.waitForSelector('.team-table');
    await page.locator('tr', { hasText: 'Ben Beta' }).getByRole('button', { name: 'Make Owner' }).click();
    await page.click('#team-confirm-btn');
    await expect(page.locator('#active-modal')).toBeHidden({ timeout: 10000 });
    await expect(page.locator('#header-user-role')).toHaveText('Admin');
    await expect(page.locator('tr', { hasText: 'Ben Beta' })).toContainText('Owner');
    await expect(page.locator('tr', { hasText: 'Bea Beta' })).toContainText('Admin');
    await capture(page, '07-ownership-transferred');

    const newOwnerContext = await page.context().browser().newContext();
    const newOwnerPage = await newOwnerContext.newPage();
    await login(newOwnerPage, USERS.betaMember.email, { choose: WORKSPACES.gamma });
    await expect(newOwnerPage.locator('#header-user-role')).toHaveText('Owner');
    await newOwnerContext.close();
  });

  test('audit history records team and invitation activity', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#team?tab=audit');
    await page.waitForSelector('.team-audit-table', { timeout: 15000 });
    const audit = await page.locator('.team-audit-table').textContent();
    expect(audit).toContain('membership.role_changed');
    expect(audit).toContain('membership.removed');
    await capture(page, '08-team-audit');
  });
});
