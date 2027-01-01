// Takes the README's screenshots and records its clip, from the made-up cluster.
// Build first and serve it (see docs/dashboard.md), then: npm run readme-images
// Needs ffmpeg. CHROMIUM_PATH picks a browser other than Playwright's own.
import { execFileSync } from 'node:child_process'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { chromium } from '@playwright/test'

const url = process.env.URL ?? 'http://127.0.0.1:8000'
const images = join(import.meta.dirname, '../../docs/images')
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH })

async function open(path, options) {
  const page = await browser.newPage({ colorScheme: 'dark', ...options })
  // The made-up cluster keeps its history in memory; an installed one normally does not.
  await page.route('**/api/health', async (route) => {
    const response = await route.fetch()
    await route.fulfill({ json: { ...(await response.json()), history_persistent: true } })
  })
  await page.goto(url + path)
  await page.waitForTimeout(800)
  return page
}

async function screenshot(path, name, options) {
  const page = await open(path, options)
  await page.screenshot({ path: join(images, name) })
  await page.close()
}

const wide = { viewport: { width: 1100, height: 900 } }
await screenshot('/findings?severity=high', 'problem.png', wide)
await screenshot('/checks', 'checks.png', wide)
await screenshot('/', 'phone.png', {
  viewport: { width: 390, height: 844 },
  deviceScaleFactor: 2,
})

// The clip: one picture per frame, with a drawn pointer, joined by ffmpeg.
const frames = mkdtempSync(join(tmpdir(), 'eksplain-clip-'))
const page = await open('/', { viewport: { width: 1360, height: 850 } })
const pointer = { x: 900, y: 660 }
let list = ''
let last = ''
let count = 0

async function frame(milliseconds) {
  await page.evaluate(({ x, y }) => {
    let element = document.getElementById('pointer')
    if (!element) {
      element = document.createElement('div')
      element.id = 'pointer'
      element.style.cssText = 'position:fixed;z-index:99;pointer-events:none'
      element.innerHTML =
        '<svg width="26" height="26" viewBox="0 0 24 24"><path d="M4 2V19L8.5 15L11.5 22L14.5 20.7L11.6 14H18Z" fill="#fff" stroke="#000" stroke-width="1.4"/></svg>'
      document.body.append(element)
    }
    element.style.left = `${x - 4}px`
    element.style.top = `${y - 2}px`
  }, pointer)
  last = join(frames, `${String(count++).padStart(3, '0')}.png`)
  await page.screenshot({ path: last })
  list += `file '${last}'\nduration ${milliseconds / 1000}\n`
}

async function moveTo(target) {
  const box = await target.boundingBox()
  const from = { ...pointer }
  const to = { x: box.x + Math.min(box.width / 2, 120), y: box.y + box.height / 2 }
  for (let step = 1; step <= 9; step++) {
    const part = step / 9
    const eased = part * part * (3 - 2 * part)
    pointer.x = from.x + (to.x - from.x) * eased
    pointer.y = from.y + (to.y - from.y) * eased
    await page.mouse.move(pointer.x, pointer.y)
    await frame(60)
  }
}

async function click() {
  await page.mouse.down()
  await page.mouse.up()
  await page.waitForTimeout(250)
}

await frame(2400)
await moveTo(page.getByRole('link', { name: /checkout-api keeps crashing/ }).first())
await frame(1300)
await click()
await frame(2800)
await moveTo(page.getByRole('button', { name: /^Copy command: kubectl logs/ }))
await click()
await frame(1300)
for (let i = 0; i < 8; i++) {
  await page.mouse.wheel(0, 45)
  await page.waitForTimeout(40)
  await frame(60)
}
await frame(2400)
await page.evaluate(() => scrollTo(0, 0))
await moveTo(page.getByRole('link', { name: /^Checks/ }))
await click()
await frame(2000)
await moveTo(page.getByRole('link', { name: 'History' }))
await click()
await frame(600)
await moveTo(page.getByRole('group', { name: /Health score/ }))
await frame(2200)
await browser.close()

const input = join(frames, 'list.txt')
writeFileSync(input, `${list}file '${last}'\n`)
const filter =
  'fps=16,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=none:diff_mode=rectangle'
const clip = ['-f', 'concat', '-safe', '0', '-i', input, '-vf', filter, join(images, 'demo.gif')]
execFileSync('ffmpeg', ['-v', 'error', '-y', ...clip], { stdio: 'inherit' })
rmSync(frames, { recursive: true })
