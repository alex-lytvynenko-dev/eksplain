import { expect, test } from '@playwright/test'

test('scan now triggers a visible update via SSE', async ({ page }) => {
  await page.goto('/')

  const lastScan = page.getByTestId('last-scan-time')
  await expect(lastScan).toBeVisible()
  const before = await lastScan.getAttribute('data-last-scan-iso')

  await page.getByTestId('scan-now-button').click()

  // The push comes from the SSE scan_finished/finding_update events (useSSE.ts)
  // invalidating the cluster query, not from polling — assert the underlying
  // timestamp actually changed rather than relying on the (often sub-second,
  // easy-to-miss) "Scanning…" label.
  await expect
    .poll(async () => lastScan.getAttribute('data-last-scan-iso'), { timeout: 15_000 })
    .not.toBe(before)
})
