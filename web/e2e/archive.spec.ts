import { test, expect, type Page } from '@playwright/test'
import { mockPending } from './pending'

// Archive against the REAL `vanam serve`: a TEST-ONLY card is imported and analysed by the mock
// models, then events without a box are archived, undone, restored and audited.
// The tests share one project and build on each other.
test.describe.configure({ mode: 'serial' })
test.use({ viewport: { width: 1366, height: 768 } })

const origin = () => `http://127.0.0.1:${process.env.E2E_PORT}`
const shots = 'e2e/screenshots'
const errors: string[] = []

async function signIn(page: Page, name = process.env.E2E_USER as string, pw = process.env.E2E_PASSWORD as string) {
  errors.length = 0
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
  page.on('pageerror', (e) => errors.push(String(e)))
  page.on('request', (r) => { if (!r.url().startsWith(`${origin()}/`)) errors.push(`outside: ${r.url()}`) })
  await mockPending(page)
  await page.goto(`${origin()}/`)
  await page.getByLabel('Username').fill(name)
  await page.getByLabel('Password').fill(pw)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('link', { name: 'Archive', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Check possible empties' })).toBeVisible()
}
const shot = (page: Page, name: string) =>
  page.screenshot({ path: `${shots}/archive-${name}.png`, animations: 'disabled', fullPage: true })
const boxes = (page: Page) => page.getByRole('checkbox', { name: /^Select detection event/ })
const open = (page: Page, name: RegExp) => page.getByRole('main').getByRole('link', { name }).click()

test('archive two events, undo with U, archive again', async ({ page }) => {
  test.setTimeout(120_000)
  await signIn(page)
  await page.getByRole('link', { name: 'Import SD card', exact: true }).click()
  await page.getByRole('radio', { name: /card-archive\b/ }).check()
  await page.getByLabel('Camera').selectOption('CAM-01')
  await page.getByRole('button', { name: 'Start import' }).click()
  await expect(page.getByRole('button', { name: 'Import another card' })).toBeVisible({ timeout: 90_000 })
  await page.getByRole('link', { name: 'Archive', exact: true }).click()
  await expect(boxes(page).nth(2)).toBeEnabled()
  const before = await boxes(page).count()
  await shot(page, 'empties')

  await boxes(page).nth(0).check()
  await boxes(page).nth(1).check()
  await expect(page.getByText('2 detection events', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Archive selected' }).click()
  await expect(page.getByText('2 detection events archived.')).toBeVisible()
  await expect(boxes(page)).toHaveCount(before - 2)
  await page.keyboard.press('u')
  await expect(page.getByText('Undone. 2 detection events are back in review.')).toBeVisible()
  await expect(boxes(page)).toHaveCount(before)

  // One through the full view, with the keyboard only.
  await page.getByRole('button', { name: /^Open full image/ }).nth(0).press('Enter')
  await expect(page.getByRole('button', { name: 'Select for archive' })).toBeEnabled()
  await shot(page, 'full')
  await page.getByRole('button', { name: 'Select for archive' }).press('Space')
  await page.getByRole('button', { name: 'Back to the list' }).press('Enter')
  await expect(boxes(page).nth(0)).toBeChecked()
  await expect(boxes(page).nth(2)).toBeEnabled()
  await boxes(page).nth(1).press('Space')
  await boxes(page).nth(2).press('Space')
  await page.getByRole('button', { name: 'Archive selected' }).press('Enter')
  await expect(page.getByText('3 detection events archived.')).toBeVisible()
  expect(errors).toEqual([])
})

test('restore one event from the archive list', async ({ page }) => {
  await signIn(page)
  await open(page, /^Archived detection events/)
  const restore = page.getByRole('button', { name: /^Restore detection event/ })
  await expect(restore).toHaveCount(3)
  await shot(page, 'list')
  await restore.first().click()
  await expect(page.getByText(/^Detection event \d+ is back in review\.$/)).toBeVisible()
  await expect(restore).toHaveCount(2)
  expect(errors).toEqual([])
})

test('audit: draw, keep one, find one, and read the result', async ({ page }) => {
  await signIn(page)
  await open(page, /^Random audit/)
  await page.getByRole('button', { name: 'Draw a random sample' }).click()
  await expect(page.getByRole('button', { name: /Nothing visible/ })).toBeEnabled()
  await shot(page, 'audit')
  await page.keyboard.press('e')
  await page.keyboard.press('Enter')
  await expect(page.getByText('Answer saved. The event stays in the archive.')).toBeVisible()
  await expect(page.getByText('1 of 2 photos answered.', { exact: false })).toBeVisible()
  await expect(page.getByRole('button', { name: /Something is here/ })).toBeEnabled()
  await page.keyboard.press('r')
  await page.keyboard.press('w')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Detection event restored' })).toBeVisible()
  await shot(page, 'restored')
  await page.keyboard.press('Enter')
  // 1 of 2: the exact 95% interval runs from 1.25...% to 98.74...%.
  await expect(page.getByText('was missed: 1.2% to 98.8%.', { exact: false })).toBeVisible()
  await expect(page.getByText('Mock run: this result says nothing about real photos.')).toBeVisible()
  await expect(page.getByText('Miss-rate limit: not configured', { exact: false })).toBeVisible()
  await shot(page, 'result')
  await page.getByRole('main').getByRole('link', { name: 'Back' }).click()
  await open(page, /^Archived detection events/)
  await expect(page.getByRole('button', { name: /^Restore detection event/ })).toHaveCount(1)
  expect(errors).toEqual([])
})

test('the policy page is off and has nothing to press', async ({ page }) => {
  await signIn(page)
  await open(page, /^Officer controls/)
  await expect(page.getByRole('heading', { name: 'Auto-archive policy' })).toBeVisible()
  await expect(page.getByText('Off', { exact: true })).toBeVisible()
  await expect(page.getByText('Not configured')).toHaveCount(1) // the fixture sets the sample size only
  await expect(page.getByRole('main').getByRole('button')).toHaveCount(0)
  await shot(page, 'policy')
  expect(errors).toEqual([])
})

test('protection can look but not change anything', async ({ page }) => {
  await signIn(page, process.env.E2E_PROTECTION_USER, process.env.E2E_PROTECTION_PASSWORD)
  await expect(page.getByText('Your role can look at the archive but not change it.')).toBeVisible()
  await expect(page.getByRole('checkbox')).toHaveCount(0)
  await page.goto(`${origin()}/archive/audit`)
  await expect(page.getByText('Range officers and admins run the random audit.')).toBeVisible()
  expect(errors).toEqual([])
})

test('reduced motion: the archive screens do not animate', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await signIn(page)
  const slowest = await page.evaluate(() => Math.max(...[...document.querySelectorAll('.archive, .archive *')]
    .flatMap((el) => { const s = getComputedStyle(el); return [s.animationDuration, s.transitionDuration] })
    .flatMap((d) => d.split(',').map(parseFloat))))
  expect(slowest).toBeLessThan(0.001)
})
