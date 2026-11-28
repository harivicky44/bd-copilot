const { test, expect, USERS, WORKSPACES, login, switchWorkspace } = require('./fixtures');

const DISCLOSURE = {
  summary: 'LinkedIn publishing is a separate authorization for your own member account.',
  permission: 'w_member_social allows BD_Copilot to publish on your behalf.',
  action: 'BD_Copilot calls the UGC endpoint only after preview and final confirmation.',
  storage: 'Tokens stay encrypted; post text is not stored.',
  control: 'Remove local publishing permission at any time. LinkedIn is not contacted to revoke the grant.',
  identity_notice: 'Only your own connected member account can publish. OIDC does not verify real-world identity.',
};

function statusPayload(overrides = {}) {
  return {
    state: 'available',
    message: 'Publishing is available for your own LinkedIn member account.',
    has_connection: true,
    product_enabled_setting: true,
    permission_granted: true,
    can_authorize: false,
    can_publish: true,
    required_scopes: ['openid', 'profile', 'email', 'w_member_social'],
    granted_scopes: ['openid', 'profile', 'email', 'w_member_social'],
    person_urn_available: true,
    person_urn_status: 'available',
    sharing_authorized_at: '2026-11-28T10:00:00Z',
    sharing_revoked_at: null,
    last_sharing_error_code: null,
    consent_version: '2026-11-28.1',
    disclosure: DISCLOSURE,
    ...overrides,
  };
}

const PROFILE = {
  name: 'LinkedIn Member',
  given_name: 'LinkedIn',
  family_name: 'Member',
  email: 'member@example.test',
  email_verified: true,
  locale: 'en-US',
  picture_url: null,
  source: 'LinkedIn userinfo (own member, fetched on demand)',
  fetched_at: '2026-11-28T10:05:00Z',
  persisted: false,
};

async function mockPublishingBase(page, status) {
  await page.route('**/api/integrations/linkedin/publishing/status', (route) => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify(status),
  }));
  await page.route('**/api/integrations/linkedin/publishing/history', (route) => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({ items: [] }),
  }));
  await page.route('**/api/integrations/linkedin/profile', (route) => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify(PROFILE),
  }));
}

async function openPublishing(page) {
  await page.goto('/#settings');
  await page.waitForSelector('.settings-card', { timeout: 15000 });
  await page.locator('.settings-card', { hasText: 'LinkedIn Publishing' }).click();
  await expect(page.locator('#linkedin-publishing-root')).toBeVisible();
}

