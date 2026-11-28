const { test, expect, USERS, WORKSPACES, login } = require('./fixtures');

const DISCLOSURE = {
  summary: 'BD_Copilot uses LinkedIn OIDC only to connect your own LinkedIn member account to this workspace.',
  scope_descriptions: {
    openid: 'Returns a signed ID token with a pairwise member identifier.',
    profile: 'Allows an on-demand request for your own lite profile.',
    email: 'Allows an on-demand request for your own primary email when LinkedIn returns it.',
  },
  data_accessed: ['Your own pairwise member identifier.', 'Your own lite profile on demand.'],
  not_accessed: ['Other members.', 'Connections, inbox, Sales Navigator or posting.'],
  storage: 'OAuth grants are encrypted server-side. Profile claims are not stored by default.',
  control: 'Disconnect deletes local tokens. LinkedIn is not contacted to revoke the grant.',
  identity_notice: 'LinkedIn states that OIDC does not verify member identities. This is not identity verification.',
};

function statusPayload(overrides = {}) {
  return {
    state: 'not_connected',
    configured: true,
    encryption_ready: true,
    message: 'No LinkedIn account is connected for your user in this workspace.',
    scopes: ['openid', 'profile', 'email'],
    consent_version: '2026-11-28.1',
    disclosure: DISCLOSURE,
    connection: null,
    can_connect: true,
    can_disconnect: false,
    ...overrides,
  };
}

const CONNECTED = statusPayload({
  state: 'connected',
  message: 'A LinkedIn OIDC connection is active for your user in this workspace.',
  can_connect: false,
  can_disconnect: true,
  connection: {
    connected_at: '2026-11-28T10:00:00Z',
    access_token_expires_at: '2026-12-28T10:00:00Z',
    refresh_token_expires_at: null,
    scopes: ['openid', 'profile', 'email'],
    consent_version: '2026-11-28.1',
    consented_at: '2026-11-28T10:00:00Z',
    credential_status: 'valid',
    last_verified_at: null,
  },
});

async function mockStatus(page, payload) {
  await page.route('**/api/integrations/linkedin/status', (route) => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify(payload),
  }));
}

async function openIntegrations(page) {
  await page.goto('/#settings');
  await page.waitForSelector('.settings-card', { timeout: 15000 });
  await page.locator('.settings-card', { hasText: 'Integrations' }).click();
  await expect(page.locator('#linkedin-status-badge')).toBeVisible();
}

