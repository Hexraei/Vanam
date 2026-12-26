// Shared helpers for the README screenshot and demo-video scripts (not part of the product).
import fs from 'node:fs'
export const BASE = process.env.VANAM_URL ?? 'http://127.0.0.1:8091'
export const LOGINS = process.env.VANAM_DEMO_LOGINS ?? 'D:/vanam-demo/DEMO-LOGINS.txt'
export function password(user) {
  const m = fs.readFileSync(LOGINS, 'utf8').match(new RegExp(`^${user}\\s+(\\S+)`, 'm'))
  if (!m) throw new Error(`no login for ${user}`)
  return m[1]
}
export async function login(page, user) {
  await page.goto(`${BASE}/`)
  await page.getByLabel('Username').fill(user)
  await page.getByLabel('Password').fill(password(user))
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('link', { name: 'Home', exact: true }).waitFor()
}
