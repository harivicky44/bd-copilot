const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');
const { test: base, expect } = require('@playwright/test');

const PASSWORD = 'E2E!Passw0rd2026';
const USERS = {
  owner: { email: 'owner@e2e.test', name: 'Olivia Owner', alphaRole: 'Owner', betaRole: 'Admin' },
  admin: { email: 'admin@e2e.test', name: 'Avery Admin', alphaRole: 'Admin' },
  manager: { email: 'manager@e2e.test', name: 'Morgan Manager', alphaRole: 'Manager' },
  member: { email: 'member@e2e.test', name: 'Max Member', alphaRole: 'Member' },
  viewer: { email: 'viewer@e2e.test', name: 'Vera Viewer', alphaRole: 'Viewer' },
  betaOwner: { email: 'beta-owner@e2e.test', name: 'Bea Beta', betaRole: 'Owner' },
  betaMember: { email: 'beta-member@e2e.test', name: 'Ben Beta', betaRole: 'Member' },
  betaViewer: { email: 'beta-viewer@e2e.test', name: 'Val Beta', betaRole: 'Viewer' },
  existingInvitee: { email: 'existing-invitee@e2e.test', name: 'Evan Existing' },
  inactive: { email: 'inactive@e2e.test', name: 'Ian Inactive' },
};

const WORKSPACES = {
  alpha: '1F Alpha Studio',
  beta: '1F Beta Studio',
  empty: '1F Empty Studio',
  gamma: '1F Transfer Studio',
};

const RUN_DIR = process.env.BD_E2E_RUN_DIR;
const OUTBOX = RUN_DIR ? path.join(RUN_DIR, 'dev_outbox', 'invitations.jsonl') : null;
const EMAIL_OUTBOX = RUN_DIR ? path.join(RUN_DIR, 'dev_outbox', 'emails.jsonl') : null;
const PYTHON = process.env.BD_E2E_PYTHON || 'python';
const SCREENSHOT_DIR = process.env.BD_E2E_SCREENSHOT_DIR
  || path.resolve(__dirname, '..', '..', 'docs', 'screenshots', 'slice-1f');

const test = base.extend({
  page: async ({ page }, use) => {
    const pageErrors = [];
    page.on('pageerror', (error) => pageErrors.push(error));
    await use(page);
    if (pageErrors.length) {
      throw new Error(`Uncaught page error(s): ${pageErrors.map((error) => error.message).join(' | ')}`);
    }
  },
});

async function login(page, email, { choose = null, password = PASSWORD } = {}) {
  await page.goto('/');
  await page.waitForSelector('#login-form');
  await page.fill('#login-email', email);
  await page.fill('#login-password', password);
  await page.click('#login-submit');
  await page.waitForFunction(() => {
    const choice = document.querySelector('.workspace-choice');
    const app = document.getElementById('app-root');
    return Boolean(choice) || (app && !app.classList.contains('app-hidden'));
  }, null, { timeout: 15000 });

  if (await page.locator('.workspace-choice').count()) {
    const target = choose || WORKSPACES.alpha;
    await page.locator('.workspace-choice', { hasText: target }).first().click();
  }
  await page.waitForSelector('#main-workspace .page-main-title', { timeout: 15000 });
  await waitForWorkspaceApp(page);
}

async function waitForWorkspaceApp(page, workspaceName = null) {
  await page.waitForFunction((expected) => {
    if (!window.AppState || !window.AppState.currentWorkspace) return false;
    if (window.App && window.App.switchingWorkspace) return false;
    if (expected && window.AppState.currentWorkspace.name !== expected) return false;
    return document.getElementById('app-root') && !document.getElementById('app-root').classList.contains('app-hidden');
  }, workspaceName, { timeout: 20000 });
}

async function switchWorkspace(page, workspaceName) {
  await page.click('#workspace-switcher-trigger');
  await page.locator('[data-workspace-id]', { hasText: workspaceName }).first().click();
  await waitForWorkspaceApp(page, workspaceName);
}

async function logout(page) {
  await page.click('#workspace-switcher-trigger');
  await page.locator('[data-action="logout"]').click();
  await page.waitForSelector('#login-form', { timeout: 15000 });
}

async function openTeamTab(page, tab) {
  await page.goto('/#team');
  await page.waitForSelector('[data-team-tab]', { timeout: 15000 });
  const button = page.locator(`[data-team-tab="${tab}"]`);
  if (await button.count()) {
    await button.click();
  }
}

function readOutbox() {
  if (!OUTBOX || !fs.existsSync(OUTBOX)) return [];
  return fs.readFileSync(OUTBOX, 'utf8')
    .split('\n')
    .filter(Boolean)
    .map((line) => JSON.parse(line));
}

function latestInvitationToken(email) {
  const messages = readOutbox().filter((item) => item.email.toLowerCase() === email.toLowerCase());
  if (!messages.length) throw new Error(`No invitation found for ${email}`);
  return messages[messages.length - 1].token;
}

function latestEmailToken(type, email) {
  if (!EMAIL_OUTBOX || !fs.existsSync(EMAIL_OUTBOX)) return null;
  const messages = fs.readFileSync(EMAIL_OUTBOX, 'utf8')
    .split('\n')
    .filter(Boolean)
    .map((line) => JSON.parse(line))
    .filter((item) => item.type === type && item.email.toLowerCase() === email.toLowerCase());
  return messages.length ? messages[messages.length - 1].token : null;
}

function runDbTool(command, email) {
  return execFileSync(PYTHON, [path.join(__dirname, '..', 'scripts', 'db_tool.py'), command, '--email', email], {
    cwd: path.resolve(__dirname, '..', '..'),
    env: { ...process.env, BD_E2E_RUN_DIR: RUN_DIR },
    encoding: 'utf8',
  });
}

async function capture(page, name) {
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `${name}.png`) });
}

function invitationUrl(token) {
  return `/#invite?token=${encodeURIComponent(token)}`;
}

async function apiLogin(request, email, password = PASSWORD) {
  const response = await request.post('/api/auth/login', { data: { email, password } });
  return response;
}

module.exports = {
  test,
  expect,
  PASSWORD,
  USERS,
  WORKSPACES,
  RUN_DIR,
  OUTBOX,
  EMAIL_OUTBOX,
  SCREENSHOT_DIR,
  login,
  waitForWorkspaceApp,
  switchWorkspace,
  logout,
  openTeamTab,
  readOutbox,
  latestInvitationToken,
  latestEmailToken,
  runDbTool,
  capture,
  invitationUrl,
  apiLogin,
};
