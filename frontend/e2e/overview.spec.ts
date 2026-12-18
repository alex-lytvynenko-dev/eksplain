import { expect, test } from '@playwright/test'

// Assumes deploy/verify_phase_4.sh (or equivalent manual setup) has already
// applied the svc.noendpoints + workload.noresources scenarios and eks.irsa's
// baseline condition is present, then triggered at least one scan, against a
// backend reachable at VITE_API_BASE_URL (http://localhost:8000 in dev).
test('overview renders the health score and severity/category counts', async ({ page }) => {
  await page.goto('/')

  const healthScore = page.getByTestId('health-score-value')
  await expect(healthScore).toBeVisible()
  const scoreText = await healthScore.textContent()
  expect(Number(scoreText)).toBeGreaterThanOrEqual(0)
  expect(Number(scoreText)).toBeLessThanOrEqual(100)

  // svc.noendpoints and eks.irsa are both severity "high" — our chosen scenario
  // subset guarantees at least 2 high findings are present.
  const highTile = page.getByTestId('severity-tile-high')
  await expect(highTile).toBeVisible()
  const highCount = Number(await highTile.getAttribute('data-count'))
  expect(highCount).toBeGreaterThanOrEqual(2)

  // workload.noresources is severity "low".
  const lowTile = page.getByTestId('severity-tile-low')
  const lowCount = Number(await lowTile.getAttribute('data-count'))
  expect(lowCount).toBeGreaterThanOrEqual(1)

  await expect(page.getByTestId('category-breakdown')).toBeVisible()
  await expect(page.getByTestId('category-breakdown')).toContainText('networking')
  await expect(page.getByTestId('category-breakdown')).toContainText('workload')

  await expect(page.getByTestId('last-scan-time')).toBeVisible()
  await expect(page.getByTestId('scan-now-button')).toBeVisible()
})
