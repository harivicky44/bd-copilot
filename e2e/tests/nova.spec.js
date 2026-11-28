const { test, expect, USERS, WORKSPACES, login, capture } = require('./fixtures');

test.describe('Nova and integration honesty', () => {
  test('Nova drafts from workspace context and clearly labels unverified output', async ({ page }) => {
    await login(page, USERS.member.email);
    await page.goto('/#relationships');
    await page.waitForSelector('.master-item-row');
    await expect(page.locator('#app-sidebar')).toContainText('Templates');
    await expect(page.locator('#app-sidebar')).not.toContainText('Online');
    await expect(page.locator('#copilot-stream')).toContainText('never sends messages');

    await page.getByRole('button', { name: 'Follow-up draft' }).click();
    await expect(page.locator('.copilot-response-bubble')).toBeVisible({ timeout: 15000 });
    await expect(page.locator('.copilot-response-bubble')).toContainText('Draft only');
    await expect(page.locator('.copilot-response-bubble')).toContainText('No message is sent');
    await expect(page.locator('.copilot-response-bubble')).not.toContainText('provider connected');
    await expect(page.locator('.copilot-suggestions button:not([disabled])')).toHaveCount(0);
    await capture(page, '17-nova-draft');

    await page.goto('/#accounts');
    await expect(page.locator('.master-list-panel')).toContainText('1F Alpha Harbour');
    await page.getByRole('button', { name: 'Company intelligence' }).click();
    await expect(page.locator('.copilot-response-bubble')).toBeVisible({ timeout: 15000 });
    await expect(page.locator('.copilot-response-bubble')).toContainText('Draft only');
  });

  test('mock model HTML is displayed as text, never executed', async ({ page }) => {
    await login(page, USERS.member.email);
    await page.goto('/#relationships');
    await page.waitForSelector('.master-item-row');
    await page.route('**/api/ai/chat', (route) => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        status: 'success',
        context_page: 'relationships',
        response_title: '<img src=x onerror="window.__xss=7">',
        content: '<img src=x onerror="window.__xss=8"> draft content',
        suggested_actions: ['<img src=x onerror="window.__xss=9">'],
      }),
    }));

    await page.getByRole('button', { name: 'Follow-up draft' }).click();
    await expect(page.locator('.copilot-response-bubble')).toBeVisible();
    await expect(page.locator('.copilot-response-body')).toContainText('<img src=x');
    await expect(page.locator('.copilot-response-bubble img')).toHaveCount(0);
    expect(await page.evaluate(() => window.__xss)).toBeUndefined();
    await page.unroute('**/api/ai/chat');
  });

  test('Settings reports integrations and Nova provider state truthfully', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#settings');
    await page.waitForSelector('.settings-cards-grid');
    await page.locator('.settings-card', { hasText: 'Nova AI Status' }).click();
    await expect(page.locator('#active-drawer')).toContainText('External model provider');
    await expect(page.locator('#active-drawer')).toContainText('Gemini, OpenAI and Anthropic Claude adapters are implemented');
    await expect(page.locator('#active-drawer')).toContainText('Provider / model selection');
    await expect(page.locator('#active-drawer')).toContainText('There is no automatic fallback');
    await page.evaluate(() => DrawerManager.close());

    await page.locator('.settings-card', { hasText: 'Integrations' }).click();
    await expect(page.locator('#active-drawer')).toContainText('Google Sheets');
    await expect(page.locator('#active-drawer')).toContainText('LinkedIn OIDC');
    await expect(page.locator('#active-drawer')).toContainText('Unavailable');
    await expect(page.locator('#active-drawer')).toContainText('LinkedIn OIDC is not configured on this deployment');
    await expect(page.locator('#active-drawer')).not.toContainText('Endpoints Active');
    await expect(page.locator('#active-drawer')).not.toContainText('PostgreSQL Database');
    await page.evaluate(() => DrawerManager.close());
  });
});
