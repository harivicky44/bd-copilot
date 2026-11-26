const { test, expect, USERS, WORKSPACES, login } = require('./fixtures');

async function csrfHeader(page) {
  const cookie = (await page.context().cookies()).find((item) => item.name === 'bd_csrf');
  return { 'X-CSRF-Token': cookie.value };
}

async function apiJson(page, url, options = {}) {
  const response = await page.request.get(url, options);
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

async function apiDelete(page, url) {
  const response = await page.request.delete(url, { headers: await csrfHeader(page) });
  expect(response.status()).toBe(200);
  return response.json();
}

async function expectToast(page, text) {
  await expect(page.locator('.toast', { hasText: text }).last()).toBeVisible();
}

test.describe('Contact and account lifecycle', () => {
  test('lead edit, owner reassignment, notes, history, duplicate warning and archive', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const suffix = Date.now().toString().slice(-7);
    const companyName = `P2C Lead Company ${suffix}`;
    const leadFirst = `P2C Lead ${suffix}`;
    const company = await apiPost(page, '/api/companies', { company_name: companyName });
    const lead = await apiPost(page, '/api/leads', {
      first_name: leadFirst,
      last_name: 'Lifecycle',
      designation: 'Producer',
      company_id: company.id,
      email: `p2c-lead-${suffix}@example.test`,
    });

    await page.goto('/#relationships');
    await page.locator('#lead-master-search').fill(leadFirst);
    await expect(page.locator('.master-item-row', { hasText: leadFirst })).toBeVisible();
    await page.locator('.master-item-row', { hasText: leadFirst }).click();
    await expect(page.locator('.lead-title-name')).toContainText(leadFirst);

    await page.locator('.lead-status-control-box').getByRole('button', { name: 'Change' }).click();
    await page.selectOption('#assign-lead-owner', { label: USERS.manager.name });
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'owner updated');
    await expect(page.locator('.lead-status-control-box')).toContainText(USERS.manager.name);

    await page.locator('.lead-header-card').getByRole('button', { name: 'Edit', exact: true }).click();
    await page.fill('#edit-lead-desig', 'Head of Production');
    await page.selectOption('#edit-lead-stage', 'Connected');
    await page.fill('#edit-lead-follow-up', '2026-09-20T10:30');
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'Lead updated');

    await page.getByRole('button', { name: 'Notes', exact: true }).click();
    await page.getByRole('button', { name: '+ Add Note' }).click();
    await page.fill('#new-lead-note', `Persistent lifecycle note ${suffix}`);
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'Note saved');
    await expect(page.locator('#relationship-tab-content')).toContainText(`Persistent lifecycle note ${suffix}`);

    await page.goto(`/#relationships?id=${lead.id}`);
    await page.getByRole('button', { name: 'Notes', exact: true }).click();
    await expect(page.locator('#relationship-tab-content')).toContainText(`Persistent lifecycle note ${suffix}`);
    await page.getByRole('button', { name: 'History', exact: true }).click();
    await expect(page.locator('#relationship-tab-content')).toContainText('lead reassigned');
    await expect(page.locator('#relationship-tab-content')).toContainText('lead stage changed');

    await page.getByRole('button', { name: '+ New' }).click();
    await page.fill('#lead-fn', leadFirst);
    await page.fill('#lead-ln', 'Lifecycle');
    await page.selectOption('#lead-comp-id', String(company.id));
    await page.fill('#lead-desig', 'Producer');
    await page.fill('#lead-email', `p2c-lead-${suffix}@example.test`);
    await page.locator('#active-modal button[type="submit"]').click();
    await expect(page.locator('#active-modal')).toContainText('Lead duplicate warning');
    await page.getByRole('button', { name: 'Continue anyway' }).click();
    await expectToast(page, 'created');

    await page.goto('/#mission-control');
    await page.goto(`/#relationships?id=${lead.id}`);
    await expect(page.locator('.lead-status-control-box')).toContainText(`LEAD-${String(lead.id).padStart(5, '0')}`);
    await page.locator('.lead-header-card').getByRole('button', { name: 'Delete' }).click();
    await expect(page.locator('#active-modal')).toContainText('Impact Review');
    await page.getByRole('button', { name: 'Archive Lead' }).click();
    await expectToast(page, 'archived');
    expect((await page.request.get(`/api/leads/${lead.id}`)).status()).toBe(404);
  });

  test('company edit, owner reassignment, notes, history, duplicate warning and archive', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const suffix = Date.now().toString().slice(-7);
    const companyName = `P2C Account ${suffix}`;
    const company = await apiPost(page, '/api/companies', {
      company_name: companyName,
      company_code: `P2C${suffix.slice(-4)}`,
      website: `https://p2c-${suffix}.test`,
    });
    const lead = await apiPost(page, '/api/leads', {
      first_name: 'P2C',
      last_name: `Account Lead ${suffix}`,
      designation: 'Producer',
      company_id: company.id,
    });

    await page.goto('/#accounts');
    await page.locator('.master-list-panel input[placeholder="Search accounts..."]').fill(companyName);
    await expect(page.locator('.master-item-row', { hasText: companyName })).toBeVisible();
    await page.locator('.master-item-row', { hasText: companyName }).click();
    await expect(page.locator('.company-name-heading')).toHaveText(companyName);

    await page.locator('.lead-header-card').getByRole('button', { name: 'Edit', exact: true }).click();
    await page.fill('#edit-comp-industry', 'Independent Studio');
    await page.selectOption('#edit-comp-priority', 'High');
    await page.selectOption('#edit-comp-status', 'Nurturing');
    await page.selectOption('#edit-comp-owner', { label: USERS.manager.name });
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'Company updated');
    await expect(page.locator('.company-identity-info')).toContainText(USERS.manager.name);

    await page.getByRole('button', { name: 'Notes', exact: true }).click();
    await page.getByRole('button', { name: '+ Add Note' }).click();
    await page.fill('#new-company-note', `Persistent account note ${suffix}`);
    await page.locator('#active-modal button[type="submit"]').click();
    await expectToast(page, 'Note saved');
    await expect(page.locator('#account-tab-content')).toContainText(`Persistent account note ${suffix}`);

    await page.getByRole('button', { name: 'History', exact: true }).click();
    await expect(page.locator('#account-tab-content')).toContainText('company reassigned');
    await expect(page.locator('#account-tab-content')).toContainText('company relationship status changed');

    await page.getByRole('button', { name: '+ New' }).click();
    await page.fill('#new-comp-name', companyName);
    await page.fill('#new-comp-code', `DUP${suffix.slice(-4)}`);
    await page.fill('#new-comp-website', `https://p2c-duplicate-${suffix}.test`);
    await page.locator('#active-modal button[type="submit"]').click();
    await expect(page.locator('#active-modal')).toContainText('Company duplicate warning');
    await page.getByRole('button', { name: 'Continue anyway' }).click();
    await expectToast(page, 'created');

    await page.goto(`/#accounts?id=${company.id}`);
    await page.locator('.lead-header-card').getByRole('button', { name: 'Delete' }).click();
    await expect(page.locator('#active-modal')).toContainText('Impact Review');
    await page.getByRole('button', { name: 'Archive Company' }).click();
    await expectToast(page, 'archived');
    expect((await page.request.get(`/api/companies/${company.id}`)).status()).toBe(404);
    expect((await page.request.get(`/api/leads/${lead.id}`)).status()).toBe(404);
  });

  test('viewer cannot edit, reassign or delete lifecycle records', async ({ page }) => {
    await login(page, USERS.viewer.email, { choose: WORKSPACES.alpha });
    const leads = await apiJson(page, '/api/leads');
    await page.goto(`/#relationships?id=${leads[0].id}`);
    await expect(page.locator('.lead-header-card')).toBeVisible();
    await expect(page.locator('.lead-header-card').getByRole('button', { name: 'Edit' })).toHaveCount(0);
    await expect(page.locator('.lead-header-card').getByRole('button', { name: 'Delete' })).toHaveCount(0);
    await expect(page.locator('.lead-status-control-box select')).toBeDisabled();

    const companies = await apiJson(page, '/api/companies');
    await page.goto(`/#accounts?id=${companies[0].id}`);
    await expect(page.locator('.lead-header-card').getByRole('button', { name: 'Edit' })).toHaveCount(0);
    await expect(page.locator('.lead-header-card').getByRole('button', { name: 'Delete' })).toHaveCount(0);
  });
});
