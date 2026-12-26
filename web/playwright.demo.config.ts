import { defineConfig, devices } from '@playwright/test'

// Walks the hosted-demo build served by `vite preview`. Run `npm run build:demo` first.
export default defineConfig({
  testDir: 'e2e-demo',
  testMatch: '**/*.spec.ts',
  outputDir: 'test-results-demo',
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: { baseURL: process.env.DEMO_URL ?? 'http://127.0.0.1:4173', trace: 'retain-on-failure' },
  webServer: process.env.DEMO_URL ? undefined : {
    command: 'npm run preview:demo', url: 'http://127.0.0.1:4173', reuseExistingServer: true, timeout: 60_000,
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
