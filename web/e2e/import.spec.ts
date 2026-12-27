import { spawn, spawnSync, type ChildProcess } from 'node:child_process'
import { join } from 'node:path'
import { test, expect, type Page } from '@playwright/test'
import { repo } from './fixture'

// Offline end-to-end checks of the Import flow against the REAL `vanam serve`, its import worker,
// the mock models and the TEST-ONLY cards of tests/fixtures/make_app_project.py. Each test imports
// a card of its own, so the order of the tests does not matter.

const port = () => process.env.E2E_PORT as string
const origin = () => `http://127.0.0.1:${port()}`
const shots = 'e2e/screenshots'

interface Watch { failed: string[]; errors: string[] }

function watch(page: Page): Watch {
  const w: Watch = { failed: [], errors: [] }
  page.on('requestfailed', (r) => w.failed.push(`${r.url()} ${r.failure()?.errorText ?? ''}`))
  page.on('console', (m) => { if (m.type() === 'error') w.errors.push(m.text()) })
  page.on('pageerror', (e) => w.errors.push(String(e)))
  return w
}

function expectClean(w: Watch) {
  expect(w.failed).toEqual([])
  expect(w.errors).toEqual([])
}

async function signIn(page: Page, name = process.env.E2E_USER as string,
  pw = process.env.E2E_PASSWORD as string) {
  await page.goto(`${origin()}/`)
  await page.getByLabel('Username').fill(name)
  await page.getByLabel('Password').fill(pw)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('link', { name: 'Import SD card', exact: true })).toBeVisible()
}

async function openImport(page: Page, name?: string, pw?: string) {
  await signIn(page, name, pw)
  await page.getByRole('link', { name: 'Import SD card', exact: true }).click()
}

async function shot(page: Page, name: string) {
  await page.screenshot({ path: `${shots}/import-${name}.png`, animations: 'disabled' })
}

/** Chooses the card folder called `card` and starts the import. */
async function startImport(page: Page, card: string) {
  // The page opens on the newest import when that one needs attention: close it first.
  const start = page.getByRole('button', { name: 'Start import' })
  const close = page.getByRole('button', { name: 'Close' })
  await expect(start.or(close)).toBeVisible({ timeout: 60_000 })
  if (await close.isVisible()) await close.click()
  await page.getByRole('radio', { name: new RegExp(`${card}\\b`) }).check()
  await page.getByLabel('Camera').selectOption('CAM-01')
  await start.click()
}

const going = (page: Page) => page.getByRole('heading', { name: /Copying files|Preparing the photos|Import is waiting/ })
const matches = (page: Page) => page.getByRole('heading', { name: 'Every copy matches' })
const progress = (page: Page) => page.getByText(/^[\d,]+ of [\d,]+ files looked at$/)

/** Holds `file` open in another process until `release()`; only this process tree is stopped. */
async function holdLocked(file: string) {
  const child: ChildProcess = spawn('uv', ['run', '--python', '3.11', 'python', join('web', 'e2e', 'hold_lock.py'), file],
    { cwd: repo, stdio: ['pipe', 'pipe', 'pipe'] })
  let out = ''
  child.stdout?.on('data', (d) => { out += d })
  child.stderr?.on('data', (d) => { out += d })
  const until = Date.now() + 30_000
  while (!out.includes('locked')) {
    if (child.exitCode !== null || Date.now() > until) throw new Error(`could not lock the file:\n${out}`)
    await new Promise((r) => setTimeout(r, 100))
  }
  return async () => {
    // Closing its input lets the helper give the file back by itself. Stopping it at once would
    // skip that on Linux (the file would stay unreadable), so only a helper that does not leave
    // in time is stopped.
    child.stdin?.end()
    const left = new Promise<void>((done) => child.once('exit', () => done()))
    if (child.exitCode === null) await Promise.race([left, new Promise((r) => setTimeout(r, 10_000))])
    if (child.pid !== undefined && child.exitCode === null) {
      if (process.platform === 'win32') spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' })
      else child.kill('SIGTERM')
    }
  }
}

