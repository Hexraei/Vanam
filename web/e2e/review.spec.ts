import { expect, test, type Page } from '@playwright/test'
import type { EventDetail } from '../src/api/types'
import { decide, detail, fillLogin, openReview, origin, queue, watchErrors } from './review-server'

// One server with shared state: these run in order and choose their events through the API.
test.describe.configure({ mode: 'serial' })

const heading = (page: Page) => page.getByRole('heading', { name: 'Ranger decision' })
const idOf = (page: Page) => Number(new URL(page.url()).pathname.split('/').pop())
const leaves = (page: Page, id: number) => expect(page).not.toHaveURL(new RegExp(`/review/${id}$`))
const openEvent = async (page: Page, id: number) => {
  await page.goto(`${origin()}/review/${id}`)
  await expect(heading(page)).toBeVisible()
}

// First, while the restricted event is still undecided.
test('a ranger sees neutral tiles instead of unchecked photos, and never a restricted event', async ({ page, browser }) => {
  const other = await browser.newContext()
  const protector = await other.newPage()
  await openReview(protector, 'protection_')
  const all = [...await queue(protector.request), ...await queue(protector.request, 'skipped')]
  await openReview(page, 'ranger_')
  const mine = [...await queue(page.request), ...await queue(page.request, 'skipped')].map((r) => r.event_id)
  const hidden = all.filter((r) => !mine.includes(r.event_id))
  expect(hidden.length).toBeGreaterThan(0)
  for (const r of hidden) {
    expect((await page.request.get(`${origin()}/api/events/${r.event_id}`)).status()).toBe(404)
  }
  await page.goto(`${origin()}/review/${hidden[0].event_id}`)
  await expect(page.getByRole('alert')).toHaveText('That detection event was not found.')
  await openEvent(page, mine[0])
  await expect(page.locator('.photo-viewer--missing')).toContainText('No photo to show')
  await expect(page.getByRole('alert').filter({ hasText: /\S/ })).toHaveCount(0)
  await other.close()
})

test('five events by keyboard only, then the last one is undone', async ({ page }) => {
  const errors = watchErrors(page)
  await openReview(page, 'officer_')
  await page.getByRole('link', { name: 'Start review' }).focus()
  await page.keyboard.press('Enter')
  const ids: number[] = []
  for (let i = 0; i < 5; i++) {
    await expect(heading(page)).toBeVisible()
    if (i > 0) await leaves(page, ids[i - 1])
    const id = idOf(page)
    ids.push(id)
    if (await page.getByRole('checkbox').count() > 0) {
      await page.keyboard.press('1')
      await page.keyboard.press('a')
    } else await page.keyboard.press('e')
    await leaves(page, id)
  }
  await expect(page.locator('.review-toast')).toContainText('Undo')
  await page.keyboard.press('u')
  await expect(page).toHaveURL(new RegExp(`/review/${ids[4]}$`))
  for (const id of ids.slice(0, 4)) expect((await detail(page.request, id)).standing).not.toBeNull()
  const undone = await detail(page.request, ids[4])
  expect(undone.standing).toBeNull()
  expect(undone.review_state).toBe('pending')
  expect(errors).toEqual([])
})

test('photos with boxes, browsing, zoom and the shortcuts dialog', async ({ page }) => {
  await openReview(page, 'officer_')
  let target: number | undefined
  let two: number | undefined
  for (const r of await queue(page.request)) {
    const d = await detail(page.request, r.event_id)
    if (d.frames[0]?.boxes.length) target ??= d.id
    if (d.frames.length > 1) two ??= d.id
  }
  expect(target).toBeDefined()
  await openEvent(page, target!)
  const img = page.locator('.photo-viewer__img')
  await expect.poll(() => img.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0)
  const box = page.locator('.photo-box').first()
  await expect(box).toBeVisible()
  await box.focus()
  await page.keyboard.press('Enter')
  await expect(box).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('b')
  await expect(page.locator('.photo-box')).toHaveCount(0)
  const before = (await img.boundingBox())!.width
  await page.keyboard.press('z')
  await expect.poll(async () => (await img.boundingBox())!.width).toBeGreaterThan(before * 2)
  await page.keyboard.press('Shift+?')
  await expect(page.getByRole('dialog', { name: 'Keyboard shortcuts' })).toBeVisible()
  await page.keyboard.press('s') // page shortcuts rest while a dialog is open
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  expect((await detail(page.request, target!)).standing).toBeNull()
  if (two !== undefined) {
    await openEvent(page, two)
    await page.keyboard.press('ArrowRight')
    await expect(page.locator('.photo-strip__item').nth(1)).toHaveAttribute('aria-current', 'true')
  }
})

