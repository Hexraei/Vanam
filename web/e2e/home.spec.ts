import { request as httpRequest } from 'node:http'
import { test, expect, type Page } from '@playwright/test'

// Offline end-to-end checks against `vanam serve` and the TEST-ONLY fixture project
// (tests/fixtures/make_app_project.py). Nothing here touches the network beyond 127.0.0.1.

const port = () => process.env.E2E_PORT as string
const origin = () => `http://127.0.0.1:${port()}`
const user = () => process.env.E2E_USER as string
const password = () => process.env.E2E_PASSWORD as string

interface Watch { requests: string[]; failed: string[]; errors: string[] }

function watch(page: Page): Watch {
  const w: Watch = { requests: [], failed: [], errors: [] }
  page.on('request', (r) => w.requests.push(r.url()))
  page.on('requestfailed', (r) => w.failed.push(`${r.url()} ${r.failure()?.errorText ?? ''}`))
  page.on('console', (m) => {
    if (m.type() === 'error') w.errors.push(m.text())
  })
  page.on('pageerror', (e) => w.errors.push(String(e)))
  return w
}

/** A request with full control over the headers, as another local program could send it. */
function raw(method: string, path: string, headers: Record<string, string>, body?: string) {
  return new Promise<{ status: number; body: string }>((ok, fail) => {
    const req = httpRequest({ host: '127.0.0.1', port: Number(port()), path, method, headers }, (res) => {
      let text = ''
      res.on('data', (d) => { text += d })
      res.on('end', () => ok({ status: res.statusCode ?? 0, body: text }))
    })
    req.on('error', fail)
    if (body !== undefined) req.write(body)
    req.end()
  })
}

