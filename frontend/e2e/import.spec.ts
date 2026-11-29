import { readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

// The throwaway second card the demo server built; path written by scripts/e2e_server.py.
const CARD2 = readFileSync(path.join(import.meta.dirname, '.card2-path'), 'utf-8').trim()

async function login(page: Page, name: string) {
  await page.goto('/review')
  await page.getByLabel(/name/i).fill(name)
  await page.getByLabel(/password/i).fill(`${name}-password-1`)
  await page.getByRole('button', { name: /log in/i }).click()
}

test('range officer imports a card and sees it prepared', async ({ page }) => {
  test.setTimeout(90_000)
  await login(page, 'oviya')
  await expect(page).toHaveURL(/\/review$/)
  await page.goto('/cards')
  await expect(page.getByRole('heading', { name: 'Import a card' })).toBeVisible()
  await page.getByLabel(/card or folder path/i).fill(CARD2)
  await page.getByLabel(/camera/i).fill('CAM-01')
  await page.getByLabel(/note/i).fill('North ridge')
  await page.getByRole('button', { name: /import and prepare/i }).click()
  // The background worker copies, analyses and groups the card; the page polls to done.
  // The fixture card includes unreadable files, so the honest end state flags them.
  const cardEntry = page.locator('li', { hasText: 'North ridge' })
  await expect(cardEntry.getByText('Done, some files left out')).toBeVisible({ timeout: 75_000 })
  await expect(cardEntry.getByText(/new photos copied and checked/)).toBeVisible()
  await expect(cardEntry.getByText(/could not be read; they are not in any event/)).toBeVisible()
  await expect(cardEntry.getByText(/new events formed/)).toBeVisible()
  await expect(cardEntry.getByText(/waiting in the review queue/)).toBeVisible()
  await expect(cardEntry.getByRole('button', { name: 'Retry' })).toBeVisible()
})

test('rangers cannot open the cards page API', async ({ page }) => {
  await login(page, 'rani')
  await expect(page).toHaveURL(/\/review$/)
  const status = await page.evaluate(async () => (await fetch('/api/imports')).status)
  expect(status).toBe(403)
})
