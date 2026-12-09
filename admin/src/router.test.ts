import { createMemoryHistory } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { makeRouter } from './router'
import { session } from './session'
import { mockFetch } from './test/helpers'

const user = (role: string) => ({ status: 200, body: { id: 1, username: 'rina', role } })

beforeEach(() => {
  session.user = null
  session.ready = false
})
afterEach(() => vi.unstubAllGlobals())

async function go(path: string) {
  const router = makeRouter(createMemoryHistory())
  await router.push(path)
  await router.isReady()
  return router.currentRoute.value.name
}

describe('penjaga rute', () => {
  it('belum masuk diarahkan ke halaman masuk', async () => {
    mockFetch({ 'GET /auth/me': { status: 401, body: {} } })
    expect(await go('/pelanggan')).toBe('login')
  })
  it('pemilik boleh membuka log audit', async () => {
    mockFetch({ 'GET /auth/me': user('owner') })
    expect(await go('/audit')).toBe('audit')
  })
  it('admin dialihkan dari log audit ke dasbor', async () => {
    mockFetch({ 'GET /auth/me': user('admin') })
    expect(await go('/audit')).toBe('dashboard')
  })
  it('peran dapur belum punya akses panel', async () => {
    mockFetch({ 'GET /auth/me': user('cook') })
    expect(await go('/pelanggan')).toBe('no-access')
  })
  it('yang sudah masuk tidak perlu melihat halaman masuk lagi', async () => {
    mockFetch({ 'GET /auth/me': user('admin') })
    expect(await go('/masuk')).toBe('dashboard')
  })
})
