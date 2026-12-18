import { defineConfig, devices } from '@playwright/test'

// Runs against `npm run dev` (Vite) + a real kdiag backend pointed at the VM
// cluster — see deploy/verify_phase_4.sh for how the backend + scenario subset are
// started/applied/cleaned up around this. webServer below starts Vite itself; the
// backend is NOT started here (it needs VM-specific env vars the orchestrating
// shell script sets up).
export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: 'http://localhost:5173',
    trace: 'retain-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  webServer: {
    command: 'npm run dev',
    url: 'http://localhost:5173',
    reuseExistingServer: !process.env.CI,
    timeout: 30_000,
  },
})