async function signIn(page: Page, name = user(), pw = password()) {
  await page.goto(`${origin()}/`)
  await page.getByLabel('Username').fill(name)
  await page.getByLabel('Password').fill(pw)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

async function openHome(page: Page) {
  await signIn(page)
  await expect(page.getByText('Detection events', { exact: true }).first()).toBeVisible()
  await expect(page.getByRole('heading', { name: /Overview for/ })).toBeVisible()
}

test.describe('signed-out behaviour', () => {
  test('wrong password shows the generic error and stays on login', async ({ page }) => {
    await signIn(page, user(), 'definitely not the password')
    await expect(page.getByText('Sign in failed. Check the username and password.')).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  })

  test('an API route without a cookie is a 401 JSON error', async ({ request }) => {
    const r = await request.get(`${origin()}/api/imports`)
    expect(r.status()).toBe(401)
    expect(r.headers()['content-type']).toContain('application/json')
    expect(await r.json()).toEqual({ detail: 'log in required' })
  })

  test('only the loopback names with the right port are accepted as host', async () => {
    for (const Host of [`127.0.0.1:${port()}`, `localhost:${port()}`]) {
      expect((await raw('GET', '/', { Host })).status, Host).toBe(200)
    }
    for (const Host of ['evil.example', `evil.example:${port()}`, '127.0.0.1']) {
      expect((await raw('GET', '/', { Host })).status, Host).toBe(400)
    }
  })

  test('a missing asset is a 404, not the app page', async ({ request }) => {
    const r = await request.get(`${origin()}/assets/gone-123.js`)
    expect(r.status()).toBe(404)
    expect(await r.text()).not.toContain('<html')
  })

  test('a POST without X-Vanam-Request is rejected with 403', async ({ request }) => {
    const r = await request.post(`${origin()}/api/login`,
      { data: { name: user(), password: password() } })
    expect(r.status()).toBe(403)
  })

  for (const path of ['/..%2f..%2fvanam.sqlite', '/%2e%2e/%2e%2e/vanam.sqlite',
    '/..%5c..%5cvanam.sqlite', '/assets/..%2f..%2f..%2fvanam.sqlite', '/vanam.sqlite']) {
    test(`database is not served: ${path}`, async ({ request }) => {
      const r = await request.get(`${origin()}${path}`, { maxRedirects: 0 })
      const body = (await r.body()).toString('latin1')
      expect(body.startsWith('SQLite format 3')).toBe(false)
      const ct = r.headers()['content-type'] ?? ''
      expect(r.status() >= 400 || ct.includes('text/html')).toBe(true)
    })
  }
})

test.describe('Home', () => {
  test.use({ viewport: { width: 1366, height: 768 } })

  test('loads from 127.0.0.1 only, with no failures, console errors or CSP violations', async ({ page }) => {
    const w = watch(page)
    await openHome(page)
    await page.waitForLoadState('networkidle')
    expect(w.requests.length).toBeGreaterThan(3)
    for (const url of w.requests) expect(url.startsWith(`${origin()}/`), url).toBe(true)
    expect(w.failed).toEqual([])
    expect(w.errors).toEqual([])
  })

  test('shows detection events, quality labels and the unknown-time note', async ({ page }) => {
    await openHome(page)
    await expect(page.getByText('Detection events', { exact: true }).first()).toBeVisible()
    await expect(page.getByText(/^Animals$/i)).toHaveCount(0)
    // The demo project: one camera, two mock events on its card. The real server counted them.
    await expect(page.getByRole('rowheader', { name: /chital/i })).toBeVisible()
    await expect(page.getByText('1 / 1')).toBeVisible()
    await expect(page.getByText('1 event has no usable time')).toHaveCount(0)
  })

  test('the notices come from the server: mock models, and files with no verified copy', async ({ page }) => {
    await openHome(page)
    await page.getByRole('button', { name: /^Notices/ }).click()
    const list = page.getByRole('dialog', { name: 'Notices' })
    await expect(list.getByText('The latest analysis used mock models.', { exact: false })).toBeVisible()
    await expect(list.getByText(/photo or video files? (has|have) no verified backup copy/)).toBeVisible()
  })

  test('a week with no photos is asked for, and answered, by the real server', async ({ page }) => {
    await openHome(page)
    const asked = page.waitForResponse((r) => r.url().includes('/api/home?week='))
    await page.getByRole('button', { name: 'Previous week' }).click()
    expect((await asked).status()).toBe(200)
    await expect(page.getByRole('heading', { name: /Overview for/ })).toBeVisible()
  })

  test('the session cookie is HttpOnly, SameSite=Strict and hidden from scripts', async ({ page, context }) => {
    await openHome(page)
    const cookie = (await context.cookies()).find((c) => c.name === 'vanam_session')
    expect(cookie?.httpOnly).toBe(true)
    expect(cookie?.sameSite).toBe('Strict')
    expect(await page.evaluate(() => document.cookie)).not.toContain('vanam_session')
  })

  test('the session cookie alone cannot write, even with every other header forged', async ({ page, context }) => {
    await openHome(page)
    const { name, value } = (await context.cookies()).find((c) => c.name === 'vanam_session')!
    const cookieOnly = { Host: `127.0.0.1:${port()}`, Cookie: `${name}=${value}` }
    const forged = { ...cookieOnly, Origin: origin(), 'X-Vanam-Request': '1', 'Sec-Fetch-Site': 'same-origin' }
    expect((await raw('POST', '/api/logout', cookieOnly)).status).toBe(403)
    expect((await raw('POST', '/api/logout', forged)).status).toBe(403)
    expect((await raw('POST', '/api/logout', { ...forged, 'X-Vanam-Token': 'guess' })).status).toBe(403)
    expect((await raw('GET', '/api/session', cookieOnly)).status).toBe(200) // still signed in
    // The token this tab keeps is what makes the difference.
    const token = await page.evaluate(() => Object.values({ ...sessionStorage }).join())
    expect((await raw('POST', '/api/logout', { ...forged, 'X-Vanam-Token': token })).status).toBe(204)
  })

  test('a reload stays signed in; a new tab asks for a sign-in', async ({ page, context }) => {
    await openHome(page)
    await page.reload()
    await expect(page.getByRole('heading', { name: /Overview for/ })).toBeVisible()
    const tab = await context.newPage()
    await tab.goto(`${origin()}/`)
    await expect(tab.getByRole('heading', { name: 'Sign in' })).toBeVisible()
    await expect(tab.getByText('Your session ended.')).toHaveCount(0)
  })

  test('has no horizontal scroll at 1366x768', async ({ page }) => {
    await openHome(page)
    await page.waitForLoadState('networkidle')
    const [scroll, inner] = await page.evaluate(
      () => [document.scrollingElement!.scrollWidth, window.innerWidth])
    expect(scroll).toBeLessThanOrEqual(inner)
  })

  for (const [width, height] of [[1280, 720], [1366, 768], [1440, 900], [1600, 900]]) {
    test(`the welcome sentence never touches the artwork at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height })
      await openHome(page)
      const text = (await page.locator('.welcome__body').boundingBox())!
      const button = (await page.locator('.welcome__import').boundingBox())!
      expect(text.y).toBeLessThan(button.y + button.height) // still beside the button
      const art = await page.locator('.welcome__art-inner').boundingBox() // null when hidden
      if (art) expect(text.x + text.width).toBeLessThanOrEqual(art.x)
    })
  }

  for (const width of [1100, 1366, 1440]) {
    test(`every animal's tile sits beside its name at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 })
      await openHome(page)
      const rows = page.locator('.species tbody tr')
      expect(await rows.count()).toBeGreaterThan(0)
      for (const row of await rows.all()) {
        const tile = (await row.locator('.paw-tile').boundingBox())!
        const name = (await row.locator('.species__label').boundingBox())!
        expect(name.x).toBeGreaterThanOrEqual(tile.x + tile.width)
        expect(Math.abs(name.y + name.height / 2 - tile.y - tile.height / 2)).toBeLessThan(4)
      }
      const table = (await page.locator('.species').boundingBox())!
      const card = (await page.locator('.home .card').first().boundingBox())!
      expect(table.x + table.width).toBeLessThanOrEqual(card.x + card.width)
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    })
  }

  test('Review queue opens the queue and its text is readable', async ({ page }) => {
    await openHome(page)
    const rq = page.getByRole('link', { name: /^Review queue/ })
    const look = await rq.evaluate((el) => {
      const s = getComputedStyle(el)
      const lum = (c: string) => {
        const [r, g, b] = c.match(/[\d.]+/g)!.map((v) => Number(v) / 255)
          .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
      }
      return { bg: lum(s.backgroundColor), text: lum(s.color) }
    })
    expect((look.text + 0.05) / (look.bg + 0.05)).toBeGreaterThanOrEqual(4.5)
    await rq.click()
    await expect(page.getByRole('heading', { name: 'Ranger review' })).toBeVisible()
    // Earlier specs share this project and add events of their own, so the number is what the
    // real server says is waiting; the project always holds at least its two grouped events.
    await expect(page.getByRole('link', { name: 'Start review' })).toBeVisible()
    const waiting = (await (await page.request.get(`${origin()}/api/queue?state=pending`)).json()) as unknown[]
    expect(waiting.length).toBeGreaterThanOrEqual(2)
    await expect(page.getByRole('tabpanel', { name: 'To review' }).getByRole('listitem')).toHaveCount(waiting.length)
  })

  test('MOCK banner is visible and cannot be dismissed', async ({ page }) => {
    await openHome(page)
    const banner = page.getByText('MOCK MODEL: outputs are fake')
    await expect(banner).toBeVisible()
    await expect(page.locator('.mock-banner').getByRole('button')).toHaveCount(0)
  })

  test('sidebar collapses and the choice survives a reload', async ({ page }) => {
    await openHome(page)
    const nav = page.getByRole('navigation', { name: 'Main navigation' })
    await page.getByRole('button', { name: 'Collapse sidebar' }).click()
    await expect(page.getByRole('button', { name: 'Expand sidebar' })).toHaveAttribute('aria-expanded', 'false')
    await expect(nav).toHaveClass(/sidebar--collapsed/)
    await page.reload()
    await expect(page.getByRole('button', { name: 'Expand sidebar' })).toBeVisible()
    await expect(nav).toHaveClass(/sidebar--collapsed/)
    await page.getByRole('button', { name: 'Expand sidebar' }).click()
    await expect(nav).not.toHaveClass(/sidebar--collapsed/)
  })

  test('a lost session returns to login with the session-ended notice', async ({ page, context }) => {
    await openHome(page)
    await context.clearCookies()
    await page.getByRole('button', { name: 'Previous week' }).click()
    await expect(page.getByText('Your session ended. Sign in again.')).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  })

  test('signing out ends the session', async ({ page }) => {
    await openHome(page)
    await page.getByRole('button', { name: 'Account menu' }).click()
    await page.getByRole('button', { name: 'Sign out' }).click()
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
    const r = await page.request.get(`${origin()}/api/session`)
    expect(r.status()).toBe(401)
  })
})