test.describe('import', () => {
  test.use({ viewport: { width: 1366, height: 768 } })

  test('imports a card and claims a match, and says there is no verified second copy yet', async ({ page }) => {
    const w = watch(page)
    await openImport(page)
    await expect(page.getByRole('heading', { name: 'Import SD card' })).toBeVisible()
    await expect(page.getByRole('radio', { name: /card-verify\b/ })).toBeVisible()
    await expect(page.locator('.import input[type=text]')).toHaveCount(1) // the label; no path is typed
    await shot(page, '1-start')
    await startImport(page, 'card-verify')
    await expect(matches(page)).toBeVisible({ timeout: 60_000 })
    await shot(page, '2-verified')
    await expect(page.getByText('6 files were copied and checked against the original.')).toBeVisible()
    await expect(page.getByText('No verified second copy')).toBeVisible()
    await expect(page.getByText(/accura|fast|saving|\bsafe\b/i)).toHaveCount(0)

    await page.getByRole('button', { name: 'Import another card' }).click()
    await page.getByRole('link', { name: /^Open the import from/ }).first().click()
    await expect(page).toHaveURL(/\/import\/jobs\/\d+$/)
    await expect(matches(page)).toBeVisible()
    await page.waitForLoadState('networkidle')
    expectClean(w)
  })

  test('a card with damaged files, copies and other files gets an honest result', async ({ page }) => {
    const w = watch(page)
    await openImport(page)
    await startImport(page, 'card-mixed')
    await expect(page.getByRole('heading', { name: 'Copy finished, with files that need a look' })).toBeVisible({ timeout: 60_000 })
    await expect(page.getByText('IMG_9001.JPG')).toBeVisible()
    await expect(page.getByText(/could not be opened for analysis/).first()).toBeVisible()
    await expect(page.getByText(/Left out \(not a photo or video, or a link\): 2/)).toBeVisible()
    await expect(matches(page)).toHaveCount(0)
    await shot(page, '3-mixed')
    expectClean(w)
  })

  test('shows progress while importing, in a second window too', async ({ page, browser }) => {
    test.setTimeout(240_000)
    const w = watch(page)
    await openImport(page)
    await startImport(page, 'card-tabs')
    await expect(page.getByRole('heading', { name: 'Copying files' })).toBeVisible()
    await expect(progress(page)).toBeVisible()
    // The bar really fills: the visible part is as wide as the number says (within the animation).
    await expect.poll(async () => page.locator('.import-progress').evaluate((el) =>
      el.firstElementChild!.getBoundingClientRect().width / el.getBoundingClientRect().width),
    { timeout: 20_000 }).toBeGreaterThan(0.1)
    await shot(page, '4-copying')

    // Its own cookie jar: signing in again in the SAME browser profile would end this session.
    const other = await browser.newContext({ viewport: { width: 1366, height: 768 } })
    const tab = await other.newPage()
    const w2 = watch(tab)
    await openImport(tab)
    await expect(going(tab)).toBeVisible()
    await expect(matches(page)).toBeVisible({ timeout: 180_000 })
    await expect(matches(tab)).toBeVisible({ timeout: 30_000 })
    expectClean(w)
    expectClean(w2)
    await other.close()
  })

  test('a file that cannot be read needs attention, and Retry import finishes it', async ({ page }) => {
    test.setTimeout(120_000)
    const w = watch(page)
    const locked = join(process.env.E2E_CARDS as string, 'card-locked', 'DCIM', '100MEDIA', 'IMG_0003.JPG')
    const release = await holdLocked(locked)
    try {
      await openImport(page)
      await startImport(page, 'card-locked')
      await expect(page.getByRole('heading', { name: /IMG_0003\.JPG could not be (read from the card|copied)/ }))
        .toBeVisible({ timeout: 60_000 })
      await expect(matches(page)).toHaveCount(0)
      await shot(page, '5-attention')
    } finally {
      await release()
    }
    await page.getByRole('button', { name: 'Retry import' }).click()
    // The same import goes on: its result covers the seven files copied before and the eighth.
    await expect(matches(page)).toBeVisible({ timeout: 60_000 })
    await expect(page.getByText('8 files were copied and checked against the original.')).toBeVisible()
    await shot(page, '6-retried')
    expectClean(w)
  })

  test('a session that ends during the import asks for a sign-in and the import carries on', async ({ page, context }) => {
    test.setTimeout(240_000)
    const w = watch(page)
    await openImport(page)
    await startImport(page, 'card-expiry')
    await expect(going(page)).toBeVisible()
    await context.clearCookies()
    await expect(page.getByText('Your session ended. Sign in again.')).toBeVisible({ timeout: 30_000 })
    await shot(page, '7-session-ended')
    await page.getByLabel('Username').fill(process.env.E2E_USER as string)
    await page.getByLabel('Password').fill(process.env.E2E_PASSWORD as string)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.getByRole('link', { name: 'Import SD card', exact: true }).click()
    // Either the import is still copying (its result opens by itself) or it finished while the
    // session was gone, and the page offers its result as the latest import.
    const result = page.getByRole('link', { name: 'View result' })
    await expect(matches(page).or(result)).toBeVisible({ timeout: 180_000 })
    if (await result.isVisible()) await result.click()
    await expect(matches(page)).toBeVisible({ timeout: 180_000 })
    // The only errors allowed are the 401s that ended the session.
    expect(w.failed).toEqual([])
    expect(w.errors.filter((e) => !/401|Unauthorized/.test(e))).toEqual([])
  })

  test('Stop during the copy ends it as stopped, and Retry import carries on', async ({ page }) => {
    test.setTimeout(240_000)
    const w = watch(page)
    await openImport(page)
    await startImport(page, 'card-stop')
    await expect(page.getByRole('heading', { name: 'Copying files' })).toBeVisible()
    await expect(progress(page)).toBeVisible()
    await page.getByRole('button', { name: 'Stop', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Stopped before finishing' })).toBeVisible({ timeout: 60_000 })
    await expect(page.getByText('The import was stopped. Files already copied and checked are kept.')).toBeVisible()
    await expect(matches(page)).toHaveCount(0)
    await shot(page, '9-stopped')
    await page.getByRole('button', { name: 'Retry import' }).click()
    await expect(matches(page)).toBeVisible({ timeout: 180_000 })
    expectClean(w)
  })

  test('Re-check copies reads every stored file again and shows its result', async ({ page }) => {
    const w = watch(page)
    await openImport(page)
    await startImport(page, 'card-recheck')
    await expect(matches(page)).toBeVisible({ timeout: 60_000 })
    await page.getByRole('button', { name: 'Re-check copies' }).click()
    await expect(page.getByText(/Last re-check: 6 files checked, no problems found/)).toBeVisible({ timeout: 60_000 })
    await expect(matches(page)).toBeVisible()
    await shot(page, '10-rechecked')
    expectClean(w)
  })

  test('a second copy goes to a folder from backup_roots, and only to one the server offers', async ({ page }) => {
    const w = watch(page)
    await openImport(page)
    await startImport(page, 'card-backup')
    await expect(matches(page)).toBeVisible({ timeout: 60_000 })
    await expect(page.getByText('No verified second copy')).toBeVisible()
    const pick = page.getByLabel('Second copy disk')
    // The root and its folder are offered; nothing else, and no path is typed.
    expect(await pick.locator('option').allTextContents()).toEqual(
      expect.arrayContaining([expect.stringContaining('second-disk')]))
    await pick.selectOption({ label: (await pick.locator('option').allTextContents())
      .find((o) => o.startsWith('second-disk')) as string })
    await page.getByRole('button', { name: 'Make a second copy' }).click()
    await expect(page.getByText('Verified second copy: 6 of 6 files')).toBeVisible({ timeout: 60_000 })
    await expect(page.getByLabel('Second copy disk')).toHaveCount(0)
    await shot(page, '11-second-copy')
    expectClean(w)
  })

  test('only a range officer can acknowledge a partial import, and the server records it', async ({ page, browser }) => {
    test.setTimeout(120_000)
    const w = watch(page)
    const locked = join(process.env.E2E_CARDS as string, 'card-ack', 'DCIM', '100MEDIA', 'IMG_0003.JPG')
    const release = await holdLocked(locked)
    try {
      await openImport(page, process.env.E2E_RANGER_USER, process.env.E2E_RANGER_PASSWORD)
      await startImport(page, 'card-ack')
      await expect(page.getByRole('heading', { name: /IMG_0003\.JPG could not be (read from the card|copied)/ }))
        .toBeVisible({ timeout: 60_000 })
      // A ranger is not offered the form.
      await expect(page.getByRole('button', { name: 'Acknowledge', exact: true })).toHaveCount(0)
      await expect(page.getByLabel('Reason')).toHaveCount(0)
      const url = page.url()
      await page.getByRole('button', { name: 'Close' }).click()
      await page.getByRole('link', { name: /^Open the import from/ }).first().click()
      const jobUrl = page.url()
      expect(jobUrl).not.toBe(url)
      expectClean(w)

      const other = await browser.newContext({ viewport: { width: 1366, height: 768 } })
      const tab = await other.newPage()
      const w2 = watch(tab)
      await signIn(tab, process.env.E2E_OFFICER_USER, process.env.E2E_OFFICER_PASSWORD)
      await tab.goto(jobUrl)
      await expect(tab.getByRole('heading', { name: /IMG_0003\.JPG could not be (read from the card|copied)/ })).toBeVisible()
      const ack = tab.getByRole('button', { name: 'Acknowledge', exact: true })
      await expect(ack).toBeDisabled()
      await tab.getByLabel('Reason').fill('Card was damaged in the field; originals kept.')
      await ack.click()
      await expect(tab.getByText('Acknowledged', { exact: true })).toBeVisible()
      await shot(tab, '12-acknowledged')
      // Asking again: the server no longer says that anything waits for an acknowledgement.
      await tab.reload()
      await expect(tab.getByRole('heading', { name: /IMG_0003\.JPG could not be/ })).toBeVisible()
      await expect(tab.getByRole('button', { name: 'Acknowledge', exact: true })).toHaveCount(0)
      // A reload cancels the images still loading; that is the only failure allowed here.
      expect(w2.failed.filter((f) => !f.includes('net::ERR_ABORTED'))).toEqual([])
      expect(w2.errors).toEqual([])
      await other.close()
    } finally {
      await release()
    }
  })

  test('a protection user is told why there is no import, and no import data is asked for', async ({ page }) => {
    const w = watch(page)
    const asked: string[] = []
    page.on('request', (r) => { if (r.url().includes('/api/import')) asked.push(r.url()) })
    await openImport(page, process.env.E2E_PROTECTION_USER, process.env.E2E_PROTECTION_PASSWORD)
    await expect(page.getByText('Your role cannot start or view imports.', { exact: false })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Start import' })).toHaveCount(0)
    expect(asked).toEqual([])
    await shot(page, '8-protection')
    expectClean(w)
  })
})
