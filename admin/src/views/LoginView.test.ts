import { mount } from '@vue/test-utils'
import { createMemoryHistory } from 'vue-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { makeRouter } from '../router'
import { session } from '../session'
import { flush, mockFetch } from '../test/helpers'
import App from '../App.vue'

beforeEach(() => {
  session.user = null
  session.ready = false
})
afterEach(() => vi.unstubAllGlobals())

async function open() {
  const router = makeRouter(createMemoryHistory())
  await router.push('/masuk')
  const wrapper = mount(App, { global: { plugins: [router] } })
  await router.isReady()
  await flush()
  return { wrapper, router }
}

it('menampilkan pesan dari server saat sandi salah dan tetap di halaman masuk', async () => {
  mockFetch({
    'GET /auth/me': { status: 401, body: {} },
    'POST /auth/login': { status: 401, body: { detail: 'nama pengguna atau kata sandi salah' } },
  })
  const { wrapper, router } = await open()
  await wrapper.find('#username').setValue('rina')
  await wrapper.find('#password').setValue('salah-banget')
  await wrapper.find('form').trigger('submit')
  await flush()
  expect(wrapper.find('[role=alert]').text()).toContain('salah')
  expect(router.currentRoute.value.name).toBe('login')
})

it('masuk berhasil membawa ke dasbor', async () => {
  mockFetch({
    'GET /auth/me': { status: 401, body: {} },
    'POST /auth/login': { body: { id: 1, username: 'rina', role: 'owner' } },
    'GET /dashboard': { body: {
      customers: 0, subscriptions_active: 0, subscriptions_paused: 0, total_balance: 0, revenue_total: 0, handed_over: 0, next_cutoff: '2026-12-09T18:00:00+07:00',
      next_cutoff_delivery_date: '2026-12-10',
      orders_tomorrow: { date: '2026-12-10', placed: 0, confirmed: 0, released: 0, skipped: 0, portions: 0 },
      portions_next_7_days: [],
    } },
  })
  const { wrapper, router } = await open()
  await wrapper.find('#username').setValue('rina')
  await wrapper.find('#password').setValue('kata-sandi-panjang')
  await wrapper.find('form').trigger('submit')
  // Halaman dimuat malas (dynamic import), jadi tunggu sampai rute benar-benar berpindah.
  await vi.waitFor(() => expect(router.currentRoute.value.name).toBe('dashboard'))
  await vi.waitFor(() => expect(wrapper.text()).toContain('Selamat datang, rina'))
})
