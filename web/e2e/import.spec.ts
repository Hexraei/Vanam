import { spawn, spawnSync, type ChildProcess } from 'node:child_process'
import { join } from 'node:path'
import { test, expect, type Page } from '@playwright/test'
import { repo } from './fixture'

// Offline end-to-end checks of the Import flow against the REAL `vanam serve` and the TEST-ONLY
// cards that tests/fixtures/make_app_project.py generates inside the project's `import_roots`.
// No mocks. Each test imports a card of its own, so the order of the tests does not matter.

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
async function startImport(page: Page, card: string, backup = false) {
  await page.getByRole('radio', { name: new RegExp(`${card}\\b`) }).check()
  if (backup) await page.getByLabel('Second copy disk (optional)').selectOption({ index: 1 })
  await page.getByRole('button', { name: 'Start import' }).click()
}

const progress = (page: Page) => page.getByText(/^[\d,]+ of [\d,]+ files?$/)

/** Holds `file` open in another process until `release()`; only this process tree is stopped. */
async function holdLocked(file: string) {
  const child: ChildProcess = spawn('uv', ['run', 'python', join('web', 'e2e', 'hold_lock.py'), file],
    { cwd: repo, stdio: ['pipe', 'pipe', 'pipe'] })
  let out = ''
  child.stdout?.on('data', (d) => { out += d })
  child.stderr?.on('data', (d) => { out += d })
  const until = Date.now() + 30_000
  while (!out.includes('locked')) {
    if (child.exitCode !== null || Date.now() > until) throw new Error(`could not lock the file:\n${out}`)
    await new Promise((r) => setTimeout(r, 100))
  }
  return () => {
    child.stdin?.end()
    if (child.pid !== undefined && child.exitCode === null) {
      if (process.platform === 'win32') spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' })
      else child.kill('SIGTERM')
    }
  }
}

