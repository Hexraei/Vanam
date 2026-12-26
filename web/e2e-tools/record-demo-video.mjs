// Records a ~2-3 minute silent walkthrough of a running DEMO project (synthetic data, mock models).
// Usage: node e2e-tools/record-demo-video.mjs <outdir>   -> writes <outdir>/demo.webm
// Captions and the cursor dot are injected into the page by this script only; the product has neither.
// Run against a throwaway COPY of the demo project: the script imports cards and records decisions.
import { chromium } from '@playwright/test'
import { BASE, password } from './lib.mjs'

const out = process.argv[2] ?? 'video'
const b = await chromium.launch()
const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, recordVideo: { dir: out, size: { width: 1440, height: 900 } } })
await ctx.addInitScript(() => {
  const mount = () => {
    if (document.getElementById('__cap')) return
    const cap = document.createElement('div')
    cap.id = '__cap'
    cap.style.cssText = 'position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:2147483647;background:rgba(0,30,10,.92);color:#fff;font:600 22px Inter,system-ui,sans-serif;padding:12px 26px;border-radius:12px;display:none;pointer-events:none;max-width:1100px;text-align:center'
    const dot = document.createElement('div')
    dot.id = '__dot'
    dot.style.cssText = 'position:fixed;left:0;top:0;width:22px;height:22px;margin:-11px 0 0 -11px;border-radius:50%;background:rgba(255,200,0,.75);border:2px solid #fff;box-shadow:0 0 6px #0008;z-index:2147483647;pointer-events:none'
    document.documentElement.append(cap, dot)
    addEventListener('mousemove', (e) => { dot.style.left = e.clientX + 'px'; dot.style.top = e.clientY + 'px' }, true)
  }
  if (document.documentElement) mount(); else addEventListener('DOMContentLoaded', mount)
  window.__cap = (t) => { mount(); const c = document.getElementById('__cap'); c.textContent = t; c.style.display = t ? 'block' : 'none' }
})
const p = await ctx.newPage()
const PACE = 1.7 // slow everything down so the video is watchable
const wait = (ms = 1800) => p.waitForTimeout(ms * PACE)
const caption = async (t) => { await p.evaluate((x) => window.__cap?.(x), t).catch(() => {}) }
const step = async (name, fn) => { try { await fn() } catch (e) { console.error(`STEP FAILED: ${name}: ${String(e).split('\n')[0]}`) } }
const glide = async (loc) => { const bb = await loc.boundingBox(); if (bb) await p.mouse.move(bb.x + bb.width / 2, bb.y + bb.height / 2, { steps: 30 }) }
const click = async (loc) => { await loc.scrollIntoViewIfNeeded(); await glide(loc); await wait(400); await loc.click() }
const link = (n) => p.getByRole('link', { name: n, exact: true })
await p.mouse.move(700, 300)

async function login(user) {
  await p.goto(`${BASE}/`)
  await p.getByLabel('Username').pressSequentially(user, { delay: 70 })
  await p.getByLabel('Password').pressSequentially(password(user), { delay: 40 })
  await wait(500)
  await click(p.getByRole('button', { name: 'Sign in' }))
  await link('Home').waitFor()
}

await step('login', async () => { await caption('1  Sign in as the range officer'); await p.goto(`${BASE}/`); await wait(1500); await login('range_officer'); await wait() })
await step('home', async () => { await caption('2  Home: detection events, species, cameras (counts are events, not head-counts)'); await glide(p.getByText('Detection events').first()); await wait(2500); await p.mouse.wheel(0, 300); await wait(1500) })

