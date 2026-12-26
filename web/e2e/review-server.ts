import { expect, type APIRequestContext, type Page } from '@playwright/test'
import type { DecisionBody, EventDetail, QueueRow, QueueState } from '../src/api/types'
import { mockPending } from './pending'

export type Who = '' | 'ranger_' | 'protection_' | 'officer_'
export const origin = () => `http://127.0.0.1:${process.env.E2E_REVIEW_PORT}`
const creds = () => JSON.parse(process.env.E2E_REVIEW_CREDS as string) as Record<string, string>

export async function fillLogin(page: Page, who: Who): Promise<void> {
  await page.getByLabel('Username').fill(creds()[`${who}username`])
  await page.getByLabel('Password').fill(creds()[`${who}password`])
  await page.getByRole('button', { name: 'Sign in' }).click()
}
export async function openReview(page: Page, who: Who): Promise<void> {
  await mockPending(page)
  await page.goto(`${origin()}/review`)
  await fillLogin(page, who)
  await expect(page.getByRole('heading', { name: 'Ranger review' })).toBeVisible()
}

export const queue = async (req: APIRequestContext, state: QueueState = 'pending') =>
  (await (await req.get(`${origin()}/api/queue?state=${state}`)).json()) as QueueRow[]
export const detail = async (req: APIRequestContext, id: number) =>
  (await (await req.get(`${origin()}/api/events/${id}`)).json()) as EventDetail & { review_state: string }

/** Saves a decision as the signed-in page would. */
export async function decide(page: Page, id: number, body: Partial<DecisionBody>): Promise<void> {
  const token = await page.evaluate(() => sessionStorage.getItem('vanam.token'))
  const r = await page.request.post(`${origin()}/api/events/${id}/decision`, {
    data: body, headers: { 'X-Vanam-Request': '1', 'X-Vanam-Token': token ?? '', Origin: origin() },
  })
  expect(r.ok(), await r.text()).toBe(true)
}

/** Console errors other than refused requests, which the browser logs by itself. */
export function watchErrors(page: Page): string[] {
  const errors: string[] = []
  page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) errors.push(m.text()) })
  page.on('pageerror', (e) => errors.push(String(e)))
  return errors
}
