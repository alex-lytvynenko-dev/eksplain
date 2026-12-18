import { expect, test } from '@playwright/test'

test('findings table shows the applied scenarios filtered by check_id', async ({ page }) => {
  await page.goto('/findings')

  // Filter to svc.noendpoints and assert our scenario's Service shows up.
  await page.getByTestId('filter-check-id').fill('svc.noendpoints')
  const rows = page.getByTestId('finding-row')
  await expect(rows).toHaveCount(1)
  await expect(rows.first()).toContainText('noendpoints-demo')
  await expect(rows.first()).toContainText('eksplain-scenario-svc-noendpoints')
  await expect(rows.first().getByTestId('severity-badge')).toHaveAttribute('data-severity', 'high')

  // Filter to workload.noresources + the scenario's own namespace (there are two
  // findings for this check_id in this environment: our scenario's Deployment and
  // the cluster's pre-existing local-path-provisioner — namespace disambiguates).
  await page.getByTestId('filter-check-id').fill('workload.noresources')
  await page.getByTestId('filter-namespace').fill('eksplain-scenario-workload-noresources')
  await expect(rows).toHaveCount(1)
  await expect(rows.first()).toContainText('noresources-demo')
})

test('findings table filters by severity', async ({ page }) => {
  await page.goto('/findings')
  await page.getByTestId('filter-severity').selectOption('high')
  const rows = page.getByTestId('finding-row')
  await expect(rows.first()).toBeVisible()
  const count = await rows.count()
  for (let i = 0; i < count; i++) {
    await expect(rows.nth(i).getByTestId('severity-badge')).toHaveAttribute('data-severity', 'high')
  }
})
