import { defineConfig, devices } from '@playwright/test'

const PORT = 8091

export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  // One shared demo server whose data the specs change: run them one at a time.
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    viewport: { width: 1366, height: 768 },
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1366, height: 768 } } }],
  webServer: {
    command: `uv run python ../scripts/e2e_server.py --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/i18n/en`,
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
})
