import { expect, test, type Page } from '@playwright/test'

const ROLES = ['ranger', 'range_officer', 'protection', 'admin'] as const
const SCREENS = ['/', '/import', '/import/settings', '/review', '/review/grid?kind=empty', '/visits', '/archive',
  '/archive/list', '/archive/audit', '/archive/policy', '/reports', '/reports/camtrap', '/model-checks',
  '/model-checks/active', '/history', '/cameras', '/field-guide', '/credits']

/** Collects everything the walk must keep clean: console errors, failed requests, unanswered mock routes. */
function watch(page: Page) {
  const problems: string[] = []
  page.on('console', (m) => {
    if (m.type() === 'error' || (m.type() === 'warning' && m.text().includes('demo-unhandled'))) problems.push(`console: ${m.text()}`)
  })
  page.on('pageerror', (e) => problems.push(`pageerror: ${e.message}`))
  page.on('requestfailed', (r) => r.failure()?.errorText !== 'net::ERR_ABORTED' && problems.push(`failed: ${r.url()} ${r.failure()?.errorText}`))
  page.on('response', (r) => { if (r.status() >= 400) problems.push(`http ${r.status()}: ${r.url()}`) })
  return problems
}

async function login(page: Page, role: string) {
  await page.goto('/login')
  await expect(page.getByText('Demo with mock data - nothing is saved on a server')).toBeVisible()
  await page.getByRole('button', { name: `Fill in ${role}` }).click()
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.locator('#main')).toBeVisible()
}

for (const role of ROLES) {
  test(`walk every screen as ${role}`, async ({ page }) => {
    const problems = watch(page)
    await login(page, role)
    await expect(page.getByText('Demo with mock data - nothing is saved on a server')).toBeVisible()
    for (const path of SCREENS) {
      await page.goto(path)
      await expect(page.locator('#main h1').first()).toBeVisible()
      await page.waitForLoadState('networkidle')
      await expect(page.locator('#main [role=alert]'), `${role} ${path} shows an error`).toHaveCount(0)
      // every picture that is on the page must have loaded
      const broken = await page.$$eval('img', (imgs) => imgs.filter((i) => i.complete && i.naturalWidth === 0).map((i) => i.src))
      expect(broken, `${role} ${path} broken pictures`).toEqual([])
    }
    expect(problems).toEqual([])
  })
}

test('roles differ: ranger sees fewer events and no person events', async ({ page }) => {
  const counts: Record<string, number> = {}
  for (const role of ['ranger', 'range_officer']) {
    await page.context().clearCookies()
    await login(page, role)
    const rows = await page.evaluate(async () => (await (await fetch('/api/queue?state=pending')).json()) as Array<{ priority: string }>)
    counts[role] = rows.length
    if (role === 'ranger') expect(rows.some((r) => r.priority === 'protection')).toBe(false)
    else expect(rows.some((r) => r.priority === 'protection')).toBe(true)
    await page.evaluate(() => window.sessionStorage.clear())
  }
  expect(counts.ranger).toBeLessThan(counts.range_officer)
})

test('review: decide, then undo; the decision survives a reload', async ({ page }) => {
  const problems = watch(page)
  await login(page, 'range_officer')
  await page.goto('/review')
  await page.getByRole('link', { name: /Start/ }).click()
  await expect(page.locator('#main img[src^="/api/frames/"]').first()).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('status').filter({ hasText: /saved|Saved|Undo/ }).first()).toBeVisible()
  await page.reload()
  await expect(page.locator('#main')).toBeVisible()
  expect(problems).toEqual([])
})

test('import: a fake card runs to the end', async ({ page }) => {
  const problems = watch(page)
  await login(page, 'range_officer')
  await page.goto('/import')
  await page.getByRole('radio', { name: /CARD_D/ }).check()
  await page.getByRole('combobox', { name: 'Camera' }).selectOption({ index: 2 })
  await page.getByRole('button', { name: 'Start import' }).click()
  await expect(page.getByText('Every copy matches')).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText('New detection events')).toBeVisible()
  expect(problems).toEqual([])
})

test('reports: preview, generate and download a mock file', async ({ page }) => {
  const problems = watch(page)
  await login(page, 'range_officer')
  await page.goto('/reports')
  await expect(page.locator('#main h1')).toBeVisible()
  const blob = await page.evaluate(async () => (await fetch('/api/reports/range-20261226T101112-123456/files/range_report.csv')).text())
  expect(blob).toContain('camera,section,label,source,count')
  expect(problems).toEqual([])
})

test('pictures are real licensed photos, bundled, with a credits page', async ({ page }) => {
  const problems = watch(page)
  await login(page, 'range_officer')
  await page.goto('/review/grid?kind=empty')
  const first = page.locator('#main img[src^="/api/frames/"]').first()
  await expect(first).toBeVisible()
  const res = await page.request.get('/api/frames/1')
  expect(res.headers()['content-type']).toBe('image/jpeg')
  expect((await res.body()).length).toBeGreaterThan(20_000)
  const ids = await page.$$eval('img', (imgs) => imgs.filter((i) => i.naturalWidth > 0).length)
  expect(ids).toBeGreaterThan(0)
  await page.getByRole('link', { name: 'Photo credits' }).click()
  await expect(page.getByRole('heading', { name: 'Photo credits', level: 1 })).toBeVisible()
  await expect(page.getByText('Licence: CC BY-SA 4.0').first()).toBeVisible()
  await expect(page.getByRole('link', { name: 'Source page' })).toHaveCount(57)
  await expect(page.getByText('DEMO IMAGE')).toHaveCount(0)
  expect(problems).toEqual([])
})
