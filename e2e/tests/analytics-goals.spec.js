const { test, expect, USERS, WORKSPACES, login, switchWorkspace } = require('./fixtures');

async function csrfHeader(page) {
  const cookie = (await page.context().cookies()).find((item) => item.name === 'bd_csrf');
  return { 'X-CSRF-Token': cookie.value };
}

async function apiJson(page, url) {
  const response = await page.request.get(url);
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

test.describe('Phase 2E goals, reports and intelligence', () => {
  test('reports apply preset and custom periods and label calculated states', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#reports');
    await expect(page.locator('#main-workspace')).toContainText('Reports & Performance');
    await expect(page.locator('#report-period-select')).toHaveValue('This Month');
    await expect(page.locator('#main-workspace')).toContainText('Value by currency');
    await expect(page.locator('#main-workspace')).toContainText('Not calculated');

    await page.selectOption('#report-period-select', 'Last Month');
    await expect(page.locator('#report-period-select')).toHaveValue('Last Month');
    await expect(page.locator('#main-workspace')).not.toContainText('Failed to load Reports');
    await expect(page.locator('#main-workspace')).toContainText('Revenue (won value)');

    await page.selectOption('#report-period-select', 'Custom');
    await expect(page.locator('#report-custom-start')).toBeVisible();
    const today = new Date().toISOString().slice(0, 10);
    await page.fill('#report-custom-start', today);
    await page.fill('#report-custom-end', today);
    await page.getByRole('button', { name: 'Apply range' }).click();
    await expect(page.locator('#report-period-select')).toHaveValue('Custom');
    await expect(page.locator('#main-workspace')).not.toContainText('Failed to load Reports');
  });

  test('mission control changes period and shows evidence-backed priorities', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#mission-control');
    await expect(page.locator('#mission-period-select')).toHaveValue('This Week');
    await page.selectOption('#mission-period-select', 'Today');
    await expect(page.locator('#mission-period-select')).toHaveValue('Today');
    await expect(page.locator('#main-workspace')).toContainText('Evidence-backed priorities');
    await expect(page.locator('#main-workspace')).not.toContainText('Failed to load Mission Control');

    await page.selectOption('#mission-period-select', 'Custom');
    await expect(page.locator('#mission-custom-start')).toBeVisible();
    const today = new Date().toISOString().slice(0, 10);
    await page.fill('#mission-custom-start', today);
    await page.fill('#mission-custom-end', today);
    await page.getByRole('button', { name: 'Apply range' }).click();
    await expect(page.locator('#mission-period-select')).toHaveValue('Custom');
    await expect(page.locator('#main-workspace')).not.toContainText('Failed to load Mission Control');
  });

  test('manager can create, edit and archive a calculated goal', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#reports');
    await expect(page.locator('#main-workspace')).toContainText('Measurable goals');
    const title = `P2E Browser Goal ${Date.now().toString().slice(-7)}`;

    await page.getByRole('button', { name: '+ New goal' }).click();
    await page.selectOption('#goal-metric', 'intro_meetings');
    await page.fill('#goal-title', title);
    await page.fill('#goal-target', '1');
    await page.selectOption('#goal-period', 'Weekly');
    await page.getByRole('button', { name: 'Create goal' }).click();
    await expectToast(page, 'Goal created.');

    const goals = await apiJson(page, '/api/goals?workspace_only=true');
    const goal = goals.find((item) => item.title === title);
    expect(goal).toBeTruthy();
    const row = page.locator(`[data-goal-row="${goal.id}"]`);
    await expect(row).toContainText(title);
    await expect(row).toContainText('Meeting Activity.activity_date');

    await row.getByRole('button', { name: 'Edit' }).click();
    await page.fill('#goal-target', '2');
    await page.getByRole('button', { name: 'Save goal' }).click();
    await expectToast(page, 'Goal updated.');
    const updated = (await apiJson(page, '/api/goals?workspace_only=true')).find(
      (item) => item.id === goal.id
    );
    expect(updated.target_value).toBe(2);

    await page.locator(`[data-goal-row="${goal.id}"]`).getByRole('button', { name: 'Archive' }).click();
    await page.getByRole('button', { name: 'Archive goal' }).click();
    await expectToast(page, 'Goal archived');
    await expect(page.locator(`[data-goal-row="${goal.id}"]`)).toHaveCount(0);

    await page.locator('#report-show-archived').check();
    await expect(page.locator(`[data-goal-row="${goal.id}"]`)).toContainText('archived');
  });

  test('individual goals remain isolated to their workspace', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const title = `P2E Isolated Goal ${Date.now().toString().slice(-7)}`;
    const goal = await apiPost(page, '/api/goals', {
      goal_key: 'lost_opportunities',
      title,
      target_value: 1,
      period: 'Monthly',
      unit: 'count',
    });
    expect(goal.title).toBe(title);

    await switchWorkspace(page, WORKSPACES.beta);
    await page.goto('/#reports');
    await expect(page.locator('#main-workspace')).not.toContainText(title);
    const betaGoals = await apiJson(page, '/api/goals');
    expect(betaGoals.some((item) => item.id === goal.id)).toBe(false);
  });

  test('intelligence shows deterministic evidence and deterministic search results', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#intelligence');
    await expect(page.locator('#main-workspace')).toContainText('Opportunity Radar');
    await expect(page.locator('#main-workspace')).toContainText('Deterministic rules');
    await expect(page.locator('#main-workspace')).toContainText('Priority signals');
    await expect(page.locator('#main-workspace')).toContainText('All active workspace signals');
    await expect(page.locator('#main-workspace')).not.toContainText('Stored Score');

    await page.fill('#ai-intel-search-input', 'hiring');
    await page.getByRole('button', { name: 'Search' }).click();
    await expect(page.locator('#ai-search-results-box')).toContainText('Deterministic search');
    await expect(page.locator('#ai-search-results-box')).toContainText(
      '1F Alpha Harbour hiring compositors'
    );

    await page.fill('#ai-intel-search-input', '1F Alpha Harbour');
    await page.getByRole('button', { name: 'Search' }).click();
    await expect(page.locator('#ai-search-results-box')).toContainText('Account: 1F Alpha Harbour');
  });
});
