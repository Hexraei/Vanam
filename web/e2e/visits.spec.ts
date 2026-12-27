import { test, expect, type Page } from '@playwright/test'

// Offline end-to-end checks of the Visits page against the REAL `vanam serve`, its worker and the
// mock models. The fixture project holds one import that is copied but not prepared ("visits-card").
// The tests build on each other: the first one prepares it.

const origin = () => `http://127.0.0.1:${process.env.E2E_PORT}`
const shot = (page: Page, name: string) =>
  page.screenshot({ path: `e2e/screenshots/visits-${name}.png`, animations: 'disabled', fullPage: true })

async function openVisits(page: Page, name = process.env.E2E_USER as string, pw = process.env.E2E_PASSWORD as string) {
  await page.goto(`${origin()}/`)
  await page.getByLabel('Username').fill(name)
  await page.getByLabel('Password').fill(pw)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('link', { name: 'Visits', exact: true }).click()
  const picker = page.locator('.visits-picker select')
  const value = await picker.locator('option', { hasText: 'visits-card' }).getAttribute('value')
  await picker.selectOption(value)
}
/** Every photo on the page has arrived and is a picture. */
const photosLoaded = (page: Page) => expect.poll(() => page.locator('.visit-photo > img').evaluateAll(async (all) => {
  for (const i of all) i.scrollIntoView()
  window.scrollTo(0, 0)
  return all.length > 0 && all.every((i) => (i as HTMLImageElement).complete && (i as HTMLImageElement).naturalWidth > 0)
})).toBe(true)
const row = (page: Page, n: string) => page.getByRole('button', { name: new RegExp(`^Visit ${n}`) })

test.describe.configure({ mode: 'serial' })
test.use({ viewport: { width: 1440, height: 1088 } })

test('prepare, inspect a visit, detections, species, review', async ({ page }) => {
  // Preparing waits its turn behind the analysis of the cards the other tests imported.
  test.setTimeout(180_000)
  const errors: string[] = []
  const outside: string[] = []
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
  page.on('pageerror', (e) => errors.push(String(e)))
  page.on('request', (r) => { if (!r.url().startsWith(`${origin()}/`)) outside.push(r.url()) })
  await openVisits(page)
  await expect(page.getByRole('heading', { name: 'This import is not prepared yet' })).toBeVisible()
  await shot(page, 'prepare')
  await page.getByRole('button', { name: 'Prepare visits' }).click()
  await expect(page.getByRole('heading', { name: '5 visits from 10 files' })).toBeVisible({ timeout: 120_000 })
  await expect(page.getByText(/A gap of more than 30 seconds/)).toBeVisible()
  await expect(row(page, '01')).toContainText('3 photos')
  await photosLoaded(page)
  await shot(page, 'list')
  // Regression: review.css once styled each visit <li> as a grid, squeezing the row's cells into one
  // 110px column so the description, time and files text collided. No two cells may intersect now.
  for (const width of [1024, 1440, 1920]) {
    await page.setViewportSize({ width, height: 900 })
    const rows = await page.locator('.visit__row').evaluateAll((all) => all.map((r) => {
      const rowBox = r.getBoundingClientRect()
      return {
        row: [rowBox.left, rowBox.right],
        cells: [...r.children].map((c) => { const b = c.getBoundingClientRect(); return { l: b.left, r: b.right, w: b.width } }),
      }
    }))
    expect(rows.length).toBeGreaterThan(0)
    for (const { row: [left, right], cells } of rows) {
      expect(cells.every((c) => c.w > 0 && c.l >= left - 1 && c.r <= right + 1)).toBe(true)
      for (let i = 1; i < cells.length; i++) expect(cells[i].l).toBeGreaterThanOrEqual(cells[i - 1].r - 1)
    }
  }
  await page.setViewportSize({ width: 1440, height: 1088 })

  await row(page, '01').focus()
  await page.keyboard.press('Enter')
  await expect(row(page, '01')).toHaveAttribute('aria-expanded', 'true')
  await expect(row(page, '01').locator('.visit-photo > img')).toHaveCount(3)
  await photosLoaded(page)
  await shot(page, 'open')

  await page.getByRole('link', { name: 'Detection results' }).click()
  await expect(page.getByRole('heading', { name: 'Detection results' })).toBeFocused()
  await expect(page.locator('.visit-box').first()).toBeAttached()
  await photosLoaded(page)
  await shot(page, 'detections')
  await page.getByRole('link', { name: 'Species suggestions' }).click()
  await expect(page.getByRole('heading', { name: 'Species suggestions' })).toBeFocused()
  await photosLoaded(page)
  await shot(page, 'species')
  await page.getByRole('link', { name: 'Start ranger review' }).click()
  await expect(page).toHaveURL(`${origin()}/review`)
  expect(errors).toEqual([])
  expect(outside).toEqual([])
})

test('a ranger sees no photo that only a mock model has checked', async ({ page }) => {
  const photos: string[] = []
  page.on('request', (r) => { if (r.url().includes('/api/frames/')) photos.push(r.url()) })
  await openVisits(page, process.env.E2E_RANGER_USER, process.env.E2E_RANGER_PASSWORD)
  await expect(row(page, '01')).toBeVisible()
  await expect(page.getByRole('img', { name: 'Photo not shown' }).first()).toBeVisible()
  await expect(page.getByText(/person|vehicle/i)).toHaveCount(0)
  await page.waitForLoadState('networkidle')
  expect(photos).toEqual([])
  await shot(page, 'ranger')
})

for (const width of [1024, 1366]) {
  test(`no view scrolls sideways at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 768 })
    await openVisits(page)
    const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)
    await row(page, '01').click()
    expect(await fits()).toBe(true)
    await shot(page, `open-${width}`)
    await page.getByRole('link', { name: 'Detection results' }).click()
    await expect(page.locator('.visits-results')).toBeVisible()
    expect(await fits()).toBe(true)
    await page.getByRole('link', { name: 'Species suggestions' }).click()
    await expect(page.locator('.visits-species')).toBeVisible()
    expect(await fits()).toBe(true)
  })
}
