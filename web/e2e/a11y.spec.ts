import { expect, test, type Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { openReview } from './review-server'

// Automated accessibility scan (axe) of the Home, Import and review queue screens, against the
// TEST-ONLY fixture projects. Offline: axe runs inside the page.

const origin = () => `http://127.0.0.1:${process.env.E2E_PORT}`

async function signIn(page: Page) {
  await page.goto(`${origin()}/`)
  await page.getByLabel('Username').fill(process.env.E2E_USER as string)
  await page.getByLabel('Password').fill(process.env.E2E_PASSWORD as string)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('link', { name: 'Import SD card', exact: true })).toBeVisible()
}

// Violations present in the current screens, reported rather than redesigned here. Each is
// matched by rule id, so any NEW rule failing still fails the test. Remove an entry once fixed.
const KNOWN: Record<string, string[]> = {
  home: ['color-contrast'],
  import: ['color-contrast'],
  review: [],
}

const scan = async (page: Page, screen: keyof typeof KNOWN) =>
  (await new AxeBuilder({ page }).analyze()).violations
    .filter((v) => !KNOWN[screen].includes(v.id))
    .map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.map((n) => n.target.join(' ')) }))

test('Home has no axe violations', async ({ page }) => {
  await signIn(page)
  await expect(page.getByRole('heading', { name: /Overview for/ })).toBeVisible()
  expect(await scan(page, 'home')).toEqual([])
})

test('Import has no axe violations', async ({ page }) => {
  await signIn(page)
  await page.getByRole('link', { name: 'Import SD card', exact: true }).click()
  await expect(page).toHaveURL(/\/import$/)
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0)
  await expect(page.getByRole('heading', { level: 1, name: 'Import SD card' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Import history' })).toBeVisible()
  expect(await scan(page, 'import')).toEqual([])
})

test('review queue has no axe violations', async ({ page }) => {
  await openReview(page, 'ranger_')
  await expect(page.getByRole('heading', { name: 'Ranger review' })).toBeVisible()
  expect(await scan(page, 'review')).toEqual([])
})
