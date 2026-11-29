import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

const ORIGIN = 'http://127.0.0.1:8091'

// Enter via /review: the SPA sends a signed-out user to its login page.
async function openLogin(page: import('@playwright/test').Page) {
  await page.goto('/review')
  await expect(page.getByRole('button', { name: /log in/i })).toBeVisible()
}

async function login(page: import('@playwright/test').Page, name: string) {
  await openLogin(page)
  await page.getByLabel(/name/i).fill(name)
  await page.getByLabel(/password/i).fill(`${name}-password-1`)
  await page.getByRole('button', { name: /log in/i }).click()
}

test('ranger logs in and lands on /review', async ({ page }) => {
  await login(page, 'rani')
  await expect(page).toHaveURL(/\/review$/)
  await expect(page.getByTestId('mock-strip')).toBeVisible()
})

test('built page loads no external URLs', async ({ page }) => {
  const urls: string[] = []
  page.on('request', (req) => urls.push(req.url()))
  await login(page, 'rani')
  await expect(page).toHaveURL(/\/review$/)
  await page.waitForLoadState('networkidle')
  expect(urls.length).toBeGreaterThan(0)
  for (const url of urls) expect(url.startsWith(ORIGIN) || url.startsWith('data:')).toBe(true)
})

test('login page has no axe violations', async ({ page }) => {
  await openLogin(page)
  await expect(page.getByTestId('mock-strip')).toBeVisible()  // shown on every page
  const results = await new AxeBuilder({ page }).analyze()
  expect(results.violations).toEqual([])
})
