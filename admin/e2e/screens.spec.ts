import { mkdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { test, type Page } from '@playwright/test'
import { PASSWORD } from './helpers'

// Pembuat tangkapan layar untuk mockup. Tidak ikut tes biasa: jalankan dengan SCREENSHOTS=1.
// Hasil di docs/screenshots/{terang,gelap}/ dan docs/screenshots/ponsel-*/. Data berasal dari penyiap e2e (data uji).
test.skip(!process.env.SCREENSHOTS, 'hanya dijalankan dengan SCREENSHOTS=1')
test.describe.configure({ mode: 'serial', timeout: 180_000 })

const OUT = resolve(dirname(fileURLToPath(import.meta.url)), '../../docs/screenshots')
const PANEL: [string, string][] = [
  ['01-dasbor', '/'], ['02-pelanggan', '/pelanggan'], ['03-pesanan', '/pesanan'], ['04-langganan', '/langganan'],
  ['05-produksi', '/produksi'], ['06-bahan-resep', '/bahan'], ['07-rute-kirim', '/rute'], ['08-laporan', '/laporan'],
  ['09-pembayaran', '/pembayaran'], ['10-voucher', '/voucher'], ['11-zona-jadwal', '/zona'], ['12-pengguna', '/pengguna'],
  ['13-paket', '/paket'],
]
const settle = async (page: Page) => {
  await page.waitForLoadState('networkidle')
  await page.waitForTimeout(500)
}

for (const scheme of ['light', 'dark'] as const) {
  const dir = scheme === 'light' ? 'terang' : 'gelap'

  test(`desktop ${dir}`, async ({ browser }) => {
    mkdirSync(`${OUT}/${dir}`, { recursive: true })
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2, colorScheme: scheme, locale: 'id-ID', timezoneId: 'Asia/Jakarta' })
    const page = await ctx.newPage()
    await page.goto('/masuk'); await settle(page)
    await page.screenshot({ path: `${OUT}/${dir}/00-masuk.png` })
    await page.getByLabel('Nama pengguna').fill('pemilik')
    await page.getByLabel('Kata sandi').fill(PASSWORD)
    await page.getByRole('button', { name: 'Masuk' }).click()
    await page.getByRole('button', { name: 'Keluar' }).waitFor()
    for (const [name, path] of PANEL) {
      await page.goto(path); await settle(page)
      await page.screenshot({ path: `${OUT}/${dir}/${name}.png` })
    }
    await page.goto('/pelanggan'); await settle(page)
    await page.getByRole('link', { name: 'Detail' }).first().click(); await settle(page)
    await page.screenshot({ path: `${OUT}/${dir}/02b-detail-pelanggan.png` })
    await ctx.close()
  })

  test(`ponsel ${dir}`, async ({ browser }) => {
    mkdirSync(`${OUT}/ponsel-${dir}`, { recursive: true })
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, colorScheme: scheme, isMobile: true, hasTouch: true, locale: 'id-ID', timezoneId: 'Asia/Jakarta' })
    const page = await ctx.newPage()
    await page.goto('/masuk'); await settle(page)
    await page.screenshot({ path: `${OUT}/ponsel-${dir}/00-masuk.png` })
    await page.getByLabel('Nama pengguna').fill('pemilik')
    await page.getByLabel('Kata sandi').fill(PASSWORD)
    await page.getByRole('button', { name: 'Masuk' }).click()
    await page.getByRole('button', { name: 'Keluar' }).waitFor()
    for (const [name, path] of [['01-dasbor', '/'], ['05-produksi', '/produksi'], ['07-rute-kirim', '/rute'], ['08-laporan', '/laporan']]) {
      await page.goto(path); await settle(page)
      await page.screenshot({ path: `${OUT}/ponsel-${dir}/${name}.png` })
    }
    await ctx.close()
  })

  test(`landing ${dir}`, async ({ browser }) => {
    mkdirSync(`${OUT}/${dir}`, { recursive: true })
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, colorScheme: scheme, locale: 'id-ID' })
    const page = await ctx.newPage()
    await page.goto('https://bekalin.hellobolo.id/'); await settle(page)
    await page.screenshot({ path: `${OUT}/${dir}/landing-hero.png` })
    await page.screenshot({ path: `${OUT}/${dir}/landing-lengkap.png`, fullPage: true })
    await ctx.close()
  })
}
