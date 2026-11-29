// Runs first (files run alphabetically, one worker): it needs several untouched empty events
// from the demo card, and it undoes its own batch so the later specs see the same data.
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

test('range officer clears likely-empty events in the grid, pulling one out, then undoes', async ({ page }) => {
  await page.goto('/review')
  await page.getByLabel(/name/i).fill('oviya')
  await page.getByLabel(/password/i).fill('oviya-password-1')
  await page.getByRole('button', { name: /log in/i }).click()
  await expect(page).toHaveURL(/\/review$/)

  await page.getByRole('link', { name: /no animal found/i }).click()
  await expect(page).toHaveURL(/\/triage\?kind=empty$/)
  const tiles = page.getByRole('listitem').getByRole('button')
  await expect(tiles.first()).toBeVisible()
  const n = await tiles.count()
  expect(n).toBeGreaterThan(1)

  const axe = await new AxeBuilder({ page }).analyze()
  expect(axe.violations.map((v) => v.id)).toEqual([])

  await page.keyboard.press('Space')  // the first tile stays for one-by-one review
  await expect(tiles.first()).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: new RegExp(`mark ${n - 1} empty`, 'i') })).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('status')).toContainText(`Saved ${n - 1}`)
  await expect(tiles).toHaveCount(1)  // only the pulled-out event is left in the grid

  await page.keyboard.press('u')
  await expect(page.getByRole('status')).toHaveCount(0)
  await expect(tiles).toHaveCount(n)
})
