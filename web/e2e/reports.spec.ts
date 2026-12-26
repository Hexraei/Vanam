import { spawn, spawnSync, type ChildProcess } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, expect, type Page } from '@playwright/test'
import { buildFixture, repo } from './fixture'
import { freePort, killTree, ready } from './global-setup'
import { mockPending } from './pending'

// Reports against the REAL `vanam serve`. The shared TEST-ONLY project has mock results, which main
// refuses to report; real_results.py makes a second project that can be reported on.

const shots = 'e2e/screenshots'

function watch(page: Page) {
  const bad: string[] = []
  page.on('requestfailed', (r) => { if (!r.url().startsWith('blob:')) bad.push(`${r.url()} ${r.failure()?.errorText ?? ''}`) })
  page.on('console', (m) => { if (m.type() === 'error') bad.push(m.text()) })
  page.on('pageerror', (e) => bad.push(String(e)))
  page.on('request', (r) => { if (!/^(http:\/\/127\.0\.0\.1:|blob:)/.test(r.url())) bad.push(`left this computer: ${r.url()}`) })
  return bad
}

async function open(page: Page, port: string, name: string, pw: string) {
  await mockPending(page)
  await page.goto(`http://127.0.0.1:${port}/`)
  await page.getByLabel('Username').fill(name)
  await page.getByLabel('Password').fill(pw)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('link', { name: 'Reports', exact: true }).click()
  await expect(page).toHaveURL(/\/reports$/)
}
const shot = (page: Page, name: string) =>
  page.screenshot({ path: `${shots}/reports-${name}.png`, animations: 'disabled', fullPage: true })

test.describe('reports on mock results', () => {
  test('refuses, says why, and offers no way to save', async ({ page }) => {
    await open(page, process.env.E2E_PORT as string, process.env.E2E_USER as string, process.env.E2E_PASSWORD as string)
    // The fixture is analysed but not grouped unless another test imported a card before this one.
    await expect(page.getByText(/Mock models only: no report|There is nothing to report yet/)).toBeVisible()
    await expect(page.getByText('MOCK MODEL: outputs are fake')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Save range report' })).toHaveCount(0)
    await shot(page, '0-mock')
  })
})

test.describe('reports on results that can be reported', () => {
  test.use({ viewport: { width: 1440, height: 1088 } })
  let base = ''
  let project = ''
  let port = ''
  let child: ChildProcess

  test.beforeAll(async () => {
    test.setTimeout(180_000)
    base = mkdtempSync(join(tmpdir(), 'vanam reports e2e '))
    project = join(base, 'project')
    buildFixture(project, join(base, 'cards'))
    const made = spawnSync('uv', ['run', '--python', '3.11', 'python', 'web/e2e/real_results.py', project, join(base, 'cards')],
      { cwd: repo, encoding: 'utf8' })
    if (made.status !== 0) throw new Error(`real_results.py failed:\n${made.stdout}\n${made.stderr}`)
    port = String(await freePort())
    let out = ''
    child = spawn('uv', ['run', '--python', '3.11', 'vanam', '-p', project, 'serve', '--port', port],
      { cwd: repo, detached: process.platform !== 'win32', stdio: ['ignore', 'pipe', 'pipe'] })
    child.stdout?.on('data', (d) => { out += d })
    child.stderr?.on('data', (d) => { out += d })
    await ready(Number(port), child, () => out)
  })
  test.afterAll(async () => {
    if (child) killTree(child)
    await new Promise((r) => setTimeout(r, 500))
    try { rmSync(base, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }) } catch { /* temp */ }
  })
  const officer = (page: Page) => open(page, port, 'officer', 'e2e-only-officer-password-1')
  const saved = () => join(project, 'exports', 'reports')

  test('an officer previews, saves, reopens and downloads a range report', async ({ page }) => {
    const bad = watch(page)
    await officer(page)
    await expect(page.getByRole('row', { name: /Sambar.*Decided by a person.*1/ })).toBeVisible()
    await expect(page.getByText(/import 2 .*is partial and not acknowledged/)).toBeVisible()
    await expect(page.getByText(/It is not a headcount/)).toBeVisible()
    expect(readdirSync(saved())).toEqual([]) // a preview leaves nothing behind
    await shot(page, '1-preview')

    await page.getByRole('button', { name: 'Save range report' }).focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('heading', { name: 'Range report ready' })).toBeFocused()
    const id = new URL(page.url()).pathname.split('/').pop() as string
    expect(existsSync(join(saved(), id, 'range_report.csv'))).toBe(true)
    await shot(page, '2-ready')

    for (const name of ['range_report.csv', 'range_report.html']) {
      const wait = page.waitForEvent('download')
      await page.getByRole('button', { name: `Download ${name}` }).click()
      const file = await wait
      expect(file.suggestedFilename()).toBe(`${id}_${name}`)
      expect(readFileSync(await file.path())).toEqual(readFileSync(join(saved(), id, name)))
    }
    // The cookie alone does not hand out the file.
    expect((await page.request.get(`http://127.0.0.1:${port}/api/reports/${id}/files/range_report.csv`)).status()).toBe(403)

    await page.getByRole('link', { name: 'Back', exact: true }).click()
    await page.getByRole('link', { name: /^Open the Range report from/ }).click()
    await expect(page.getByRole('heading', { name: 'Range report ready' })).toBeVisible()
    await page.reload()
    await expect(page.getByRole('heading', { name: 'Range report ready' })).toBeVisible()
    expect(bad).toEqual([])
  })

  test('an officer exports a Camtrap DP package that is honest about missing data', async ({ page }) => {
    const bad = watch(page)
    await officer(page)
    await page.getByRole('link', { name: 'Export Camtrap DP' }).click()
    // The fixture camera has no coordinates, which Camtrap DP requires.
    await expect(page.getByRole('heading', { name: 'This package does not meet the Camtrap DP rules' })).toBeVisible()
    await expect(page.getByText('Preview passed')).toHaveCount(0)
    await expect(page.getByText(/CAM-01: coordinates missing/)).toBeVisible()
    await shot(page, '3-camtrap')
    await page.getByRole('button', { name: 'Create package' }).click()
    await expect(page.getByRole('heading', { name: 'Package ready' })).toBeFocused()
    await expect(page.getByRole('button', { name: /^Download / })).toHaveCount(4)
    await shot(page, '4-package')
    expect(bad).toEqual([])
  })

  test('a ranger is told why there are no reports', async ({ page }) => {
    const bad = watch(page)
    await open(page, port, 'ranger', 'e2e-only-ranger-password-1')
    await expect(page.getByText(/Reports are for range officers and admins/)).toBeVisible()
    expect((await page.request.get(`http://127.0.0.1:${port}/api/reports`)).status()).toBe(403)
    expect(bad).toEqual([])
  })

  test('fits 1366x768 and a narrow window without sideways scrolling', async ({ page }) => {
    await officer(page)
    for (const [width, height] of [[1366, 768], [800, 900]]) {
      await page.setViewportSize({ width, height })
      await expect(page.getByRole('button', { name: 'Save range report' })).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0)
      await shot(page, `5-${width}`)
    }
  })
})
