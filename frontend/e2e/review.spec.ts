import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import type { APIRequestContext, Page } from '@playwright/test'

// One demo server, shared state: these run in order and pick their events via the API.
test.describe.configure({ mode: 'serial' })

interface Row { event_id: number, priority: string, top: unknown, thumb_frame_id: number | null }
interface Detail { id: number, review_state: string, standing: { action: string } | null }

async function login(page: Page, name: string) {
  await page.goto('/review')
  await page.getByLabel(/name/i).fill(name)
  await page.getByLabel(/password/i).fill(`${name}-password-1`)
  await page.getByRole('button', { name: /log in/i }).click()
  await expect(page).toHaveURL(/\/review$/)
}

const pending = async (req: APIRequestContext) =>
  (await (await req.get('/api/queue')).json()) as Row[]
const detail = async (req: APIRequestContext, id: number) =>
  (await (await req.get(`/api/events/${id}`)).json()) as Detail
const eventIdOf = (page: Page) => Number(new URL(page.url()).pathname.split('/').pop())

async function decideByKeyboard(page: Page) {
  await expect(page.getByRole('button', { name: /confirm/i })).toBeVisible()
  if (await page.getByRole('checkbox').count() > 0) await page.keyboard.press('1')
  else await page.keyboard.press('e')
  if (await page.getByRole('checkbox').count() > 0) await page.keyboard.press('Enter')
}

test('ranger reviews five events by keyboard only, then undoes the last', async ({ page }) => {
  await login(page, 'rani')
  await page.getByRole('link', { name: /start/i }).focus()
  await page.keyboard.press('Enter')
  const ids: number[] = []
  for (let i = 0; i < 5; i++) {
    await expect(page).toHaveURL(/\/review\/\d+$/)
    const id = eventIdOf(page)
    ids.push(id)
    await decideByKeyboard(page)
    await expect(page).not.toHaveURL(new RegExp(`/review/${id}$`))
  }
  await expect(page.getByRole('status')).toContainText('Saved')
  await page.keyboard.press('u')
  await expect(page).toHaveURL(new RegExp(`/review/${ids[4]}$`))
  for (const id of ids.slice(0, 4)) expect((await detail(page.request, id)).standing).not.toBeNull()
  const undone = await detail(page.request, ids[4])
  expect(undone.standing).toBeNull()
  expect(undone.review_state).toBe('pending')
})

test("Wrong -> Can't tell saves reject", async ({ page }) => {
  await login(page, 'rani')
  const target = (await pending(page.request)).find((r) => r.top !== null)
  expect(target).toBeDefined()
  await page.goto(`/review/${target!.event_id}`)
  await expect(page.getByRole('checkbox').first()).toBeVisible()
  await page.keyboard.press('r')
  await expect(page.getByRole('combobox', { name: 'What is it?' })).toBeFocused()
  await page.getByRole('button', { name: "Can't tell" }).click()
  await expect(page).not.toHaveURL(new RegExp(`/review/${target!.event_id}$`))
  expect((await detail(page.request, target!.event_id)).standing?.action).toBe('reject')
})

test('last pending event leads to All done and Undo still works', async ({ page }) => {
  await login(page, 'rani')
  const rows = await pending(page.request)
  const csrf = ((await (await page.request.get('/api/session')).json()) as { csrf: string }).csrf
  for (const r of rows.slice(1)) {
    const resp = await page.request.post(`/api/events/${r.event_id}/decision`,
      { data: { kind: 'skip' }, headers: { 'X-CSRF-Token': csrf } })
    expect(resp.ok()).toBe(true)
  }
  const last = rows[0].event_id
  await page.goto(`/review/${last}`)
  await expect(page.getByRole('button', { name: /skip/i })).toBeEnabled()
  await page.keyboard.press('s')
  await expect(page).toHaveURL(/\/review$/)
  await expect(page.getByText('All done')).toBeVisible()
  await page.keyboard.press('u')
  await expect(page).toHaveURL(new RegExp(`/review/${last}$`))
  expect((await detail(page.request, last)).review_state).toBe('pending')
})

test('expired session mid-review returns to the same event after login', async ({ page, context }) => {
  // perumal's queue is untouched by the ranger tests above.
  await login(page, 'perumal')
  const target = (await pending(page.request)).find((r) => r.top !== null)!
  const before = (await detail(page.request, target.event_id)).standing?.action ?? null
  await page.goto(`/review/${target.event_id}`)
  await expect(page.getByRole('checkbox').first()).toBeVisible()
  await context.clearCookies()
  await page.keyboard.press('1')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: /log in/i })).toBeVisible()
  await page.getByLabel(/name/i).fill('perumal')
  await page.getByLabel(/password/i).fill('perumal-password-1')
  await page.getByRole('button', { name: /log in/i }).click()
  await expect(page).toHaveURL(new RegExp(`/review/${target.event_id}$`))
  // The confirm sent while logged out saved nothing.
  expect((await detail(page.request, target.event_id)).standing?.action ?? null).toBe(before)
  await expect(page.getByRole('checkbox').first()).not.toBeChecked()
  await page.keyboard.press('1')
  await page.keyboard.press('Enter')
  await expect(page).not.toHaveURL(new RegExp(`/review/${target.event_id}$`))
  expect((await detail(page.request, target.event_id)).standing?.action).toBe('accept')
})

test('ranger never receives restricted thumbnails', async ({ page, browser }) => {
  const officer = await browser.newContext({ baseURL: 'http://127.0.0.1:8091' })
  await officer.request.post('/api/login', { data: { name: 'perumal', password: 'perumal-password-1' } })
  const restricted = (await pending(officer.request))
    .filter((r) => r.priority === 'protection').map((r) => r.event_id)
  expect(restricted.length).toBeGreaterThan(0)
  await officer.close()

  const statuses: number[] = []
  page.on('response', (r) => { if (r.url().includes('/thumb')) statuses.push(r.status()) })
  await login(page, 'rani')
  await page.getByRole('tab', { name: 'Skipped' }).click()
  await page.waitForLoadState('networkidle')
  expect(statuses).not.toContain(403)
  for (const state of ['pending', 'skipped']) {
    const ids = ((await (await page.request.get(`/api/queue?state=${state}`)).json()) as Row[])
      .map((r) => r.event_id)
    for (const id of restricted) expect(ids).not.toContain(id)
  }
  for (const id of restricted) {
    expect((await page.request.get(`/api/events/${id}`)).status()).toBe(404)
  }
})

test('review screen has no axe violations and no horizontal scroll at 1366x768', async ({ page }) => {
  await login(page, 'rani')
  const rows = (await (await page.request.get('/api/queue?state=skipped')).json()) as Row[]
  await page.goto(`/review/${rows[0].event_id}`)
  await expect(page.getByRole('button', { name: /confirm/i })).toBeVisible()
  const results = await new AxeBuilder({ page }).analyze()
  expect(results.violations).toEqual([])
  const overflow = await page.evaluate(() =>
    document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(0)
})