test('"not this", then "Can\'t tell" saves a rejection', async ({ page }) => {
  await openReview(page, 'officer_')
  const target = (await queue(page.request)).find((r) => r.top !== null)!
  await openEvent(page, target.event_id)
  await page.keyboard.press('r')
  await expect(page.getByRole('combobox', { name: 'Species name' })).toBeFocused()
  await page.getByRole('button', { name: "Can't tell" }).click()
  await leaves(page, target.event_id)
  expect((await detail(page.request, target.event_id)).standing?.action).toBe('reject')
  await page.keyboard.press('u') // the tests below need an event with a suggestion
  await expect(page).toHaveURL(new RegExp(`/review/${target.event_id}$`))
  await expect(page.getByRole('checkbox').first()).toBeEnabled()
  expect((await detail(page.request, target.event_id)).standing).toBeNull()
})

test('a note is kept with the decision, shown as standing and in the history, and the event moves to Decided', async ({ page }) => {
  await openReview(page, 'officer_')
  const target = (await queue(page.request)).find((r) => r.top !== null)!
  await openEvent(page, target.event_id)
  const before = ((await (await page.request.get(`${origin()}/api/events/${target.event_id}/history`)).json()) as { items: unknown[] }).items.length
  await page.getByRole('textbox', { name: 'Note (optional)' }).fill('  two calves by the water  ')
  await page.getByRole('button', { name: /Nothing there/ }).click()
  await leaves(page, target.event_id)
  expect((await detail(page.request, target.event_id)).standing).toMatchObject({ action: 'mark_empty', note: 'two calves by the water' })
  await openEvent(page, target.event_id)
  await expect(page.locator('.standing')).toContainText('Note: two calves by the water')
  const history = page.getByRole('region', { name: 'History of this detection event' })
  await expect(history.getByRole('listitem')).toHaveCount(before + 1)
  await expect(history).toContainText('Note: two calves by the water')
  // The counts and the Decided list come from the server.
  const counts = await (await page.request.get(`${origin()}/api/queue/counts`)).json() as { decided: number }
  expect(counts.decided).toBeGreaterThan(0)
  await page.goto(`${origin()}/review?state=decided`)
  await expect(page.getByRole('tab', { name: `Decided ${counts.decided}` })).toHaveAttribute('aria-selected', 'true')
  await expect(page.locator(`a.visit[href="/review/${target.event_id}"]`)).toBeVisible()
  await openEvent(page, target.event_id)
  await page.locator('.standing').getByRole('button', { name: 'Undo' }).click()
  await expect(page.locator('.standing')).toHaveCount(0)
  await expect(history.getByRole('listitem')).toHaveCount(before + 2)
  await expect(history).toContainText('Took back decision')
  expect((await detail(page.request, target.event_id)).standing).toBeNull()
})

