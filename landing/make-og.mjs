// Membuat og.png dari og-source.html (butuh Google Chrome dan @playwright/test dari folder admin).
import { chromium } from '../admin/node_modules/@playwright/test/index.mjs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const browser = await chromium.launch({ channel: 'chrome' })
const page = await browser.newPage({ viewport: { width: 1200, height: 630 } })
await page.goto('file://' + join(here, 'og-source.html'))
await page.screenshot({ path: join(here, 'og.png') })
await browser.close()
