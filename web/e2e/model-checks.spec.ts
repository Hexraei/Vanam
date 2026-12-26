import { spawnSync } from 'node:child_process'
import { dirname, join } from 'node:path'
import { test, expect, type Page } from '@playwright/test'
import { ACTIVE } from '../src/model-checks/fixtures'
import { repo } from './fixture'
import { mockPending } from './pending'

// Model checks against the REAL `vanam serve`, with the TEST-ONLY records of seed_model_checks.py.
// Only the picture of an activated model uses a mocked answer: activating needs real weights.

const origin = () => `http://127.0.0.1:${process.env.E2E_PORT}`
const shots = 'e2e/screenshots'
let good = ''

test.beforeAll(() => {
  const cards = process.env.E2E_CARDS as string
  const made = spawnSync('uv', ['run', '--python', '3.11', 'python', 'web/e2e/seed_model_checks.py',
    join(dirname(cards), 'project'), join(cards, 'card-verify', 'DCIM', '100MEDIA')], { cwd: repo, encoding: 'utf8' })
  expect(made.status, made.stderr).toBe(0)
  good = made.stdout.trim()
})

async function open(page: Page, name: string, password: string) {
  await mockPending(page)
  await page.goto(`${origin()}/`)
  await page.getByLabel('Username').fill(name)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('link', { name: 'Model checks', exact: true }).click()
}
const admin = (page: Page) => open(page, process.env.E2E_USER as string, process.env.E2E_PASSWORD as string)

function watch(page: Page): string[] {
  const errors: string[] = []
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
  page.on('pageerror', (e) => errors.push(String(e)))
  page.on('request', (r) => { if (!r.url().startsWith(origin())) errors.push(`outside request ${r.url()}`) })
  return errors
}

for (const [width, height] of [[1440, 1088], [1366, 768], [1024, 768]]) {
  test(`shows the records with their limits, without sideways scroll at ${width}px`, async ({ page }) => {
    const errors = watch(page)
    await page.setViewportSize({ width, height })
    await admin(page)
    await expect(page.getByText('94.8%')).toBeVisible()
    await expect(page.getByText(/Not validated on field data/)).toBeVisible()
    await expect(page.getByText(/^Measured on the frozen test set.*500 detection events/)).toBeVisible()
    await expect(page.locator('main').getByText('Mock model: outputs are fake')).toHaveCount(2)
    await expect(page.getByText(/these timings are fake/)).toBeVisible()
    await expect(page.getByText(/AGPL-3.0/)).toBeVisible()
    await expect(page.getByText('Not configured', { exact: true }).first()).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.waitForLoadState('networkidle')
    await page.screenshot({ path: `${shots}/model-checks-${width}.png`, animations: 'disabled', fullPage: true })
    expect(errors).toEqual([])
  })
}

test('a candidate that missed its targets is blocked', async ({ page }) => {
  await admin(page)
  await page.getByRole('link', { name: 'View e2e-candidate-a 1' }).click()
  await expect(page.getByText('It did not meet the targets given for the comparison.')).toBeVisible()
})

test('activation, by keyboard, is refused by the server when the package cannot be loaded', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1088 })
  await admin(page)
  await page.getByRole('link', { name: 'Review release' }).click()
  await expect(page.getByText('+1.8 points')).toBeVisible()
  await page.screenshot({ path: `${shots}/model-checks-release.png`, animations: 'disabled', fullPage: true })
  await page.getByRole('button', { name: 'Activate model' }).focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: 'Cancel' })).toBeFocused()
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('alert')).toContainText('cannot be loaded, so nothing was changed')
  const body = await (await page.request.get(`${origin()}/api/model-checks`)).json()
  expect(body.in_use.map((m: { kind: string }) => m.kind)).toEqual(['mock', 'mock'])
})

test('a range officer can read but not activate; a ranger gets neither page nor data', async ({ page, context }) => {
  await open(page, 'officer', 'e2e-only-officer-password-1')
  await expect(page.getByText('94.8%')).toBeVisible()
  await page.getByRole('link', { name: 'Review release' }).click()
  await expect(page.getByText('Only an admin can activate a model.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Activate model' })).toHaveCount(0)
  // The server refuses too, with this session's own token.
  const token = await page.evaluate(() => Object.values({ ...sessionStorage }).join())
  const r = await page.request.post(`${origin()}/api/model-checks/candidates/${good}/activate`,
    { data: { evaluation_id: 1 }, headers: { Origin: origin(), 'X-Vanam-Request': '1', 'X-Vanam-Token': token } })
  expect(r.status()).toBe(403)
  expect((await r.json()).detail).toBe('only an admin can change the model in use')
  await context.clearCookies()
  const other = await context.newPage()
  await open(other, 'ranger', 'e2e-only-ranger-password-1')
  await expect(other.getByText('Only range officers and admins can open Model checks.')).toBeVisible()
  expect((await other.request.get(`${origin()}/api/model-checks`)).status()).toBe(403)
})

test('the active release page (mocked answer, for the picture)', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1088 })
  await page.route('**/api/model-checks', (route) => route.fulfill({ json: ACTIVE }))
  await admin(page)
  await page.getByRole('link', { name: 'See the active release' }).click()
  await expect(page.getByRole('heading', { name: 'field-net 2 is in use' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Roll back' })).toBeVisible()
  await page.screenshot({ path: `${shots}/model-checks-active.png`, animations: 'disabled', fullPage: true })
})
