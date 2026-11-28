const { test, expect, USERS, WORKSPACES, login } = require('./fixtures');

async function csrfHeader(page) {
  const cookie = (await page.context().cookies()).find((item) => item.name === 'bd_csrf');
  return { 'X-CSRF-Token': cookie.value };
}

async function apiPut(page, url, data) {
  return page.request.put(url, {
    headers: await csrfHeader(page),
    data,
  });
}

test.describe('User-supplied LinkedIn CRM references', () => {
  test('lead detail shows the normalized URL, provenance and safe external action', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const leads = await (await page.request.get('/api/leads')).json();
    const lead = leads.find((item) => item.full_name === 'Alice Alpha');
    expect(lead).toBeTruthy();

    const normalized = 'https://www.linkedin.com/in/Alice-Phase4C';
    const updated = await apiPut(page, `/api/leads/${lead.id}`, {
      linkedin_url: 'http://LinkedIn.com/in/Alice-Phase4C/?trk=profile',
    });
    expect(updated.status()).toBe(200);
    const updatedLead = await updated.json();
    expect(updatedLead.linkedin_url).toBe(normalized);
    expect(updatedLead.provenance.linkedin_url).toBe('user_entered');

    await page.goto(`/#relationships?id=${lead.id}`);
    await expect(page.locator('.lead-header-card')).toContainText('Alice Alpha');
    const card = page.locator('.card').filter({ hasText: 'LinkedIn Profile Reference' });
    await expect(card).toBeVisible();
    await expect(card).toContainText('User entered');
    await expect(card).toContainText('External site; opens in a new browser tab');
    await expect(card).toContainText('did not fetch or verify');
    await expect(card).toContainText(normalized);
    const link = card.getByRole('link', { name: /Open LinkedIn profile/ });
    await expect(link).toHaveAttribute('href', normalized);
    await expect(link).toHaveAttribute('target', '_blank');
    await expect(link).toHaveAttribute('rel', /noopener/);
    await expect(link).toHaveAttribute('rel', /noreferrer/);
    await expect(card.getByRole('button', { name: 'Copy URL' })).toBeVisible();

    const invalid = await apiPut(page, `/api/leads/${lead.id}`, {
      linkedin_url: 'https://www.linkedin.com.attacker.example/in/Alices',
    });
    expect(invalid.status()).toBe(422);
    expect(JSON.stringify(await invalid.json())).toContain('linkedin.com only');

    const removed = await apiPut(page, `/api/leads/${lead.id}`, {
      linkedin_url: null,
    });
    expect(removed.status()).toBe(200);
    expect((await removed.json()).linkedin_url).toBeNull();
    await page.reload();
    await expect(page.locator('.card').filter({ hasText: 'LinkedIn Profile Reference' })).toContainText(
      'No LinkedIn profile URL is recorded'
    );
  });

  test('account creation accepts a company page URL and displays its provenance', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const suffix = Date.now().toString().slice(-7);
    const companyName = `Phase4C Browser Studio ${suffix}`;
    const linkedinUrl = `https://www.linkedin.com/company/phase4c-browser-${suffix}`;

    await page.goto('/#accounts');
    await page.getByRole('button', { name: '+ New', exact: true }).click();
    await page.fill('#new-comp-name', companyName);
    await page.fill('#new-comp-linkedin', linkedinUrl);
    await page.locator('#active-modal button[type="submit"]').click();
    await expect(page.locator('.toast', { hasText: `${companyName}" created` })).toBeVisible();

    const card = page.locator('.card').filter({ hasText: 'LinkedIn Company Page Reference' });
    await expect(card).toBeVisible();
    await expect(card).toContainText('User entered');
    await expect(card).toContainText(linkedinUrl);
    await expect(card).toContainText('did not fetch or verify');
    const link = card.getByRole('link', { name: /Open LinkedIn company page/ });
    await expect(link).toHaveAttribute('href', linkedinUrl);
    await expect(link).toHaveAttribute('target', '_blank');
    await expect(link).toHaveAttribute('rel', /noopener/);
    await expect(link).toHaveAttribute('rel', /noreferrer/);
  });

  test('company URL validation rejects a personal profile in the company field', async ({ page }) => {
    await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
    const suffix = Date.now().toString().slice(-7);
    await page.goto('/#accounts');
    await page.getByRole('button', { name: '+ New', exact: true }).click();
    await page.fill('#new-comp-name', `Phase4C Invalid Company ${suffix}`);
    await page.fill('#new-comp-linkedin', 'https://www.linkedin.com/in/not-a-company');
    await page.locator('#active-modal button[type="submit"]').click();
    await expect(page.locator('.toast', { hasText: 'company page' })).toBeVisible();
    await expect(page.locator('.toast', { hasText: `Invalid Company ${suffix}" created` })).toHaveCount(0);
  });
});
