import { defineConfig, devices } from '@playwright/test'

// Two suites:
// - e2e/*.spec.ts: the built dashboard with a made-up cluster (backend/tests/sim/serve.py).
//   Needs no cluster: `make test-ui`.
// - e2e/lab/: the dev server and a backend that reads the mock lab. Run by deploy/verify_ui.sh,
//   which starts that backend and sets EKSPLAIN_E2E=lab.
const lab = process.env.EKSPLAIN_E2E === 'lab'
const url = lab ? 'http://localhost:5173' : 'http://127.0.0.1:8123'

export default defineConfig({
  testDir: lab ? './e2e/lab' : './e2e',
  testIgnore: lab ? [] : ['lab/**'],
  timeout: 30_000,
  expect: { timeout: 10_000 },
  // The specs share one backend.
  workers: 1,
  reporter: [['list']],
  use: {
    ...devices['Desktop Chrome'],
    baseURL: url,
    trace: 'retain-on-failure',
    // For a machine that already has a Chromium of another version.
    launchOptions: { executablePath: process.env.CHROMIUM_PATH },
  },
  webServer: {
    command: lab ? 'npm run dev' : '../backend/.venv/bin/python -m tests.sim.serve --port 8123',
    cwd: lab ? undefined : '../backend',
    url,
    reuseExistingServer: !process.env.CI,
    timeout: 30_000,
  },
})
