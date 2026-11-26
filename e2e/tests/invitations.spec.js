const {
  test,
  expect,
  USERS,
  WORKSPACES,
  PASSWORD,
  login,
  openTeamTab,
  latestInvitationToken,
  runDbTool,
  invitationUrl,
  capture,
} = require('./fixtures');

async function createInvitation(page, email, role = 'Member') {
  await page.goto('/#team?tab=invitations');
  await page.waitForSelector('#team-invite-form');
  await page.fill('#team-invite-email', email);
  await page.selectOption('#team-invite-role', role);
  await page.click('#team-invite-submit');
  await page.waitForFunction((targetEmail) => {
    const table = document.querySelector('.team-table');
    return table && table.textContent.includes(targetEmail);
  }, email, { timeout: 15000 });
  return latestInvitationToken(email);
}

async function newInviteeAttempt(browser, token, name) {
  const context = await browser.newContext();
  const page = await context.newPage();
  await page.goto(invitationUrl(token));
  await page.waitForSelector('#invite-new-form');
  expect(page.url()).not.toContain('token=');
  const storage = await page.evaluate(() => ({
    local: Object.keys(localStorage),
    session: Object.keys(sessionStorage),
  }));
  expect(storage.local).toEqual([]);
  expect(storage.session).toEqual([]);
  await page.fill('#invite-name', name);
  await page.fill('#invite-password', PASSWORD);
  await page.fill('#invite-confirm', PASSWORD);
  await page.click('#invite-new-submit');
  return { context, page };
}

test.describe('Invitations and acceptance', () => {
  test('new-account invitation acceptance, URL token cleanup and sign-in', async ({ page, browser }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const token = await createInvitation(page, 'new-invitee@e2e.test', 'Member');
    await expect(page.locator('#team-invite-role option[value="Owner"]')).toHaveCount(0);

    const invitee = await newInviteeAttempt(browser, token, 'Nina New');
    await expect(invitee.page.locator('.auth-success-icon')).toBeVisible({ timeout: 15000 });
    await expect(invitee.page.locator('#auth-root')).toContainText(WORKSPACES.alpha);
    await expect(invitee.page.locator('#auth-root')).toContainText('Member');
    await capture(invitee.page, '09-invitation-accepted');

    await invitee.page.getByRole('button', { name: 'Sign in' }).click();
    await invitee.page.fill('#login-email', 'new-invitee@e2e.test');
    await invitee.page.fill('#login-password', PASSWORD);
    await invitee.page.click('#login-submit');
    await invitee.page.waitForSelector('#main-workspace .page-main-title');
    await expect(invitee.page.locator('#header-user-name')).toHaveText('Nina New');
    await expect(invitee.page.locator('#workspace-switcher')).toContainText(WORKSPACES.alpha);
    await invitee.context.close();
  });

  test('an existing user can accept an invitation for another workspace', async ({ page, browser }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const token = await createInvitation(page, USERS.existingInvitee.email, 'Viewer');

    const existingContext = await browser.newContext();
    const existingPage = await existingContext.newPage();
    await login(existingPage, USERS.existingInvitee.email);
    await expect(existingPage.locator('#workspace-switcher')).toContainText(WORKSPACES.beta);
    await existingPage.goto(invitationUrl(token));
    await existingPage.waitForSelector('#invite-authenticated-form');
    await existingPage.click('#invite-authenticated-submit');
    await expect(existingPage.locator('.auth-success-icon')).toBeVisible({ timeout: 15000 });
    await existingPage.getByRole('button', { name: 'Open workspace' }).click();
    await existingPage.waitForSelector('#main-workspace .page-main-title');
    await expect(existingPage.locator('#workspace-switcher')).toContainText(WORKSPACES.alpha);
    await expect(existingPage.locator('#header-user-role')).toHaveText('Viewer');
    await existingContext.close();
  });

  test('email mismatch, revoked and expired invitations fail truthfully', async ({ page, browser }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const mismatchToken = await createInvitation(page, 'mismatch-target@e2e.test', 'Member');
    const revokedToken = await createInvitation(page, 'revoked-target@e2e.test', 'Member');
    const expiredToken = await createInvitation(page, 'expired-target@e2e.test', 'Member');

    const revokedRow = page.locator('tr', { hasText: 'revoked-target@e2e.test' });
    await revokedRow.getByRole('button', { name: 'Revoke' }).click();
    await page.click('#team-confirm-btn');
    await expect(page.locator('tr', { hasText: 'revoked-target@e2e.test' })).toContainText('Revoked');
    runDbTool('expire-invitation', 'expired-target@e2e.test');

    const viewerContext = await browser.newContext();
    const viewerPage = await viewerContext.newPage();
    await login(viewerPage, USERS.viewer.email);
    await viewerPage.goto(invitationUrl(mismatchToken));
    await viewerPage.waitForSelector('#invite-authenticated-form');
    await viewerPage.click('#invite-authenticated-submit');
    await expect(viewerPage.locator('#invite-error')).toContainText('different email');
    await capture(viewerPage, '10-invitation-email-mismatch');
    await viewerContext.close();

    const revokedAttempt = await newInviteeAttempt(browser, revokedToken, 'Rita Revoked');
    await expect(revokedAttempt.page.locator('#invite-error')).toContainText('revoked');
    await capture(revokedAttempt.page, '19-invitation-revoked');
    await revokedAttempt.context.close();

    const expiredAttempt = await newInviteeAttempt(browser, expiredToken, 'Eli Expired');
    await expect(expiredAttempt.page.locator('#invite-error')).toContainText('expired');
    await expiredAttempt.context.close();
  });

  test('resend rotates the token and concurrent redemption succeeds only once', async ({ page, playwright }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const originalToken = await createInvitation(page, 'concurrent-invitee@e2e.test', 'Member');
    const row = page.locator('tr', { hasText: 'concurrent-invitee@e2e.test' });
    await row.getByRole('button', { name: 'Resend' }).click();
    await page.waitForTimeout(400);
    const resentToken = latestInvitationToken('concurrent-invitee@e2e.test');
    expect(resentToken).not.toBe(originalToken);
    await expect(page.locator('tr', { hasText: 'concurrent-invitee@e2e.test' })).toContainText('Pending');

    const accept = (request) => request.post('/api/invitations/accept', {
      data: {
        token: resentToken,
        name: 'Concurrent Invitee',
        password: PASSWORD,
      },
    });
    const requestA = await playwright.request.newContext({ baseURL: process.env.BD_E2E_BASE_URL });
    const requestB = await playwright.request.newContext({ baseURL: process.env.BD_E2E_BASE_URL });
    const responses = await Promise.all([accept(requestA), accept(requestB)]);
    const statuses = responses.map((response) => response.status()).sort();
    expect(statuses[0]).toBe(200);
    expect([409, 410]).toContain(statuses[1]);
    await requestA.dispose();
    await requestB.dispose();
  });

  test('duplicate invitation creation does not produce two rows', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await page.goto('/#team?tab=invitations');
    await page.waitForSelector('#team-invite-form');
    await page.fill('#team-invite-email', 'duplicate-invitee@e2e.test');
    await page.click('#team-invite-submit');
    await expect(page.locator('tr', { hasText: 'duplicate-invitee@e2e.test' })).toHaveCount(1);

    await page.fill('#team-invite-email', 'duplicate-invitee@e2e.test');
    await page.click('#team-invite-submit');
    await expect(page.locator('#team-invite-error')).toContainText('pending invitation');
    await expect(page.locator('tr', { hasText: 'duplicate-invitee@e2e.test' })).toHaveCount(1);
  });
});
