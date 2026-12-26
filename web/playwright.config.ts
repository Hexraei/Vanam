import { defineConfig, devices } from '@playwright/test'

// Offline end-to-end tests. e2e/global-setup.ts builds a TEST-ONLY project, starts
// `vanam serve` on a free loopback port and tears the process tree down afterwards.
// It needs the built bundle: run `npm run build` first.
export default defineConfig({
  testDir: 'e2e',
  testMatch: '**/*.spec.ts',
  outputDir: 'test-results',
  globalSetup: './e2e/global-setup.ts',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: !!process.env.CI,
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
  use: { trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
