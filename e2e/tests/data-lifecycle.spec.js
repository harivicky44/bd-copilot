const fs = require('fs');
const {
  test,
  expect,
  login,
  USERS,
  WORKSPACES,
} = require('./fixtures');

async function openDataPrivacy(page) {
  await page.goto('/#settings');
  await page.locator('.settings-card', { hasText: 'Data & Privacy' }).click();
  await expect(page.locator('#data-privacy-root')).toContainText('Your export history');
}

test('owner can create and download encrypted account and workspace exports', async ({ page }) => {
  await login(page, USERS.owner.email, { choose: WORKSPACES.alpha });
  await openDataPrivacy(page);

  await page.getByRole('button', { name: 'Create account export' }).click();
  await expect(page.locator('#data-privacy-root')).toContainText('Account export');
  const downloadPromise = page.waitForEvent('download');
  await page.locator('.data-export-row[data-export-scope="account"]').getByRole('button', { name: 'Download' }).first().click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/^bd_copilot_account_.*\.zip$/);
  const path = await download.path();
  expect(fs.statSync(path).size).toBeGreaterThan(0);

  await page.getByRole('button', { name: 'Create workspace export' }).click();
  await expect(page.locator('#data-privacy-root')).toContainText('Workspace export');
  const workspaceDownloadPromise = page.waitForEvent('download');
  await page.locator('.data-export-row[data-export-scope="workspace"]').getByRole('button', { name: 'Download' }).first().click();
  const workspaceDownload = await workspaceDownloadPromise;
  expect(workspaceDownload.suggestedFilename()).toMatch(/^bd_copilot_workspace_.*\.zip$/);
  const workspacePath = await workspaceDownload.path();
  expect(fs.statSync(workspacePath).size).toBeGreaterThan(0);
});

test('non-owner cannot see workspace export or destructive workspace controls', async ({ page }) => {
  await login(page, USERS.member.email, { choose: WORKSPACES.alpha });
  await openDataPrivacy(page);
  await expect(page.getByRole('button', { name: 'Create account export' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Create workspace export' })).toHaveCount(0);
  await expect(page.getByText('Request workspace deletion')).toHaveCount(0);
});
