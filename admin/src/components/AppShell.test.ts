import { mount } from '@vue/test-utils'
import { createMemoryHistory } from 'vue-router'
import { afterEach, expect, it, vi } from 'vitest'
import { makeRouter } from '../router'
import { session } from '../session'
import { flush, mockFetch } from '../test/helpers'
import App from '../App.vue'

afterEach(() => vi.unstubAllGlobals())

async function shellFor(role: string) {
  session.user = { id: 1, username: 'rina', role: role as 'owner' }
  session.ready = true
  mockFetch({ 'GET /customers': { body: [] } })
  const router = makeRouter(createMemoryHistory())
  await router.push('/pelanggan')
  const wrapper = mount(App, { global: { plugins: [router] } })
  await router.isReady()
  await flush()
  return wrapper
}

it('pemilik melihat Log audit di menu', async () => {
  expect((await shellFor('owner')).find('nav').text()).toContain('Log audit')
})

it('admin tidak melihat Log audit di menu', async () => {
  const wrapper = await shellFor('admin')
  expect(wrapper.find('nav').text()).not.toContain('Log audit')
  expect(wrapper.find('nav').text()).toContain('Pelanggan')
})

it('juru masak hanya melihat menu dapur', async () => {
  mockFetch({ 'GET /production': { body: { date: '2026-01-01', closed: false, plans: [], ingredients: [], shopping: [], shopping_text: '' } } })
  session.user = { id: 1, username: 'juru', role: 'cook' }
  session.ready = true
  const router = makeRouter(createMemoryHistory())
  await router.push('/produksi')
  const wrapper = mount(App, { global: { plugins: [router] } })
  await router.isReady()
  await flush()
  const menu = wrapper.find('nav').text()
  expect(menu).toContain('Produksi')
  expect(menu).toContain('Bahan dan resep')
  expect(menu).not.toContain('Pelanggan')
  expect(menu).not.toContain('Paket')
})

it('kurir hanya melihat menu rute', async () => {
  mockFetch({ 'GET /route': { body: { date: '2026-01-01', groups: [], total: 0, done: 0, failed: 0 } } })
  session.user = { id: 1, username: 'kurir', role: 'courier' }
  session.ready = true
  const router = makeRouter(createMemoryHistory())
  await router.push('/rute')
  const wrapper = mount(App, { global: { plugins: [router] } })
  await router.isReady()
  await flush()
  const menu = wrapper.find('nav').text()
  expect(menu).toContain('Rute kirim')
  for (const hidden of ['Pelanggan', 'Produksi', 'Laporan', 'Pembayaran', 'Pengguna']) expect(menu).not.toContain(hidden)
})