test.describe('LinkedIn OIDC integration UI', () => {
  test('not-connected state shows disclosure, requires consent and never fakes a connection', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await mockStatus(page, statusPayload());
    await openIntegrations(page);

    await expect(page.locator('#linkedin-status-badge')).toHaveText('Not connected');
    await expect(page.locator('#linkedin-integration-panel')).toContainText('I have read this disclosure');
    await expect(page.locator('#linkedin-integration-panel')).toContainText('Not requested or accessed');
    await expect(page.locator('#linkedin-integration-panel')).toContainText('not identity verification');
    await expect(page.locator('#linkedin-connect-btn')).toBeDisabled();
    await page.locator('#linkedin-consent').check();
    await expect(page.locator('#linkedin-connect-btn')).toBeEnabled();
  });

  test('connect sends explicit consent and navigates only to the official LinkedIn authorization host', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await mockStatus(page, statusPayload());
    let connectPayload = null;
    await page.route('**/api/integrations/linkedin/connect', async (route) => {
      connectPayload = route.request().postDataJSON();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          authorization_url: 'https://www.linkedin.com/oauth/v2/authorization?response_type=code&client_id=test&scope=openid%20profile%20email&state=synthetic&nonce=synthetic',
          expires_at: '2026-11-28T10:10:00Z',
        }),
      });
    });
    await page.route('https://www.linkedin.com/**', (route) => route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: '<html><body>LinkedIn authorization stub</body></html>',
    }));
    await openIntegrations(page);
    await page.locator('#linkedin-consent').check();
    await page.locator('#linkedin-connect-btn').click();
    await page.waitForURL('https://www.linkedin.com/**', { timeout: 15000 });
    expect(connectPayload).toEqual({
      consent_accepted: true,
      consent_version: '2026-11-28.1',
    });
    expect(page.url()).toContain('scope=openid%20profile%20email');
    await expect(page.locator('body')).toContainText('LinkedIn authorization stub');
  });

  test('connected state fetches the own profile on demand and disconnect is explicitly local', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    let connected = true;
    let profileCalls = 0;
    let disconnectCalls = 0;
    await page.route('**/api/integrations/linkedin/status', (route) => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(connected ? CONNECTED : statusPayload()),
    }));
    await page.route('**/api/integrations/linkedin/profile', async (route) => {
      profileCalls += 1;
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          name: 'LinkedIn Test Member',
          given_name: 'LinkedIn',
          family_name: 'Member',
          email: 'linkedin-member@example.test',
          email_verified: true,
          locale: 'en-US',
          picture_url: 'https://media.example.test/profile.jpg',
          source: 'LinkedIn userinfo (own member, fetched on demand)',
          fetched_at: '2026-11-28T10:05:00Z',
          persisted: false,
        }),
      });
    });
    await page.route('**/api/integrations/linkedin/connection', async (route) => {
      if (route.request().method() === 'DELETE') {
        disconnectCalls += 1;
        connected = false;
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            state: 'disconnected',
            message: 'The LinkedIn connection and encrypted local tokens were deleted. LinkedIn was not contacted to revoke the grant.',
            remote_revocation: false,
          }),
        });
        return;
      }
      await route.continue();
    });
    page.on('dialog', (dialog) => dialog.accept());
    await openIntegrations(page);

    await expect(page.locator('#linkedin-status-badge')).toHaveText('Connected');
    await expect(page.locator('#linkedin-integration-panel')).toContainText('openid, profile, email');
    await page.getByRole('button', { name: 'View my LinkedIn profile' }).click();
    await expect(page.locator('#linkedin-profile-panel')).toContainText('LinkedIn Test Member');
    await expect(page.locator('#linkedin-profile-panel')).toContainText('linkedin-member@example.test');
    await expect(page.locator('#linkedin-profile-panel')).toContainText('Not stored in BD_Copilot');
    expect(profileCalls).toBe(1);

    await page.getByRole('button', { name: 'Disconnect LinkedIn' }).click();
    await expect(page.locator('.toast')).toContainText('LinkedIn was not contacted to revoke the grant');
    await expect(page.locator('#linkedin-status-badge')).toHaveText('Not connected');
    expect(disconnectCalls).toBe(1);
  });

  test('viewer role can read status but cannot connect', async ({ page }) => {
    await login(page, USERS.viewer.email, { choose: WORKSPACES.alpha });
    await mockStatus(page, statusPayload({ can_connect: false }));
    await openIntegrations(page);
    await expect(page.locator('#linkedin-status-badge')).toHaveText('Not connected');
    await expect(page.locator('#linkedin-connect-btn')).toHaveCount(0);
    await expect(page.locator('#linkedin-integration-panel')).toContainText('cannot connect or disconnect');
  });

  test('callback conflict and unavailable states are shown without a false success', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await mockStatus(page, statusPayload());
    await page.goto('/#settings?linkedin=conflict');
    await expect(page.locator('.toast')).toContainText('different LinkedIn account');
    await expect(page.locator('#linkedin-status-badge')).toHaveText('Not connected');
    await expect(page.locator('.toast')).not.toContainText('connected successfully');

    await page.unroute('**/api/integrations/linkedin/status');
    await mockStatus(page, statusPayload({
      state: 'unavailable',
      configured: false,
      encryption_ready: false,
      message: 'LinkedIn OIDC is not configured on this deployment.',
      can_connect: false,
    }));
    await page.reload();
    await page.waitForSelector('.settings-card', { timeout: 15000 });
    await page.locator('.settings-card', { hasText: 'Integrations' }).click();
    await expect(page.locator('#linkedin-status-badge')).toHaveText('Unavailable');
    await expect(page.locator('#linkedin-connect-btn')).toHaveCount(0);
    await expect(page.locator('#linkedin-integration-panel')).toContainText('unavailable');
  });
});
