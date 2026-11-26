const path = require('path');
const os = require('os');
const { defineConfig, devices } = require('@playwright/test');

const runId = process.env.BD_E2E_RUN_ID || `run-${process.pid}-${Date.now()}`;
const runDir = process.env.BD_E2E_RUN_DIR || path.join(os.tmpdir(), 'bd_copilot_e2e', runId);
process.env.BD_E2E_RUN_DIR = runDir;

const port = Number(process.env.BD_E2E_PORT || 8137);
const baseURL = `http://127.0.0.1:${port}`;
process.env.BD_E2E_BASE_URL = baseURL;

const python = process.env.BD_E2E_PYTHON || 'python';

module.exports = defineConfig({
  testDir: './tests',
  outputDir: './test-results',
  timeout: 90000,
  expect: { timeout: 10000 },
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: [
    ['list'],
    ['html', { outputFolder: 'playwright-report', open: 'never' }],
  ],
  globalTeardown: require.resolve('./global-teardown.js'),
  use: {
    ...devices['Desktop Chrome'],
    baseURL,
    viewport: { width: 1440, height: 900 },
    timezoneId: 'UTC',
    locale: 'en-US',
    trace: 'off',
    screenshot: 'only-on-failure',
    video: 'off',
    actionTimeout: 15000,
    navigationTimeout: 30000,
  },
  webServer: {
    command: `"${python}" scripts/serve.py`,
    url: `${baseURL}/health`,
    reuseExistingServer: false,
    timeout: 120000,
    env: {
      ...process.env,
      BD_E2E_RUN_DIR: runDir,
      BD_E2E_PORT: String(port),
      BD_E2E_PYTHON: python,
    },
  },
});
