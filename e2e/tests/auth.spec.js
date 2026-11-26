const { test, expect, USERS, WORKSPACES, PASSWORD, login, logout, runDbTool, capture } = require('./fixtures');

test.describe('Authentication and session lifecycle', () => {
  test('unauthenticated app shows login and APIs require a session', async ({ page }) => {
    const apiResponse = await page.request.get('/api/leads');
    expect(apiResponse.status()).toBe(401);

    await page.goto('/');
    await expect(page.locator('#login-form')).toBeVisible();
    await expect(page.locator('#app-root')).toHaveClass(/app-hidden/);
    expect(await page.evaluate(() => document.cookie)).not.toContain('bd_session');
    await capture(page, '00-login');
  });

  test('incorrect and inactive accounts receive a generic sign-in failure', async ({ page }) => {
    await page.goto('/');
    await page.fill('#login-email', USERS.owner.email);
    await page.fill('#login-password', 'not-the-password');
    await page.click('#login-submit');
    await expect(page.locator('#auth-error')).toContainText('Invalid email or password');

    await page.fill('#login-email', USERS.inactive.email);
    await page.fill('#login-password', PASSWORD);
    await page.click('#login-submit');
    await expect(page.locator('#auth-error')).toContainText('Invalid email or password');
    await expect(page.locator('#app-root')).toHaveClass(/app-hidden/);
  });

  test('login sets an HttpOnly session cookie and no browser storage tokens', async ({ page, context }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await expect(page.locator('#header-user-name')).toHaveText(USERS.owner.name);
    await expect(page.locator('#header-user-role')).toHaveText('Owner');
    await expect(page.locator('#workspace-switcher')).toContainText(WORKSPACES.alpha);
    await capture(page, '01-authenticated-dashboard');

    const cookies = await context.cookies();
    const session = cookies.find((cookie) => cookie.name === 'bd_session');
    const csrf = cookies.find((cookie) => cookie.name === 'bd_csrf');
    expect(session).toBeTruthy();
    expect(session.httpOnly).toBe(true);
    expect(session.sameSite).toBe('Lax');
    expect(csrf).toBeTruthy();
    expect(csrf.httpOnly).toBe(false);

    const storage = await page.evaluate(() => ({
      local: Object.keys(localStorage),
      session: Object.keys(sessionStorage),
      visibleCookies: document.cookie,
    }));
    expect(storage.local).toEqual([]);
    expect(storage.session).toEqual([]);
    expect(storage.visibleCookies).not.toContain('bd_session');
    expect(page.url()).not.toContain('token=');
  });

  test('logout revokes the session and returns to sign-in', async ({ page, context }) => {
    await login(page, USERS.viewer.email);
    await logout(page);
    await expect(page.locator('#login-form')).toBeVisible();
    await expect(page.locator('.auth-alert-info')).toContainText('signed out');
    expect((await context.cookies()).map((cookie) => cookie.name)).not.toContain('bd_session');
    expect((await page.request.get('/api/auth/me')).status()).toBe(401);
  });

  test('unsafe requests without a CSRF header are rejected and keep the session', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const csrf = (await page.context().cookies()).find((cookie) => cookie.name === 'bd_csrf').value;

    const rejected = await page.context().request.post('/api/auth/logout');
    expect(rejected.status()).toBe(403);
    expect((await page.context().request.get('/api/auth/me')).status()).toBe(200);

    const accepted = await page.context().request.post('/api/auth/logout', {
      headers: { 'X-CSRF-Token': csrf },
    });
    expect(accepted.status()).toBe(200);
  });

  test('session rotation invalidates the previous session cookie and preserves the UI', async ({ page, context, playwright }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const before = await context.cookies();
    const oldSession = before.find((cookie) => cookie.name === 'bd_session').value;
    const csrf = before.find((cookie) => cookie.name === 'bd_csrf').value;

    const rotated = await context.request.post('/api/auth/session/rotate', {
      headers: { 'X-CSRF-Token': csrf },
    });
    expect(rotated.status()).toBe(200);
    const payload = await rotated.json();
    expect(payload.user.email).toBe(USERS.owner.email);
    expect(payload.csrf_token).toBeTruthy();

    const after = await context.cookies();
    const newSession = after.find((cookie) => cookie.name === 'bd_session').value;
    expect(newSession).not.toBe(oldSession);

    const oldSessionClient = await playwright.request.newContext({
      baseURL: process.env.BD_E2E_BASE_URL,
    });
    const oldResponse = await oldSessionClient.get('/api/auth/me', {
      headers: { Cookie: `bd_session=${oldSession}` },
    });
    expect(oldResponse.status()).toBe(401);
    await oldSessionClient.dispose();

    expect((await context.request.get('/api/auth/me')).status()).toBe(200);
    await page.goto('/#relationships');
    await expect(page.locator('.master-list-panel')).toBeVisible();
  });

  test('session expiry during navigation returns to login and sign-in recovers access', async ({ page }) => {
    await login(page, USERS.viewer.email);
    runDbTool('expire-sessions', USERS.viewer.email);

    await page.click('#nav-accounts');
    await expect(page.locator('#login-form')).toBeVisible({ timeout: 15000 });
    await expect(page.locator('.auth-alert-info')).toContainText('session expired');

    await login(page, USERS.viewer.email);
    await expect(page.locator('#main-workspace .page-main-title')).toBeVisible();
    await expect(page.locator('#header-user-name')).toHaveText(USERS.viewer.name);
  });
});
