// Records each launch-video beat as its own 1920x1080 clip (silent). Usage: node capture.mjs [beat ...]
// Needs the single project (D:/vanam-project, see README) served on :8098. Passwords are read from LOGINS.txt off-camera.
import fs from 'node:fs'
import { chromium, loginState, authedContext, BASE, CLIPS, W, H } from './common.mjs'
const only = process.argv.slice(2)
fs.mkdirSync(CLIPS, { recursive: true })
const b = await chromium.launch()
for (const u of ['range_officer', 'ranger']) await loginState(b, u)

const DOT = () => {
  const mk = () => {
    if (document.getElementById('__dot')) return
    const d = document.createElement('div'); d.id = '__dot'
    d.style.cssText = 'position:fixed;left:-50px;top:-50px;width:26px;height:26px;margin:-13px 0 0 -13px;border-radius:50%;background:rgba(255,205,60,.8);border:2px solid #fff;box-shadow:0 0 8px #0009;z-index:2147483647;pointer-events:none'
    document.documentElement.append(d)
    addEventListener('mousemove', (e) => { d.style.left = e.clientX + 'px'; d.style.top = e.clientY + 'px' }, true)
  }
  if (document.documentElement) mk(); else addEventListener('DOMContentLoaded', mk)
}
async function beat(name, user, fn) {
  if (only.length && !only.includes(name)) return
  const dir = `${CLIPS}/${name}`
  fs.rmSync(dir, { recursive: true, force: true })
  const ctx = await authedContext(b, user, { recordVideo: { dir, size: { width: W, height: H } } })
  await ctx.addInitScript(DOT)
  const p = await ctx.newPage()
  const wait = (ms) => p.waitForTimeout(ms)
  const glide = async (loc) => { const bb = await loc.boundingBox(); if (bb) await p.mouse.move(bb.x + bb.width / 2, bb.y + bb.height / 2, { steps: 18 }) }
  const click = async (loc) => { await glide(loc); await wait(150); await loc.click() }
  try { await fn(p, { wait, glide, click }) } catch (e) { console.error(`BEAT ${name} FAILED: ${String(e).split('\n')[0]}`) }
  const v = p.video()
  await ctx.close()
  fs.renameSync(await v.path(), `${CLIPS}/${name}.webm`)
  fs.rmSync(dir, { recursive: true, force: true })
  console.log('clip', name)
}

await beat('import', 'range_officer', async (p, { wait, click }) => {
  await p.goto(`${BASE}/import`); await wait(900)
  await click(p.getByRole('radio', { name: /card-D-fieldphotos/ })); await wait(300)
  const cam = p.getByLabel('Camera'); await cam.selectOption({ index: 1 }); await wait(300)
  await click(p.getByRole('button', { name: 'Start import' }))
  await p.getByRole('heading', { name: 'Every copy matches' }).waitFor({ timeout: 90000 })
  await wait(1800)
})
await beat('review', 'range_officer', async (p, { wait, click }) => {
  await p.goto(`${BASE}/review`); await wait(1800)
  await click(p.getByText(/Possible empties/).first()); await wait(2200)
  await p.goBack(); await wait(700)
  // tiger close-up: no mock suggestion, so the officer sets the human label (decision) and accepts
  await p.goto(`${BASE}/review/5`); await wait(1500)
  await click(p.getByRole('button', { name: /Change species|Choose species/ })); await wait(400)
  await p.getByRole('combobox', { name: 'Species name' }).pressSequentially('Tiger', { delay: 90 }); await wait(500)
  await click(p.getByRole('option').first()); await wait(900)
  await p.keyboard.press('a'); await wait(1800)
  await p.keyboard.press('u'); await wait(1800)
})
await beat('burst', 'range_officer', async (p, { wait }) => {
  await p.goto(`${BASE}/review/18`); await wait(1400)
  for (let i = 0; i < 3; i++) { await p.keyboard.press('ArrowRight'); await wait(650) }
  await wait(600)
})
await beat('ranger', 'ranger', async (p, { wait }) => {
  await p.goto(`${BASE}/review`); await wait(3200)
})
await beat('archive', 'range_officer', async (p, { wait }) => {
  await p.goto(`${BASE}/archive`); await wait(2600)
  await p.goto(`${BASE}/reports`); await wait(2800)
})
await beat('model', 'range_officer', async (p, { wait }) => {
  await p.goto(`${BASE}/model-checks`); await wait(1500); await p.mouse.wheel(0, 350); await wait(1500)
})
await b.close()