test('a "can\'t tell" answer is listed under Needs a label', async ({ page }) => {
  await openReview(page, 'officer_')
  const target = (await queue(page.request)).find((r) => r.top !== null)!
  await openEvent(page, target.event_id)
  await page.keyboard.press('r')
  await page.getByRole('button', { name: "Can't tell" }).click()
  await leaves(page, target.event_id)
  await page.goto(`${origin()}/review?state=needs_label`)
  await expect(page.locator(`a.visit[href="/review/${target.event_id}"]`)).toBeVisible()
  await expect(page.getByRole('tab', { name: /^Needs a label [1-9]/ })).toHaveAttribute('aria-selected', 'true')
  await openEvent(page, target.event_id)
  await page.locator('.standing').getByRole('button', { name: 'Undo' }).click()
  await expect(page.locator('.standing')).toHaveCount(0)
})

test('the new fields appear only where the server sends them', async ({ page }) => {
  await openReview(page, 'officer_')
  const rows = await queue(page.request)
  expect(rows[0].photo_count).toBeGreaterThan(0)
  await expect(page.getByText(/^\d+ photos?$/).first()).toBeVisible()
  const target = rows.find((r) => r.top !== null)!
  const d = await detail(page.request, target.event_id)
  await openEvent(page, target.event_id)
  if (d.visit_number != null) await expect(page.getByText(`Visit ${d.visit_number} of ${d.visit_total}`)).toBeVisible()
  const model = d.suggestions[0]?.model
  if (model?.is_mock) await expect(page.getByText(/\(mock model\)|^Mock model$/).first()).toBeVisible()
  await expect(page.getByText('All frames agree')).toHaveCount(d.frames_agree === true ? 1 : 0)
  const counts = await (await page.request.get(`${origin()}/api/queue/counts`)).json() as { restricted_waiting: number | null }
  await page.goto(`${origin()}/review`)
  await expect(page.getByRole('tab', { name: /^To review \d+/ })).toBeVisible()
  await expect(page.getByText(/^Waiting for a role that may open restricted photos/)).toHaveCount(counts.restricted_waiting === null ? 0 : 1)
})

test('a ranger who cannot open every photo is told so and is offered no decision', async ({ page }) => {
  await openReview(page, 'ranger_')
  const mine = (await queue(page.request))[0].event_id
  expect((await detail(page.request, mine)).can_decide).toBe(false)
  await openEvent(page, mine)
  await expect(page.getByText(/You cannot judge this detection event/)).toBeVisible()
  for (const name of [/Accept/, /Nothing there/, /Set aside/, /Choose species|Change species/]) {
    await expect(page.getByRole('button', { name })).toHaveCount(0)
  }
  await expect(page.getByRole('textbox', { name: 'Note (optional)' })).toHaveCount(0)
  await page.keyboard.press('e')
  await expect(page).toHaveURL(new RegExp(`/review/${mine}$`))
  await expect(page.getByRole('alert').filter({ hasText: /\S/ })).toHaveCount(0)
  const counts = await (await page.request.get(`${origin()}/api/queue/counts`)).json() as { restricted_waiting: number | null }
  expect(counts.restricted_waiting).toBeNull()
  await page.goto(`${origin()}/review`)
  await expect(page.getByRole('tab', { name: /^To review/ })).toBeVisible()
  await expect(page.getByText(/restricted photos/)).toHaveCount(0)
})

test('screenshots (visual pass)', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1088 })
  await openReview(page, 'officer_')
  const id = (await queue(page.request)).find((r) => r.top !== null)!.event_id
  const shot = async (name: string) => {
    await page.waitForLoadState('networkidle')
    await page.screenshot({ path: `e2e/screenshots/${name}.png`, animations: 'disabled' })
  }
  await shot('review-queue')
  await openEvent(page, id)
  await shot('review-event')
  await page.keyboard.press('c')
  await page.getByRole('combobox').fill('sam')
  await expect(page.getByRole('option').first()).toBeVisible()
  await shot('review-picker')
  await page.keyboard.press('Escape')
  await page.keyboard.press('Shift+?')
  await expect(page.getByRole('dialog')).toBeVisible()
  await shot('review-shortcuts')
  // The generated card has no event with several photos, so other events' photos are lent to this one.
  const others = (await queue(page.request)).flatMap((r) => r.event_id === id ? [] : r.thumb_frame_id ?? []).slice(0, 2)
  await page.route(`**/api/events/${id}?*`, async (route) => {
    const e = await (await route.fetch()).json() as EventDetail
    e.frames.push(...others.map((f) => ({ id: f, t_offset_s: null, boxes: [] })))
    await route.fulfill({ json: e })
  })
  await openEvent(page, id)
  await page.keyboard.press('ArrowRight')
  await expect(page.locator('.photo-strip__item').nth(1)).toHaveAttribute('aria-current', 'true')
  await shot('review-photos')
  await page.goto(`${origin()}/review/grid?kind=empty`)
  await expect(page.locator('.tile').first()).toBeVisible()
  await shot('review-grid')
})

