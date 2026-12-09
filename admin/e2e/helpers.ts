import { expect, type Page } from '@playwright/test'

export const PASSWORD = 'e2e-sandi-uji-1'

export async function login(page: Page, username: string, password = PASSWORD) {
  await page.goto('/masuk')
  await page.getByLabel('Nama pengguna').fill(username)
  await page.getByLabel('Kata sandi').fill(password)
  await page.getByRole('button', { name: 'Masuk' }).click()
}

export async function loginAs(page: Page, username: string) {
  await login(page, username)
  await expect(page.getByRole('button', { name: 'Keluar' })).toBeVisible()
}

export const menu = (page: Page) => page.getByRole('navigation')
