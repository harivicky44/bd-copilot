const {
  test,
  expect,
  login,
  runDbTool,
  latestEmailToken,
  PASSWORD,
  WORKSPACES,
} = require('./fixtures');

test('forgotten-password request and reset link work without account enumeration', async ({ page }) => {
  const email = `forgot-${Date.now()}@e2e.test`;
  const newPassword = 'E2E!RecoveredPassword2027';
  runDbTool('create-verified-user', email);

  await page.goto('/');
  await page.waitForSelector('#login-form');
  await page.getByRole('button', { name: 'Forgot password?' }).click();
  await page.fill('#forgot-email', email);
  await page.getByRole('button', { name: 'Send reset link' }).click();
  await expect(page.locator('.auth-alert-info')).toContainText('If an eligible account exists');

  await expect.poll(() => latestEmailToken('password_reset', email)).toBeTruthy();
  const token = latestEmailToken('password_reset', email);
  await page.goto(`/#reset-password?token=${encodeURIComponent(token)}`);
  await page.waitForSelector('#reset-form');
  await page.fill('#reset-new', newPassword);
  await page.fill('#reset-confirm', newPassword);
  await page.getByRole('button', { name: 'Reset password' }).click();
  await expect(page.locator('.auth-heading')).toContainText('Password reset');

  await login(page, email, { choose: WORKSPACES.alpha, password: newPassword });
  await expect(page.locator('#main-workspace .page-main-title')).toBeVisible();
});

test('email verification and verified email change follow the queued links', async ({ page }) => {
  const email = `verify-${Date.now()}@e2e.test`;
  const changedEmail = `changed-${Date.now()}@e2e.test`;
  runDbTool('create-user', email);

  await login(page, email, { choose: WORKSPACES.alpha });
  await page.goto('/#settings');
  await page.locator('.settings-card', { hasText: 'Email & Verification' }).click();
  await expect(page.locator('#active-drawer')).toContainText('not verified');
  await page.getByRole('button', { name: 'Send verification email' }).click();
  await expect.poll(() => latestEmailToken('email_verification', email)).toBeTruthy();
  const verifyToken = latestEmailToken('email_verification', email);

  await page.evaluate(() => window.DrawerManager?.close());
  await page.goto(`/#verify-email?token=${encodeURIComponent(verifyToken)}`);
  await expect(page.locator('.auth-heading')).toContainText('Email verified');
  await page.getByRole('button', { name: 'Go to sign in' }).click();
  await page.waitForSelector('#login-form');

  await login(page, email, { choose: WORKSPACES.alpha });
  await page.goto('/#settings');
  await page.locator('.settings-card', { hasText: 'Email & Verification' }).click();
  await page.fill('#email-change-new', changedEmail);
  await page.fill('#email-change-password', PASSWORD);
  await page.getByRole('button', { name: 'Send confirmation' }).click();
  await expect.poll(() => latestEmailToken('email_change_verification', changedEmail)).toBeTruthy();
  const changeToken = latestEmailToken('email_change_verification', changedEmail);

  await page.evaluate(() => window.DrawerManager?.close());
  await page.goto(`/#verify-email?token=${encodeURIComponent(changeToken)}`);
  await expect(page.locator('.auth-heading')).toContainText('Email verified');
  await page.getByRole('button', { name: 'Go to sign in' }).click();
  await page.waitForSelector('#login-form');
  await login(page, changedEmail, { choose: WORKSPACES.alpha });
  await expect(page.locator('#main-workspace .page-main-title')).toBeVisible();
});
