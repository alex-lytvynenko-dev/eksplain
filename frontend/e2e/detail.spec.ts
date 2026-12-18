import { expect, test } from '@playwright/test'

test('finding detail page shows remediation text', async ({ page }) => {
  await page.goto('/findings')
  await page.getByTestId('filter-check-id').fill('svc.noendpoints')

  const row = page.getByTestId('finding-row').first()
  await expect(row).toBeVisible()
  await row.getByRole('link').click()

  await expect(page).toHaveURL(/\/findings\/[a-f0-9]+/)
  await expect(page.getByTestId('finding-title')).toHaveText('Service has no ready endpoints')
  await expect(page.getByTestId('evidence-block')).toContainText('selector')
  await expect(page.getByTestId('finding-remediation')).toContainText('matching labels')
  await expect(page.getByTestId('finding-docs-link')).toContainText('docs/checks.md#svcnoendpoints')
})
