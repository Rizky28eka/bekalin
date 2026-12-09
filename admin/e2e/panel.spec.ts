import { expect, test } from '@playwright/test'
import { PASSWORD, login, loginAs, menu } from './helpers'

test.describe.configure({ mode: 'serial' })

test('kata sandi salah ditolak dengan pesan yang jelas', async ({ page }) => {
  await login(page, 'pemilik', 'salah-salah-salah')
  await expect(page.getByRole('alert')).toContainText('salah')
  await expect(page).toHaveURL(/masuk/)
})

test('pemilik masuk dan melihat dasbor serta semua menu usaha', async ({ page }) => {
  await loginAs(page, 'pemilik')
  await expect(page.getByRole('heading', { name: /Selamat datang, pemilik/ })).toBeVisible()
  for (const item of ['Pelanggan', 'Produksi', 'Laporan', 'Pembayaran', 'Voucher', 'Pengguna', 'Log audit']) {
    await expect(menu(page).getByText(item)).toBeVisible()
  }
})

test('admin tidak melihat menu pengguna dan log audit, dan dialihkan bila membukanya langsung', async ({ page }) => {
  await loginAs(page, 'kasir')
  await expect(menu(page).getByText('Pengguna')).toHaveCount(0)
  await expect(menu(page).getByText('Log audit')).toHaveCount(0)
  await page.goto('/pengguna')
  await expect(page).toHaveURL(/localhost:\d+\/$/)
})

test('pemilik mengisi saldo pelanggan lewat dialog konfirmasi', async ({ page }) => {
  await loginAs(page, 'pemilik')
  await page.goto('/pelanggan')
  await page.getByRole('row', { name: /Ani/ }).getByRole('link', { name: 'Detail' }).click()
  await expect(page.getByRole('heading', { name: 'Ani' })).toBeVisible()
  await page.getByLabel('Jumlah (Rp)').fill('25000')
  await page.getByLabel('Alasan atau bukti').fill('transfer uji e2e')
  await page.getByRole('button', { name: 'Lanjut' }).click()
  await expect(page.getByRole('dialog')).toContainText('Rp 25.000')
  await page.getByRole('button', { name: 'Tambah saldo' }).click()
  await expect(page.getByRole('status').first()).toContainText('Saldo bertambah Rp 25.000')
  await expect(page.getByText('Rp 110.000').first()).toBeVisible() // 100.000 awal - 15.000 tagihan + 25.000
})

test('pemilik mengoreksi perkiraan produksi besok dengan alasan, dan kebutuhan bahan ikut berubah', async ({ page }) => {
  await loginAs(page, 'pemilik')
  await page.goto('/produksi')
  await expect(page.getByRole('cell', { name: /Sarapan Harian/ }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Koreksi' }).first().click()
  await page.getByLabel('Jumlah porsi').fill('30')
  await page.getByLabel('Alasan').fill('pesanan kantor')
  await page.getByRole('button', { name: 'Simpan koreksi' }).click()
  await expect(page.getByRole('status')).toContainText('30 porsi')
  await expect(page.getByText('dikoreksi')).toBeVisible()
  await expect(page.getByText('3300 g').first()).toBeVisible() // 30 porsi x 100 g x 1,1
})

test('juru masak hanya melihat halaman dapur dan dialihkan dari data pelanggan', async ({ page }) => {
  await loginAs(page, 'juru')
  await expect(page).toHaveURL(/produksi/)
  await expect(menu(page).getByText('Pelanggan')).toHaveCount(0)
  await page.goto('/pelanggan')
  await expect(page).toHaveURL(/produksi/)
  await expect(page.locator('body')).not.toContainText('Ani')
})

test('kurir melihat rute, menandai terkirim, dan mencatat gagal dengan alasan', async ({ page }) => {
  await loginAs(page, 'kurir')
  await expect(page).toHaveURL(/rute/)
  await expect(menu(page).getByText('Pelanggan')).toHaveCount(0)
  await expect(page.getByRole('heading', { name: /06.00-08.00 · Selatan/ })).toBeVisible()
  await expect(page.getByText('0 dari 3 selesai')).toBeVisible()
  await page.getByRole('row', { name: /Ani/ }).getByRole('button', { name: 'Terkirim' }).click()
  await expect(page.getByText('1 dari 3 selesai')).toBeVisible()
  await page.getByRole('row', { name: /Budi/ }).getByRole('button', { name: 'Gagal' }).click()
  await page.getByLabel('Alasan').fill('rumah kosong')
  await page.getByRole('button', { name: 'Catat gagal' }).click()
  // aturan bawaan: gagal kirim membatalkan pesanan dan mengembalikan uang, jadi kotaknya hilang dari rute
  await expect(page.getByRole('row', { name: /Budi/ })).toHaveCount(0)
  await expect(page.getByText('1 dari 2 selesai')).toBeVisible()
})

test('laporan memuat pendapatan dari pesanan yang dikirim dan CSV bisa diunduh', async ({ page }) => {
  await loginAs(page, 'pemilik')
  await page.goto('/laporan')
  await expect(page.getByRole('heading', { name: 'Laporan' })).toBeVisible()
  await expect(page.getByText('Pendapatan').first()).toBeVisible()
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: 'Unduh CSV' }).click()])
  expect(download.suggestedFilename()).toMatch(/^laporan-.*\.csv$/)
})

test('keluar mengakhiri sesi', async ({ page }) => {
  await loginAs(page, 'pemilik')
  await page.getByRole('button', { name: 'Keluar' }).click()
  await expect(page).toHaveURL(/masuk/)
  await page.goto('/pelanggan')
  await expect(page).toHaveURL(/masuk/)
  expect(PASSWORD.length).toBeGreaterThan(10)
})
