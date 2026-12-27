// Captures README screenshots at 1440x900 from a running demo project. Usage: node e2e-tools/shots.mjs <outdir>
import { chromium } from '@playwright/test'
import { BASE, login } from './lib.mjs'
const out = process.argv[2] ?? 'shots'
const b = await chromium.launch()
const ctx = await b.newContext({ viewport: { width: 1440, height: 900 } })
const p = await ctx.newPage()
const snap = async (n) => { await p.waitForTimeout(2500); await p.screenshot({ path: `${out}/${n}.png` }); console.log('shot', n, p.url()) }
await p.goto(`${BASE}/`); await p.getByLabel('Username').waitFor(); await snap('01-login')
await login(p, 'range_officer'); await snap('02-home')
await p.goto(`${BASE}/import`); await snap('03-import')
await p.goto(`${BASE}/review`); await snap('04-review-grid')
if (process.env.REVIEW_EVENT) await p.goto(`${BASE}/review/${process.env.REVIEW_EVENT}`)
else { await p.goto(`${BASE}/review`); await p.getByText('Start review').click(); await p.waitForURL(/\/review\/\d+/) }
await snap('05-review-event')
await p.goto(`${BASE}/visits`); await p.waitForTimeout(2500)
if (process.env.PREPARE && await p.getByRole('button', { name: 'Prepare visits' }).isVisible()) { await p.getByRole('button', { name: 'Prepare visits' }).click(); await p.getByRole('button', { name: 'Prepare visits' }).waitFor({ state: 'hidden', timeout: 120000 }); await p.waitForTimeout(2000) }
await snap('06-visits')
await p.goto(`${BASE}/archive`); await snap('07-archive')
await p.goto(`${BASE}/reports`); await snap('08-reports')
await p.goto(`${BASE}/model-checks`); await snap('09-model-checks')
await b.close()
