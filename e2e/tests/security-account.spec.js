const {
  test,
  expect,
  login,
  runDbTool,
  PASSWORD,
  WORKSPACES,
} = require('./fixtures');

test('account password change and other-session revocation work end to end', async ({ page, browser }) => {
  const email = `account-lifecycle-${Date.now()}@e2e.test`;
  const newPassword = 'E2E!ChangedPassword2027';
  runDbTool('create-user', email);

  await login(page, email, { choose: WORKSPACES.alpha });
  await page.goto('/#settings');
  await page.locator('.settings-card', { hasText: 'Password & Sessions' }).click();
  await expect(page.locator('#active-drawer')).toContainText('Password & Session Security');

  await page.fill('#sec-current-password', 'Definitely-Wrong-Password!2026');
  await page.fill('#sec-new-password', newPassword);
  await page.fill('#sec-confirm-password', newPassword);
  await page.getByRole('button', { name: 'Change password' }).click();
  await expect(page.locator('#security-password-error')).toContainText('Current password is incorrect');

  await page.fill('#sec-current-password', PASSWORD);
  await page.getByRole('button', { name: 'Change password' }).click();
  await page.waitForSelector('#login-form', { timeout: 15000 });
  await expect(page.locator('.auth-alert-info')).toContainText('Password changed');

  await login(page, email, { choose: WORKSPACES.alpha, password: newPassword });
  const secondContext = await browser.newContext();
  const secondPage = await secondContext.newPage();
  try {
    await login(secondPage, email, { choose: WORKSPACES.alpha, password: newPassword });

    await page.goto('/#settings');
    await page.locator('.settings-card', { hasText: 'Password & Sessions' }).click();
    await page.getByRole('button', { name: 'Sign out other sessions' }).click();
    await expect(page.locator('#security-session-result')).toContainText('Signed out');

    await secondPage.goto('/');
    await secondPage.waitForSelector('#login-form', { timeout: 15000 });
  } finally {
    await secondContext.close();
  }
});
