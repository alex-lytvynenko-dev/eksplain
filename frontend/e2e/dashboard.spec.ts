import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'

const show = (page: Page, scene: string) => page.request.post(`/sim/${scene}`)
const title = (page: Page) => page.getByTestId('finding-title')
const PHONE = { width: 390, height: 844 }

test.beforeEach(async ({ page }) => {
  await show(page, 'faulty')
})

test('the overview puts the worst problem one click from its fix', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByTestId('health-score-value')).toHaveText('54')
  await expect(page.getByTestId('severity-tile-high')).toHaveAttribute('data-count', '3')
  await page.getByTestId('problem-row').first().click()
  await expect(title(page)).toHaveText('Node ip-10-0-1-1 is running out of disk')
  await expect(page.getByTestId('finding-detail')).toContainText('kubectl describe node')
})

test('a lit container on the map opens its problem', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: /checkout-api keeps crashing/ }).first().click()
  await expect(title(page)).toHaveText('checkout-api keeps crashing')
  await expect(page.getByTestId('evidence-block')).toContainText('password authentication failed')
})

test('filters and search narrow the list, and the address keeps them', async ({ page }) => {
  await page.goto('/findings')
  const rows = page.getByTestId('problem-row')
  await expect(rows).toHaveCount(8)
  await page.getByTestId('filter-severity-high').click()
  await expect(rows).toHaveCount(3)
  await page.getByTestId('filter-search').fill('invoice')
  await expect(rows).toHaveCount(1)
  await page.reload()
  await expect(rows).toHaveCount(1)
  await expect(title(page)).toHaveText('invoice-worker cannot download its image')
})

test('muting hides a problem and raises the score, and unmuting brings it back', async ({ page }) => {
  await page.goto('/findings?q=orders-db')
  await page.getByRole('button', { name: 'Mute this problem' }).click()
  await page.getByLabel('Reason (optional)').fill('planned work')
  await page.getByRole('button', { name: 'Mute', exact: true }).click()
  await expect(page.getByTestId('problem-row')).toHaveCount(0)
  await page.goto('/')
  await expect(page.getByTestId('health-score-value')).toHaveText('58')

  await page.goto('/findings?muted=1')
  await expect(page.getByTestId('muted-note')).toContainText('planned work')
  await page.getByRole('button', { name: 'Unmute' }).click()
  await expect(page.getByTestId('problem-row')).toHaveCount(0)
  await page.goto('/')
  await expect(page.getByTestId('health-score-value')).toHaveText('54')
})

test('commands can be copied without https', async ({ page }) => {
  await page.goto('/findings')
  await page.evaluate(() =>
    Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true }),
  )
  const copy = page.getByRole('button', { name: /^Copy command/ }).first()
  await copy.click()
  await expect(copy).toContainText('Copied')
})

test('the checks page says what ran and what was skipped', async ({ page }) => {
  await show(page, 'no-aws')
  await page.goto('/')
  await expect(page.getByTestId('degraded-notice')).toContainText('4 checks were skipped')
  await page.goto('/checks')
  await page.getByRole('button', { name: /^Not fully checked/ }).click()
  const row = page.locator('[data-check-id="eks.version"]')
  await expect(row).toContainText('Needs AWS, which did not answer')
  await expect(page.locator('tbody tr')).toHaveCount(5)
})

test('the history shows the score and what changed', async ({ page }) => {
  await page.goto('/history')
  const chart = page.getByRole('group', { name: /Health score over time/ })
  await chart.focus()
  await page.keyboard.press('ArrowLeft')
  await expect(chart.getByRole('status')).toContainText('new')
  await expect(page.getByTestId('history-not-kept')).toBeVisible()
  await expect(page.getByText('3 workloads have no CPU or memory settings')).toBeVisible()
})

