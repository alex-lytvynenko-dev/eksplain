import { expect, test } from '@playwright/test'

// deploy/verify_ui.sh has applied the svc.noendpoints and workload.noresources scenarios and
// scanned. The eks.irsa fault is always present in the lab.

test('the overview scores the cluster and leads to its problems', async ({ page }) => {
  await page.goto('/')
  const score = Number(await page.getByTestId('health-score-value').textContent())
  expect(score).toBeGreaterThanOrEqual(0)
  expect(score).toBeLessThan(100)
  const count = async (severity: string) =>
    Number(await page.getByTestId(`severity-tile-${severity}`).getAttribute('data-count'))
  expect(await count('high')).toBeGreaterThanOrEqual(2)
  expect(await count('low')).toBeGreaterThanOrEqual(1)
  await expect(page.getByTestId('category-breakdown')).toContainText('Networking')
})

test('a problem explains itself and how to fix it', async ({ page }) => {
  await page.goto('/findings')
  await page.getByTestId('filter-search').fill('noendpoints-demo')
  const row = page.getByTestId('problem-row').and(page.locator('[data-check-id="svc.noendpoints"]'))
  await expect(row).toHaveCount(1)
  await expect(row).toHaveAttribute('data-severity', 'high')
  await row.click()

  await expect(page).toHaveURL(/\/findings\/[a-f0-9]+/)
  await expect(page.getByTestId('finding-title')).toContainText('has nothing behind it')
  await expect(page.getByTestId('finding-detail')).toContainText('kubectl get pods -l')
  await expect(page.getByTestId('evidence-block')).toContainText('Selector')
  await expect(page.getByTestId('finding-docs-link')).toHaveAttribute(
    'href',
    /docs\/checks\.md#svcnoendpoints$/,
  )
})

test('workloads without resource settings form one problem', async ({ page }) => {
  await page.goto('/findings?q=workload.noresources')
  await expect(page.getByTestId('problem-row')).toHaveCount(1)
  await expect(page.getByTestId('finding-detail')).toContainText('noresources-demo')
})

test('a scan updates the page when it finishes', async ({ page }) => {
  await page.goto('/')
  const lastScan = page.getByTestId('last-scan-time')
  await expect(lastScan).not.toHaveAttribute('data-last-scan-iso', '')
  const before = (await lastScan.getAttribute('data-last-scan-iso')) ?? ''
  await page.getByTestId('scan-now-button').click()
  await expect(lastScan).not.toHaveAttribute('data-last-scan-iso', before, { timeout: 15_000 })
})