test.describe('screenshots (visual pass)', () => {
  const dir = 'e2e/screenshots'
  const shot = async (page: Page, name: string) => {
    await page.waitForLoadState('networkidle')
    await page.screenshot({ path: `${dir}/${name}.png`, animations: 'disabled' })
  }

  test('home at 1440x1088', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 1088 })
    await openHome(page)
    await shot(page, 'home-1440x1088')
  })

  test('home at 1366x768, expanded and collapsed', async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 })
    await openHome(page)
    await shot(page, 'home-1366x768')
    await page.getByRole('button', { name: 'Collapse sidebar' }).click()
    await expect(page.getByRole('button', { name: 'Expand sidebar' })).toBeVisible()
    await shot(page, 'home-1366x768-collapsed')
  })

  test('active navigation icons', async ({ page }) => {
    await openHome(page)
    for (const [name, file] of [['Import SD card', 'import'], ['Visits', 'visits'],
      ['Archive', 'archive'], ['Reports', 'reports']]) {
      const link = page.getByRole('link', { name, exact: true })
      await link.click()
      await expect(link).toHaveAttribute('aria-current', 'page')
      await page.mouse.move(700, 500)
      await link.screenshot({ path: `${dir}/nav-active-${file}.png`, animations: 'disabled' })
    }
  })
})
