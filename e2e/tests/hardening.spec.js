const { test, expect, USERS, WORKSPACES, login } = require('./fixtures');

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

async function apiPut(page, url, data) {
  const response = await page.request.put(url, {
    headers: await csrfHeader(page),
    data,
  });
  expect(response.status()).toBe(200);
  return response.json();
}

async function apiDelete(page, url) {
  const response = await page.request.delete(url, {
    headers: await csrfHeader(page),
  });
  expect(response.status()).toBe(200);
  return response.json();
}

async function expectToast(page, text) {
  await expect(page.locator('.toast', { hasText: text }).last()).toBeVisible();
}

test.describe('Phase 2F hardening', () => {
  test('collection pagination supports page-size changes and next navigation', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const suffix = Date.now().toString().slice(-7);
    for (let index = 0; index < 12; index += 1) {
      await apiPost(page, '/api/companies', {
        company_name: `P2F Pagination Company ${suffix} ${index}`,
        company_code: `P2F${suffix.slice(-3)}${index}`,
      });
    }

    await page.goto('/#accounts');
    await expect(page.locator('.pagination-bar')).toBeVisible();
    const sizeSelect = page.locator('.pagination-bar select');
    await sizeSelect.selectOption('10');
    await expect(page.locator('.pagination-bar')).toContainText('Page 1 of');
    await page.getByRole('button', { name: 'Next' }).click();
    await expect(page.locator('.pagination-bar')).toContainText('Page 2 of');
    await expect(page.locator('#main-workspace')).not.toContainText('Failed to load Accounts');
  });

  test('stale edit is preserved and offers a latest-version reload', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const suffix = Date.now().toString().slice(-7);
    const company = await apiPost(page, '/api/companies', {
      company_name: `P2F Conflict Company ${suffix}`,
    });
    const lead = await apiPost(page, '/api/leads', {
      first_name: 'P2F',
      last_name: `Conflict ${suffix}`,
      designation: 'Producer',
      company_id: company.id,
    });

    await page.goto(`/#relationships?id=${lead.id}`);
    await expect(page.locator('.lead-title-name')).toContainText(`P2F Conflict ${suffix}`);
    await page.locator('.lead-header-card').getByRole('button', { name: 'Edit', exact: true }).click();
    await page.fill('#edit-lead-desig', 'Unsaved browser designation');

    await apiPut(page, `/api/leads/${lead.id}`, {
      designation: 'Server-side designation',
      expected_version: lead.version,
    });
    await page.locator('#active-modal button[type="submit"]').click();
    await expect(page.locator('#version-conflict-banner')).toContainText('changed in another session');
    await expect(page.locator('#edit-lead-desig')).toHaveValue('Unsaved browser designation');
    await page.getByRole('button', { name: 'Reload latest' }).click();
    await expect(page.locator('#main-workspace')).toContainText('Server-side designation');
  });

  test('audit filters, record history and archived restore are available', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const suffix = Date.now().toString().slice(-7);
    const company = await apiPost(page, '/api/companies', {
      company_name: `P2F Audit Company ${suffix}`,
    });
    const lead = await apiPost(page, '/api/leads', {
      first_name: 'P2F',
      last_name: `Audit ${suffix}`,
      designation: 'Producer',
      company_id: company.id,
    });

    await page.goto('/#team?tab=audit');
    await page.waitForSelector('#audit-filter-entity');
    await page.selectOption('#audit-filter-entity', 'lead');
    await page.fill('#audit-filter-action', 'lead.');
    await page.getByRole('button', { name: 'Apply' }).click();
    await expect(page.locator('.team-audit-table')).toContainText('lead.created');
    await expect(page.locator('.pagination-bar')).toContainText('result');

    await apiDelete(page, `/api/leads/${lead.id}?confirm=true`);
    await page.goto('/#settings');
    await page.waitForSelector('.settings-cards-grid');
    await page.locator('.settings-card', { hasText: 'Archived Records' }).click();
    await expect(page.locator('#active-drawer')).toContainText('Archived records');
    await page.selectOption('#archive-entity', 'lead');
    await expect.poll(async () => page.evaluate(() => SettingsPage.archiveState.entity)).toBe('lead');
    const archiveList = page.locator('#archive-record-list');
    await expect(archiveList).toContainText(`P2F Audit ${suffix}`);
    await archiveList
      .locator('tr', { hasText: `P2F Audit ${suffix}` })
      .getByRole('button', { name: 'Restore' })
      .click();
    await page.getByRole('button', { name: 'Restore record' }).click();
    await expectToast(page, 'Record restored');
    expect((await page.request.get(`/api/leads/${lead.id}`)).status()).toBe(200);

    const history = await apiJson(page, `/api/audit/entity/lead/${lead.id}`);
    expect(history.audit_events.some((event) => event.action === 'lead.restored')).toBe(true);
  });
});