await step('import', async () => {
  await caption('3  Import an SD card: copied with checksums, the card stays unchanged')
  await click(link('Import SD card')); await wait()
  await click(p.getByRole('radio', { name: /card-E-LIVE-IMPORT\b/ }))
  await wait(800)
  const cam = p.getByLabel('Camera'); await glide(cam)
  const opts = await cam.locator('option').evaluateAll((o) => o.map((x) => x.value).filter(Boolean))
  if (opts[0]) await cam.selectOption(opts[0])
  await wait(800)
  await click(p.getByRole('button', { name: 'Start import' }))
  await caption('3  Live import: progress, then every copy is checked against the original')
  await p.getByRole('heading', { name: 'Every copy matches' }).waitFor({ timeout: 120000 })
  await wait(2500)
})
await step('second copy', async () => {
  await caption('3  Optional second copy on another disk, hash-checked')
  const pick = p.getByLabel('Second copy disk'); await glide(pick)
  const labels = await pick.locator('option').allTextContents()
  const l = labels.find((o) => o.startsWith('second-disk')) ?? labels[labels.length - 1]
  await pick.selectOption({ label: l }); await wait(800)
  await click(p.getByRole('button', { name: 'Make a second copy' }))
  await p.getByText(/Verified second copy/).waitFor({ timeout: 120000 })
  await wait(2500)
})
await step('partial import', async () => {
  await caption('3  A damaged card: the partial import is flagged, never hidden')
  await click(p.getByRole('button', { name: 'Import another card' })); await wait(1000)
  await click(p.getByRole('radio', { name: /card-F-damaged-mixed\b/ })); await wait(800)
  await click(p.getByRole('button', { name: 'Start import' }))
  await p.getByRole('heading', { name: /Copy finished, with files that need a look/ }).waitFor({ timeout: 120000 })
  await wait(3500)
  const close = p.getByRole('button', { name: 'Close' }); if (await close.isVisible()) await click(close)
})

await step('review', async () => {
  await caption('4  Review queue: people and vehicle events first, similar events grouped')
  await click(link('Ranger review')); await wait(2500)
  await p.mouse.wheel(0, 250); await wait(1500); await p.mouse.wheel(0, -250); await wait(800)
  await click(p.getByText('Start review')); await p.waitForURL(/\/review\/\d+/); await wait(2500)
  await caption('4  Open an event: photos, detector boxes, model hint (mock)')
  await glide(p.getByRole('button', { name: /Zoom in/ })); await wait(2000)
})
await step('decide', async () => {
  await caption('4  Record a decision: Accept')
  await click(p.getByRole('button', { name: /Accept/ })); await wait(2000)
  await caption('4  Every decision is reversible: Undo')
  const undo = p.getByRole('button', { name: 'Undo' }).first(); await undo.waitFor({ timeout: 8000 })
  await click(undo); await wait(2500)
})
await step('visits', async () => {
  await caption('5  Visits: files of one camera taken close together become one event')
  await click(link('Visits')); await wait(2000)
  const pickCard = p.getByLabel('Import', { exact: true }); const cards = await pickCard.locator('option').allTextContents()
  const vc = cards.find((o) => o.startsWith('Visits card')); if (vc) { await glide(pickCard); await pickCard.selectOption({ label: vc }); await wait(1500) }
  const prep = p.getByRole('button', { name: 'Prepare visits' })
  if (await prep.isVisible().catch(() => false)) { await click(prep); await prep.waitFor({ state: 'hidden', timeout: 120000 }); await wait(2500) }
  await p.mouse.wheel(0, 300); await wait(1500)
})
await step('archive', async () => { await caption('6  Archive: manual, restorable, audited; auto-archive is off by default'); await click(link('Archive')); await wait(3000); await p.mouse.wheel(0, 300); await wait(2000) })
await step('reports', async () => { await caption('7  Reports: refuses to report on mock-model output'); await click(link('Reports')); await wait(4000) })
await step('models', async () => { await caption('8  Model checks: which models ran, candidates and rollback'); await click(link('Model checks')); await wait(3000); await p.mouse.wheel(0, 300); await wait(2000) })

await step('ranger', async () => {
  await caption('9  Sign out, then sign in as a ranger')
  await click(p.getByRole('button', { name: 'Account menu' })); await wait(800)
  await click(p.getByRole('button', { name: 'Sign out' })); await p.getByRole('heading', { name: 'Sign in' }).waitFor(); await wait(1200)
  await login('ranger'); await wait(1500)
  await caption('9  The ranger sees fewer events: people and vehicle imagery is restricted')
  await click(link('Ranger review')); await wait(4000)
})
await caption(''); await wait(800)
const v = p.video()
await ctx.close(); await b.close()
console.log('video:', await v.path())
