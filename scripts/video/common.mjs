// Shared helpers for the launch-video capture scripts (not part of the product).
import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
const here = path.dirname(fileURLToPath(import.meta.url))
const req = createRequire(path.join(here, '../../web/package.json'))
export const { chromium } = req('@playwright/test')
export const BASE = process.env.VANAM_URL ?? 'http://127.0.0.1:8092'
export const BUILD = process.env.LAUNCH_DIR ?? 'D:/vanam-launch-build'
export const CLIPS = process.env.CLIPS_DIR ?? 'D:/vanam-demo/clips'
export const STATE = (u) => `${BUILD}/state-${u}.json`
export const W = 1920, H = 1080
export function password(user) {
  const m = fs.readFileSync(`${BUILD}/LOGINS.txt`, 'utf8').match(new RegExp(`^${user}\\s+(\\S+)`, 'm'))
  if (!m) throw new Error(`no login for ${user}`)
  return m[1]
}
export async function loginState(browser, user) {
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1 })
  const p = await ctx.newPage()
  await p.goto(`${BASE}/`)
  await p.getByLabel('Username').fill(user)
  await p.getByLabel('Password').fill(password(user))
  await p.getByRole('button', { name: 'Sign in' }).click()
  await p.getByRole('link', { name: 'Home', exact: true }).waitFor()
  const ss = await p.evaluate(() => JSON.stringify({ ...window.sessionStorage }))
  const st = await ctx.storageState()
  fs.writeFileSync(STATE(user), JSON.stringify({ st, ss }))
  await ctx.close()
}
export async function authedContext(browser, user, extra = {}) {
  const { st, ss } = JSON.parse(fs.readFileSync(STATE(user), 'utf8'))
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1, storageState: st, ...extra })
  await ctx.addInitScript((s) => { for (const [k, v] of Object.entries(JSON.parse(s))) window.sessionStorage.setItem(k, v) }, ss)
  return ctx
}