test('another species is chosen from the list and saved, then shown as standing', async ({ page }) => {
  await openReview(page, 'officer_')
  const target = (await queue(page.request))[0]
  await openEvent(page, target.event_id)
  await page.keyboard.press('c')
  await page.getByRole('combobox', { name: 'Species name' }).fill('sambar')
  await expect(page.getByRole('option').first()).toContainText(/sambar/i)
  await page.keyboard.press('Enter')
  await expect(page.locator('.added__name')).toHaveText(/sambar/i)
  await page.keyboard.press('a')
  await leaves(page, target.event_id)
  await openEvent(page, target.event_id)
  await expect(page.locator('.standing')).toContainText(/Accepted|Correction recorded/)
  await page.locator('.standing').getByRole('button', { name: 'Undo' }).click()
  await expect(page.locator('.standing')).toHaveCount(0)
  expect((await detail(page.request, target.event_id)).standing).toBeNull()
})

test('an expired session returns to the same event and saves nothing on the way', async ({ page, context }) => {
  await openReview(page, 'protection_')
  const target = (await queue(page.request)).find((r) => r.top !== null)!
  await openEvent(page, target.event_id)
  await context.clearCookies()
  await page.keyboard.press('1')
  await page.keyboard.press('a')
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible()
  await fillLogin(page, 'protection_')
  await expect(page).toHaveURL(new RegExp(`/review/${target.event_id}$`))
  await expect(heading(page)).toBeVisible()
  expect((await detail(page.request, target.event_id)).standing).toBeNull()
  await expect(page.getByRole('checkbox').first()).not.toBeChecked()
  await page.keyboard.press('1')
  await page.keyboard.press('a')
  await leaves(page, target.event_id)
  expect((await detail(page.request, target.event_id)).standing?.action).toBe('accept')
})

test('no horizontal scroll, unnamed control or missing text at 1366 and 800 pixels', async ({ page }) => {
  await openReview(page, 'officer_')
  const id = (await queue(page.request))[0].event_id
  for (const width of [1366, 800]) {
    await page.setViewportSize({ width, height: 768 })
    for (const path of ['/review', `/review/${id}`, '/review/grid?kind=empty']) {
      await page.goto(`${origin()}${path}`)
      await expect(page.locator('.review-title')).toBeVisible()
      await page.waitForLoadState('networkidle')
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${path} at ${width}`).toBe(true)
      for (const b of await page.locator('main').getByRole('button').all()) await expect(b).toHaveAccessibleName(/\S/)
    }
  }
})

test('the last event leads back to an empty queue, where Undo still works', async ({ page }) => {
  await openReview(page, 'officer_')
  const rows = await queue(page.request)
  for (const r of rows.slice(1)) await decide(page, r.event_id, { kind: 'skip' })
  const last = rows[0].event_id
  await openEvent(page, last)
  await page.keyboard.press('s')
  await expect(page).toHaveURL(/\/review$/)
  await expect(page.getByText('Nothing is waiting for review.')).toBeVisible()
  await page.keyboard.press('u')
  await expect(page).toHaveURL(new RegExp(`/review/${last}$`))
  await expect(heading(page)).toBeVisible()
  expect((await detail(page.request, last)).review_state).toBe('pending')
})
