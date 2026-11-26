const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

module.exports = async () => {
  const runDir = process.env.BD_E2E_RUN_DIR;
  if (!runDir) return;

  const runtimePath = path.join(runDir, 'runtime.json');
  if (fs.existsSync(runtimePath)) {
    try {
      const runtime = JSON.parse(fs.readFileSync(runtimePath, 'utf8'));
      if (runtime.pid) {
        if (process.platform === 'win32') {
          execFileSync('taskkill', ['/PID', String(runtime.pid), '/T', '/F'], { stdio: 'ignore' });
        } else {
          process.kill(runtime.pid, 'SIGTERM');
        }
      }
    } catch (error) {
      // The web server normally exits before teardown. Ignore a stale PID.
    }
  }

  await new Promise((resolve) => setTimeout(resolve, 1200));
  try {
    fs.rmSync(runDir, { recursive: true, force: true, maxRetries: 20, retryDelay: 250 });
    const parent = path.dirname(runDir);
    if (fs.existsSync(parent) && fs.readdirSync(parent).length === 0) {
      fs.rmdirSync(parent);
    }
  } catch (error) {
    console.warn(`Unable to remove E2E runtime directory: ${runDir}`);
  }
};
