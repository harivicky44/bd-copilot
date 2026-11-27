const { test, expect, USERS, WORKSPACES, login } = require('./fixtures');

test.describe('Phase 3A AI provider management', () => {
  test('owner configures encrypted credentials, enforces member controls and removes the credential', async ({ page }) => {
    const secret = `e2e-gemini-credential-${Date.now()}`;
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#settings');
    await page.waitForSelector('.settings-cards-grid');
    await page.locator('.settings-card', { hasText: 'AI Providers' }).click();

    const body = page.locator('#ai-providers-body');
    await expect(body).toContainText('Google Gemini');
    await expect(body).toContainText('There is no automatic provider fallback');
    await expect(body).toContainText('Credential:');
    await expect(page.getByRole('button', { name: 'Verify connection' }).first()).toBeDisabled();

    await page.locator('input[data-ai-provider="gemini"][value="gemini-4-hydrogen"]').check();
    await page.locator('#ai-enabled-gemini').check();
    await page.locator('#ai-key-gemini').fill(secret);
    await page.getByRole('button', { name: 'Save provider' }).first().click();
    await expect(page.locator('.toast', { hasText: 'Provider settings saved.' }).last()).toBeVisible();
    await expect(body).toContainText('Configured · unverified');
    await expect(page.locator('#ai-key-gemini')).toHaveValue('');
    await expect(body).not.toContainText(secret);
    await expect(body).toContainText('Stored key versions: v1 (1)');
    await expect(body).toContainText('Synthetic Provider Evaluation');

    const providerResponse = await page.request.get('/api/ai/providers');
    expect(providerResponse.status()).toBe(200);
    const providerText = JSON.stringify(await providerResponse.json());
    expect(providerText).not.toContain(secret);
    expect(providerText).not.toContain('encrypted_secret');

    await page.fill('#ai-usage-monthly-limit', '25');
    await page.getByRole('button', { name: 'Save enforced budgets' }).click();
    await expect(page.locator('.toast', { hasText: 'Enforced AI budgets saved.' }).last()).toBeVisible();
    await expect(body).toContainText('Enforced');
    await expect(body).toContainText('Workspace budgets and warnings');

    const memberContext = await page.context().browser().newContext();
    const memberPage = await memberContext.newPage();
    await login(memberPage, USERS.member.email, { choose: WORKSPACES.alpha });
    await memberPage.goto('/#settings');
    await memberPage.waitForSelector('.settings-cards-grid');
    await memberPage.locator('.settings-card', { hasText: 'AI Providers' }).click();
    const memberBody = memberPage.locator('#ai-providers-body');
    await expect(memberBody).toContainText('Google Gemini');
    await expect(memberBody).toContainText('Configured · unverified');
    await expect(memberPage.locator('#ai-key-gemini')).toHaveCount(0);
    await expect(memberPage.getByRole('button', { name: 'Save provider' })).toHaveCount(0);
    await expect(memberBody).toContainText('Provider credentials are managed by the Owner or Admin');
    await memberContext.close();

    await page.getByRole('button', { name: 'Remove credential' }).first().click();
    await expect(page.locator('#active-modal')).toContainText('Remove provider credential');
    await page.locator('#active-modal').getByRole('button', { name: 'Remove credential' }).click();
    await expect(page.locator('.toast', { hasText: 'Provider credential removed.' }).last()).toBeVisible();
    await expect(body).toContainText('Not configured');
  });
});