test('alerts can be tested from the history page', async ({ page }) => {
  const status = {
    configured: true,
    min_severity: 'high',
    delay_seconds: 60,
    last_sent_at: null as string | null,
    last_error: null,
  }
  await page.route('**/api/alerts', (route) => route.fulfill({ json: status }))
  await page.route('**/api/alerts/test', (route) =>
    route.fulfill({ json: { ...status, last_sent_at: new Date().toISOString() } }),
  )
  await page.goto('/history')
  const alerts = page.getByTestId('alerts')
  await expect(alerts).toContainText('Nothing has been sent yet')
  await alerts.getByRole('button', { name: 'Send a test' }).click()
  await expect(alerts).toContainText('Last message: just now')
})

test('scans with skipped checks are marked in the history', async ({ page }) => {
  await page.route('**/api/history*', async (route) => {
    const response = await route.fetch()
    const history = await response.json()
    history.points.at(-1).aws_skipped = true
    await route.fulfill({ json: history })
  })
  await page.goto('/history')
  const chart = page.getByRole('group', { name: /Health score over time/ })
  await chart.focus()
  await page.keyboard.press('ArrowRight')
  await expect(chart.getByRole('status')).toContainText('its checks were skipped')
  await expect(page.getByTestId('score-history')).toContainText('the score may be too high')
})

test('an unreadable cluster never looks healthy', async ({ page }) => {
  await show(page, 'unreadable')
  for (const path of ['/', '/findings', '/checks']) {
    await page.goto(path)
    await expect(page.getByTestId('cluster-unreadable')).toBeVisible()
    await expect(page.getByTestId('health-score-value')).toHaveCount(0)
  }
})

test('a healthy cluster says what was checked', async ({ page }) => {
  await show(page, 'healthy')
  await page.goto('/')
  await expect(page.getByTestId('health-score-value')).toHaveText('100')
  await expect(page.getByTestId('all-clear')).toContainText('All 24 checks passed')
})

test('nothing is wider than a phone, in both themes', async ({ page }) => {
  await page.setViewportSize(PHONE)
  for (const path of ['/', '/findings', '/checks', '/history']) {
    await page.goto(path)
    await expect(page.locator('main .panel').first()).toBeVisible()
    await page.getByRole('button', { name: /theme$/ }).click()
    const extra = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    )
    expect(extra, path).toBeLessThanOrEqual(0)
  }
})

test('a phone shows the first problem before any scrolling', async ({ page }) => {
  await page.setViewportSize(PHONE)
  await page.goto('/')
  await expect(page.getByTestId('problem-row').first()).toBeInViewport({ ratio: 1 })
  await expect(page.getByRole('link', { name: /checkout-api keeps crashing/ }).first()).toBeVisible()
})

test('on a phone a problem opens on its own screen and leads back', async ({ page }) => {
  await page.setViewportSize(PHONE)
  await page.goto('/findings')
  await expect(title(page)).toBeHidden()
  await page.getByTestId('problem-row').last().click()
  await expect(title(page)).toBeInViewport()
  await expect(page.getByTestId('problem-row').first()).toBeHidden()
  await page.getByRole('link', { name: 'Back to problems' }).click()
  await expect(page.getByTestId('problem-row').first()).toBeVisible()
})

test('the page loads nothing from outside', async ({ page }) => {
  const outside: string[] = []
  page.on('request', (r) => {
    if (!/^(http:\/\/127\.0\.0\.1:8123|data:|blob:)/.test(r.url())) outside.push(r.url())
  })
  await page.goto('/')
  await expect(page.getByTestId('health-score-value')).toBeVisible()
  expect(outside).toEqual([])
})

test('alerts name problems in the words of the screens', async ({ page, request }) => {
  for (const scene of ['faulty', 'large']) {
    await request.post(`/sim/${scene}`)
    const titles = (await (await request.post('/sim/titles')).json()) as string[]
    await page.goto('/findings')
    await expect(page.locator('.row-title')).toHaveCount(titles.length)
    expect((await page.locator('.row-title').allTextContents()).sort()).toEqual(titles.sort())
  }
  await request.post('/sim/faulty')
})