test.describe('LinkedIn publishing UI', () => {
  test('product-not-enabled state stays disabled with setup instructions', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await mockPublishingBase(page, statusPayload({
      state: 'product_not_enabled',
      message: 'Share on LinkedIn is not enabled for this deployment.',
      permission_granted: false,
      can_authorize: false,
      can_publish: false,
      person_urn_available: false,
      person_urn_status: 'no_connection',
    }));
    await openPublishing(page);
    await expect(page.locator('#linkedin-publishing-root')).toContainText('Share on LinkedIn is not enabled');
    await expect(page.locator('#linkedin-publishing-root')).not.toContainText('Compose a post');
    await expect(page.locator('#linkedin-publishing-consent')).toHaveCount(0);
  });

  test('publishing permission requires explicit disclosure and an official LinkedIn navigation', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await mockPublishingBase(page, statusPayload({
      state: 'requires_member_authorization',
      message: 'Your existing LinkedIn connection does not include w_member_social.',
      permission_granted: false,
      can_authorize: true,
      can_publish: false,
      person_urn_available: false,
      person_urn_status: 'no_permission',
    }));
    let authorizePayload = null;
    await page.route('**/api/integrations/linkedin/publishing/authorize', async (route) => {
      authorizePayload = route.request().postDataJSON();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          authorization_url: 'https://www.linkedin.com/oauth/v2/authorization?response_type=code&client_id=test&scope=openid%20profile%20email%20w_member_social&state=synthetic&nonce=synthetic',
          expires_at: '2026-11-28T10:10:00Z',
        }),
      });
    });
    await page.route('https://www.linkedin.com/**', (route) => route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: '<html><body>LinkedIn publishing authorization stub</body></html>',
    }));
    await openPublishing(page);
    await expect(page.locator('#linkedin-publishing-root')).toContainText('Enable LinkedIn Publishing');
    await page.locator('#linkedin-publishing-consent').check();
    await page.getByRole('button', { name: 'Continue to LinkedIn authorization' }).click();
    await page.waitForURL('https://www.linkedin.com/**', { timeout: 15000 });
    expect(authorizePayload).toEqual({
      consent_accepted: true,
      consent_version: '2026-11-28.1',
    });
    expect(page.url()).toContain('w_member_social');
  });

  test('existing publishing authorization can be refreshed with explicit consent', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await mockPublishingBase(page, statusPayload({ can_authorize: true }));
    let authorizePayload = null;
    await page.route('**/api/integrations/linkedin/publishing/authorize', async (route) => {
      authorizePayload = route.request().postDataJSON();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          authorization_url: 'https://www.linkedin.com/oauth/v2/authorization?response_type=code&client_id=test&scope=openid%20profile%20email%20w_member_social&state=refresh&nonce=refresh',
          expires_at: '2026-11-28T10:10:00Z',
        }),
      });
    });
    await page.route('https://www.linkedin.com/**', (route) => route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: '<html><body>LinkedIn publishing reauthorization stub</body></html>',
    }));
    await openPublishing(page);
    await expect(page.locator('#linkedin-publishing-root')).toContainText('Reauthorize LinkedIn Publishing');
    await page.locator('#linkedin-publishing-consent').check();
    await page.getByRole('button', { name: 'Continue to LinkedIn authorization' }).click();
    await page.waitForURL('https://www.linkedin.com/**', { timeout: 15000 });
    expect(authorizePayload).toEqual({
      consent_accepted: true,
      consent_version: '2026-11-28.1',
    });
  });

  test('composer previews, requires final confirmation and displays the real publish result', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    let published = false;
    let publishCalls = 0;
    let publishPayload = null;
    await mockPublishingBase(page, statusPayload());
    await page.unroute('**/api/integrations/linkedin/publishing/history');
    await page.route('**/api/integrations/linkedin/publishing/history', (route) => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        items: published ? [{
          id: 1,
          state: 'published',
          content_length: 18,
          has_article: true,
          article_url_host: 'example.test',
          visibility: 'PUBLIC',
          post_id: 'urn:li:ugcPost:123456789',
          provider_status_code: 201,
          error_code: null,
          created_at: '2026-11-28T10:00:00Z',
          completed_at: '2026-11-28T10:00:02Z',
        }] : [],
      }),
    }));
    await page.route('**/api/integrations/linkedin/publishing/posts', async (route) => {
      publishCalls += 1;
      publishPayload = route.request().postDataJSON();
      published = true;
      await route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify({
          publication_id: 1,
          state: 'published',
          post_id: 'urn:li:ugcPost:123456789',
          provider_status_code: 201,
          message: 'LinkedIn confirmed the post was created.',
          idempotent_replay: false,
          created_at: '2026-11-28T10:00:00Z',
          completed_at: '2026-11-28T10:00:02Z',
        }),
      });
    });
    await openPublishing(page);
    await expect(page.locator('#linkedin-publishing-root')).toContainText('LinkedIn Member');
    await page.fill('#linkedin-publish-content', '  A reviewed LinkedIn post.  ');
    await page.fill('#linkedin-publish-article-url', 'https://example.test/article');
    await expect(page.locator('#linkedin-publish-preview')).toContainText('A reviewed LinkedIn post.');
    await expect(page.locator('#linkedin-publish-preview')).toContainText('Article: https://example.test/article');
    await expect(page.locator('#linkedin-publish-button')).toBeDisabled();
    await page.locator('#linkedin-publish-confirm').check();
    await expect(page.locator('#linkedin-publish-button')).toBeEnabled();
    expect(publishCalls).toBe(0);
    await page.locator('#linkedin-publish-button').click();
    await expect(page.locator('#linkedin-publish-result')).toContainText('Post identifier: urn:li:ugcPost:123456789');
    await expect(page.locator('#linkedin-publishing-root')).toContainText('published');
    expect(publishCalls).toBe(1);
    expect(publishPayload.confirm_publish).toBe(true);
    expect(publishPayload.content).toBe('A reviewed LinkedIn post.');
    expect(publishPayload.article_url).toBe('https://example.test/article');
    expect(typeof publishPayload.idempotency_key).toBe('string');
  });

  test('timeout shows an uncertain outcome and does not retry automatically', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    let publishCalls = 0;
    await mockPublishingBase(page, statusPayload());
    await page.route('**/api/integrations/linkedin/publishing/posts', async (route) => {
      publishCalls += 1;
      await route.fulfill({
        status: 504,
        contentType: 'application/json',
        body: JSON.stringify({
          detail: {
            code: 'publish_unknown_outcome',
            message: 'The post may or may not have been published.',
          },
        }),
      });
    });
    await openPublishing(page);
    await page.fill('#linkedin-publish-content', 'A timeout post.');
    await page.locator('#linkedin-publish-confirm').check();
    await page.locator('#linkedin-publish-button').click();
    await expect(page.locator('#linkedin-publish-result')).toContainText('Publication outcome is uncertain');
    await expect(page.locator('#linkedin-publish-result')).toContainText('Check your LinkedIn account');
    await expect(page.locator('#linkedin-publish-button')).toBeDisabled();
    expect(publishCalls).toBe(1);
    await page.evaluate(() => SettingsPage.openLinkedInPublishingDrawer());
    await expect(page.locator('#linkedin-publish-uncertain-notice')).toBeVisible();
    await expect(page.locator('#linkedin-publish-button')).toBeDisabled();
    expect(publishCalls).toBe(1);
    await page.getByRole('button', { name: 'I checked LinkedIn; allow a new attempt' }).click();
    await expect(page.locator('#linkedin-publish-uncertain-notice')).toBeHidden();
    await expect(page.locator('#linkedin-publish-button')).toBeDisabled();
    expect(publishCalls).toBe(1);
  });

  test('Nova creates an editable draft without publishing', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    let publishCalls = 0;
    await mockPublishingBase(page, statusPayload());
    await page.route('**/api/integrations/linkedin/publishing/draft', (route) => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        content: 'Nova generated LinkedIn draft.',
        provider_key: 'gemini',
        model_id: 'synthetic-model',
        mode: 'provider',
      }),
    }));
    await page.route('**/api/integrations/linkedin/publishing/posts', (route) => {
      publishCalls += 1;
      return route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify({ message: 'Should not be called.' }),
      });
    });
    await openPublishing(page);
    await page.fill('#linkedin-nova-brief', 'Write about a new studio project.');
    await page.getByRole('button', { name: 'Draft with Nova' }).click();
    await expect(page.locator('#linkedin-publish-content')).toHaveValue('Nova generated LinkedIn draft.');
    expect(publishCalls).toBe(0);
    await expect(page.locator('#linkedin-publish-button')).toBeDisabled();
  });

  test('viewer cannot enable, compose or publish even with a stored permission', async ({ page }) => {
    await login(page, USERS.viewer.email, { choose: WORKSPACES.alpha });
    await mockPublishingBase(page, statusPayload({
      state: 'read_only',
      message: 'Your workspace role cannot authorize or publish LinkedIn content.',
      permission_granted: true,
      can_authorize: false,
      can_publish: false,
    }));
    await openPublishing(page);
    await expect(page.locator('#linkedin-publishing-root')).toContainText('your connected LinkedIn member account');
    await expect(page.locator('#linkedin-publishing-badge')).toHaveText('Read-only');
    await expect(page.locator('#linkedin-publishing-consent')).toHaveCount(0);
    await expect(page.locator('#linkedin-publish-content')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Publish to LinkedIn' })).toHaveCount(0);
  });

  test('a draft does not carry into another workspace', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await mockPublishingBase(page, statusPayload());
    await openPublishing(page);
    await page.fill('#linkedin-publish-content', 'Alpha workspace draft only.');
    await page.evaluate(() => DrawerManager.close());
    await switchWorkspace(page, WORKSPACES.beta);
    await openPublishing(page);
    await expect(page.locator('#linkedin-publish-content')).toHaveValue('');
  });

  test('publishing authorization denial is displayed honestly and reopens the publisher', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await mockPublishingBase(page, statusPayload({
      state: 'requires_member_authorization',
      message: 'Your existing LinkedIn connection does not include w_member_social.',
      permission_granted: false,
      can_authorize: true,
      can_publish: false,
      person_urn_available: false,
      person_urn_status: 'no_permission',
    }));
    await page.goto('/#settings?linkedin=publishing_denied_usable');
    await expect(page.locator('.toast')).toContainText('publishing permission was not granted');
    await expect(page.locator('#linkedin-publishing-root')).toBeVisible();
    await expect(page.locator('#linkedin-publishing-root')).toContainText('Enable LinkedIn Publishing');
    await expect(page.locator('#linkedin-publish-content')).toHaveCount(0);
  });

  test('unconfirmed Person identity keeps publishing unavailable without an enable action', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await mockPublishingBase(page, statusPayload({
      state: 'unavailable',
      message: 'Publishing is disabled because this deployment has not confirmed that the OIDC subject is a valid Person ID.',
      can_authorize: false,
      can_publish: false,
      person_urn_available: false,
      person_urn_status: 'identity_unconfirmed',
    }));
    await openPublishing(page);
    await expect(page.locator('#linkedin-publishing-badge')).toHaveText('Publishing unavailable');
    await expect(page.locator('#linkedin-publishing-root')).toContainText('has not confirmed that the OIDC subject is a valid Person ID');
    await expect(page.getByRole('button', { name: 'Continue to LinkedIn authorization' })).toHaveCount(0);
    await page.fill('#linkedin-publish-content', 'This must not be publishable.');
    await page.locator('#linkedin-publish-confirm').check();
    await expect(page.locator('#linkedin-publish-button')).toBeDisabled();
  });

  test('revoked permission requires reauthorization and hides the composer', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await mockPublishingBase(page, statusPayload({
      state: 'permission_revoked',
      message: 'LinkedIn publishing permission is marked revoked. Reauthorize publishing or continue using the LinkedIn profile connection.',
      can_authorize: true,
      can_publish: false,
      person_urn_available: false,
      person_urn_status: 'revoked',
    }));
    await openPublishing(page);
    await expect(page.locator('#linkedin-publishing-badge')).toHaveText('Permission revoked');
    await expect(page.getByRole('button', { name: 'Continue to LinkedIn authorization' })).toBeVisible();
    await expect(page.locator('#linkedin-publish-content')).toHaveCount(0);
  });

  test('expired authorization requires reauthorization before composing', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    await mockPublishingBase(page, statusPayload({
      state: 'authorization_expired',
      message: 'The LinkedIn access grant has expired. Reauthorize before publishing.',
      can_authorize: true,
      can_publish: false,
      person_urn_available: false,
      person_urn_status: 'expired',
    }));
    await openPublishing(page);
    await expect(page.locator('#linkedin-publishing-badge')).toHaveText('Expired');
    await expect(page.getByRole('button', { name: 'Continue to LinkedIn authorization' })).toBeVisible();
    await expect(page.locator('#linkedin-publish-content')).toHaveCount(0);
  });
});
