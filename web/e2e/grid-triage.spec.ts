import { expect, test } from '@playwright/test'
import { openReview, watchErrors } from './review-server'

// Runs before review.spec.ts (alphabetical order, one worker) and undoes its own batch, so that
// the review tests meet the same events.
test('a range officer marks possible empties in the grid, keeps one out, then undoes', async ({ page }) => {
  const errors = watchErrors(page)
  await openReview(page, 'officer_')
  await page.getByRole('link', { name: /Possible empties/ }).click()
  await expect(page).toHaveURL(/\/review\/grid\?kind=empty$/)
  const tiles = page.locator('.tile')
  await expect(tiles.first()).toBeFocused()
  const n = await tiles.count()
  expect(n).toBeGreaterThan(1)
  await expect(page.getByRole('button', { name: `Mark ${n} as nothing there` })).toBeEnabled()

  await page.keyboard.press('z')
  await expect(page.getByRole('dialog').getByRole('img').or(page.locator('.enlarged__img'))).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(tiles.first()).toBeFocused()

  await page.keyboard.press('ArrowRight')
  await expect(tiles.nth(1)).toBeFocused()
  await page.keyboard.press('ArrowLeft')
  await page.keyboard.press('Space')
  await expect(tiles.first()).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: `Mark ${n - 1} as nothing there` })).toBeEnabled()
  await page.keyboard.press('Enter')
  await expect(page.getByText(`Saved ${n - 1}.`)).toBeVisible()
  await expect(tiles).toHaveCount(1)
  await expect(tiles.first()).toHaveAttribute('aria-pressed', 'true') // still kept out of the next batch
  await expect(page.getByRole('button', { name: 'Mark 0 as nothing there' })).toBeDisabled()

  await page.keyboard.press('u')
  await expect(page.getByText(`Undone: ${n - 1}.`)).toBeVisible()
  await expect(tiles).toHaveCount(n)
  expect(errors).toEqual([])
})

test('a ranger who gets no photos cannot decide on them in the grid', async ({ page }) => {
  await openReview(page, 'ranger_')
  await page.getByRole('link', { name: /Possible empties/ }).click()
  await expect(page.locator('.tile').first()).toContainText('No photo to show')
  await expect(page.getByRole('button', { name: 'Mark 0 as nothing there' })).toBeDisabled()
})