test.describe('import', () => {
  test.use({ viewport: { width: 1366, height: 768 } })

  test('lists the cards, copies one, checks it and never claims a second copy it does not have', async ({ page }) => {
    const w = watch(page)
    await openImport(page)
    await expect(page.getByRole('heading', { name: 'Import SD card' })).toBeVisible()
    await expect(page.getByRole('radio', { name: /card-verify\b/ })).toBeVisible()
    await shot(page, '1-start')
    await startImport(page, 'card-verify')
    // The copy of a small card can finish before the first poll: the progress line is shown
    // either while running or, afterwards, as the count on the result.
    await expect(page.getByRole('heading', { name: /Copying files|Every copy matches|Copy finished/ })).toBeVisible()
    const done = page.getByRole('heading', { name: /Every copy matches|Copy finished, with files/ })
    await expect(done).toBeVisible({ timeout: 60_000 })
    await shot(page, '2-verified')
    await expect(done).toHaveText('Every copy matches')
    await expect(page.getByText('No verified second copy')).toBeVisible()
    await expect(page.getByText(/files? (was |were )?copied and checked( against the original|, [\d,]+ already in the project)/)).toBeVisible()
    await expect(page.getByText(/accura|fast|saving/i)).toHaveCount(0)

    await page.getByRole('button', { name: 'Re-check copies' }).click()
    await expect(page.getByText(/Last re-check: [\d,]+ files? checked, no problems found/)).toBeVisible({ timeout: 60_000 })
    await shot(page, '3-rechecked')
    await page.waitForLoadState('networkidle')
    expectClean(w)
  })

  test('a chosen second copy is verified and counted', async ({ page }) => {
    const w = watch(page)
    await openImport(page)
    await startImport(page, 'card-small', true)
    await expect(page.getByRole('heading', { name: 'Every copy matches' })).toBeVisible({ timeout: 60_000 })
    await expect(page.getByText(/Verified second copy: [\d,]+ of [\d,]+ files/)).toBeVisible()
    await expect(page.getByText('No verified second copy')).toHaveCount(0)
    await shot(page, '4-second-copy')
    expectClean(w)
  })

  test('shows "N of M files" and progress while copying, then the verified screen', async ({ page, browser }) => {
    test.setTimeout(120_000)
    const w = watch(page)
    await openImport(page)
    await startImport(page, 'card-tabs')
    await expect(page.getByRole('heading', { name: 'Copying files' })).toBeVisible()
    await expect(progress(page)).toBeVisible()
    await expect(page.getByRole('progressbar', { name: 'Copy progress' })).toBeVisible()
    await shot(page, '5-copying')

    // A second window (its own cookie jar: signing in again in the SAME browser profile would
    // replace this tab's session cookie) sees the same running import.
    const other = await browser.newContext({ viewport: { width: 1366, height: 768 } })
    const tab = await other.newPage()
    const w2 = watch(tab)
    await openImport(tab)
    const running = tab.getByRole('heading', { name: 'Copying files' })
    const finished = tab.getByRole('heading', { name: /Every copy matches|Copy finished, with files/ })
    await expect(running.or(finished)).toBeVisible()
    if (await running.isVisible()) {
      await expect(progress(tab)).toBeVisible()
      await shot(tab, '6-second-tab')
    }
    await expect(page.getByRole('heading', { name: 'Every copy matches' })).toBeVisible({ timeout: 90_000 })
    await expect(finished).toBeVisible({ timeout: 90_000 })
    expectClean(w)
    expectClean(w2)
    await other.close()
  })

  test('a file that cannot be read shows the attention screen, and Retry copy resumes', async ({ page }) => {
    const w = watch(page)
    const locked = join(process.env.E2E_CARDS as string, 'card-locked', 'DCIM', '100MEDIA', 'IMG_0003.JPG')
    const release = await holdLocked(locked)
    try {
      await openImport(page)
      await startImport(page, 'card-locked')
      await expect(page.getByRole('heading', { name: /IMG_0003\.JPG/ })).toBeVisible({ timeout: 60_000 })
      await expect(page.getByRole('heading', { name: /could not be (read from the card|copied)/ })).toBeVisible()
      await expect(page.getByText('IMG_0003.JPG').first()).toBeVisible()
      await expect(page.getByRole('heading', { name: 'Every copy matches' })).toHaveCount(0)
      await shot(page, '7-attention')
    } finally {
      release()
    }
    await page.getByRole('button', { name: 'Retry copy' }).click()
    await expect(page.getByRole('heading', { name: 'Every copy matches' })).toBeVisible({ timeout: 60_000 })
    await shot(page, '8-retried')
    expectClean(w)
  })

  test('Stop leaves the import resumable and Retry copy finishes it', async ({ page }) => {
    test.setTimeout(120_000)
    const w = watch(page)
    await openImport(page)
    await startImport(page, 'card-stop')
    await expect(page.getByRole('heading', { name: 'Copying files' })).toBeVisible()
    await page.getByRole('button', { name: 'Stop' }).click()
    const stopped = page.getByRole('heading', { name: 'Stopped before finishing' })
    const finished = page.getByRole('heading', { name: 'Every copy matches' })
    await expect(stopped.or(finished)).toBeVisible({ timeout: 60_000 })
    // The card is small enough that Stop can arrive after the last file; both ends are honest.
    if (await stopped.isVisible()) {
      await shot(page, '9-stopped')
      await page.getByRole('button', { name: 'Retry copy' }).click()
      await expect(finished).toBeVisible({ timeout: 90_000 })
    }
    await shot(page, '10-resumed')
    expectClean(w)
  })

  test('a session that ends during the copy asks for a sign-in and the import carries on', async ({ page, context }) => {
    test.setTimeout(120_000)
    const w = watch(page)
    await openImport(page)
    await startImport(page, 'card-expiry')
    await expect(page.getByRole('heading', { name: 'Copying files' })).toBeVisible()
    await context.clearCookies()
    await expect(page.getByText('Your session ended. Sign in again.')).toBeVisible({ timeout: 30_000 })
    await shot(page, '11-session-ended')
    await page.getByLabel('Username').fill(process.env.E2E_USER as string)
    await page.getByLabel('Password').fill(process.env.E2E_PASSWORD as string)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.getByRole('link', { name: 'Import SD card', exact: true }).click()
    await expect(page.getByRole('heading', { name: /Copying files|Every copy matches/ })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Every copy matches' })).toBeVisible({ timeout: 90_000 })
    // The only failed requests allowed are the 401s that ended the session.
    expect(w.failed).toEqual([])
    expect(w.errors.filter((e) => !/401|Unauthorized/.test(e))).toEqual([])
  })

  test('a protection user can look but has no Start button', async ({ page }) => {
    const w = watch(page)
    await openImport(page, process.env.E2E_PROTECTION_USER, process.env.E2E_PROTECTION_PASSWORD)
    await expect(page.getByText(/Your role can view imports but not start them/)).toBeVisible()
    await expect(page.getByRole('button', { name: 'Start import' })).toHaveCount(0)
    await expect(page.getByRole('radio')).toHaveCount(0)
    await shot(page, '12-protection')
    expectClean(w)
  })
})
