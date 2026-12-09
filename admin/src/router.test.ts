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
  it('admin dialihkan dari halaman pengguna ke dasbor', async () => {
    mockFetch({ 'GET /auth/me': user('admin') })
    expect(await go('/pengguna')).toBe('dashboard')
  })
  it('admin dialihkan dari log audit ke dasbor', async () => {
    mockFetch({ 'GET /auth/me': user('admin') })
    expect(await go('/audit')).toBe('dashboard')
  })
  it('juru masak diarahkan dari data pelanggan ke halaman produksi', async () => {
    mockFetch({ 'GET /auth/me': user('cook') })
    expect(await go('/pelanggan')).toBe('production')
  })
  it('juru masak boleh membuka halaman bahan', async () => {
    mockFetch({ 'GET /auth/me': user('cook') })
    expect(await go('/bahan')).toBe('ingredients')
  })
  it('kurir hanya boleh membuka rute dan dialihkan dari halaman lain', async () => {
    mockFetch({ 'GET /auth/me': user('courier') })
    expect(await go('/rute')).toBe('route')
    expect(await go('/produksi')).toBe('route')
    expect(await go('/pelanggan')).toBe('route')
  })
  it('juru masak tidak bisa membuka rute', async () => {
    mockFetch({ 'GET /auth/me': user('cook') })
    expect(await go('/rute')).toBe('production')
  })
  it('peran tak dikenal masuk ke halaman tanpa akses', async () => {
    mockFetch({ 'GET /auth/me': user('tamu') })
    expect(await go('/rute')).toBe('no-access')
  })
  it('admin boleh membuka halaman produksi', async () => {
    mockFetch({ 'GET /auth/me': user('admin') })
    expect(await go('/produksi')).toBe('production')
  })
  it('yang sudah masuk tidak perlu melihat halaman masuk lagi', async () => {
    mockFetch({ 'GET /auth/me': user('admin') })
    expect(await go('/masuk')).toBe('dashboard')
  })
})
