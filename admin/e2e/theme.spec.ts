import { expect, test } from '@playwright/test'
import { loginAs } from './helpers'

const bg = (page: import('@playwright/test').Page) =>
  page.evaluate(() => getComputedStyle(document.body).backgroundColor)
const luminance = (rgb: string) => {
  const [r, g, b] = rgb.match(/\d+/g)!.map(Number)
  return (0.299 * r + 0.587 * g + 0.114 * b) / 255
}

test('tombol tema di halaman masuk berganti otomatis, terang, gelap dan diingat setelah dimuat ulang', async ({ page }) => {
  await page.goto('/masuk')
  const btn = page.getByRole('button', { name: /^Tema:/ })
  await expect(btn).toContainText('Otomatis')
  await btn.click()
  await expect(btn).toContainText('Terang')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  await btn.click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await expect(page.getByRole('button', { name: /^Tema:/ })).toContainText('Gelap')
  await page.getByRole('button', { name: /^Tema:/ }).click()
  await expect(page.locator('html')).not.toHaveAttribute('data-theme', /.+/)
})

test('otomatis mengikuti sistem, dan pilihan eksplisit mengalahkan sistem (dasbor)', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' })
  await loginAs(page, 'pemilik')
  await expect(page.getByRole('heading', { name: /Selamat datang/ })).toBeVisible()
  expect(luminance(await bg(page))).toBeLessThan(0.3) // sistem gelap, tema otomatis -> gelap

  await page.getByRole('button', { name: /^Tema:/ }).click() // otomatis -> terang
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  expect(luminance(await bg(page))).toBeGreaterThan(0.7) // terang walau sistem gelap

  await page.emulateMedia({ colorScheme: 'light' })
  await page.getByRole('button', { name: /^Tema:/ }).click() // terang -> gelap
  expect(luminance(await bg(page))).toBeLessThan(0.3) // gelap walau sistem terang
})
