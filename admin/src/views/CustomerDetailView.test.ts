import { mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flush, mockFetch } from '../test/helpers'
import CustomerDetailView from './CustomerDetailView.vue'

const detail = (balance: number) => ({
  id: 7, name: 'Ani', phone: '6281200000001', address: null, zone_id: null, slot_id: null, allergies: [] as string[], balance, opted_out_reminders: false, ledger: [], orders: [], subscriptions: [],
})

beforeEach(() => {
  if (!globalThis.crypto?.randomUUID) {
    let n = 0
    vi.stubGlobal('crypto', { randomUUID: () => `uuid-${++n}` })
  }
})
afterEach(() => vi.unstubAllGlobals())

async function open(routes: Parameters<typeof mockFetch>[0]) {
  const mocks = mockFetch({ 'GET /customers/7': { body: detail(10000) }, 'GET /allergens': { body: [{ code: 'egg', label: 'telur' }] }, 'GET /zones': { body: [] }, 'GET /slots': { body: [] }, ...routes })
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { template: '<i/>' } }, { path: '/pelanggan', name: 'customers', component: { template: '<i/>' } }] })
  const wrapper = mount(CustomerDetailView, { props: { id: '7' }, global: { plugins: [router] } })
  await flush()
  return { wrapper, ...mocks }
}

async function fill(wrapper: ReturnType<typeof mount>, amount: number | string, reason: string) {
  await wrapper.find('#amount').setValue(amount)
  await wrapper.find('#reason').setValue(reason)
  await wrapper.find('form').trigger('submit')
}

it('menolak isian yang belum lengkap tanpa menghubungi server', async () => {
  const { wrapper, calls } = await open({})
  await fill(wrapper, 5000, 'x')
  expect(wrapper.find('[role=alert]').exists()).toBe(true)
  expect(wrapper.find('[role=dialog]').exists()).toBe(false)
  expect(calls.filter((c) => c.method === 'POST')).toHaveLength(0)
})

it('meminta konfirmasi dulu dan baru mengirim setelah dikonfirmasi', async () => {
  const { wrapper, calls } = await open({ 'POST /customers/7/topups': { body: { transaction_id: 1, balance: 35000 } } })
  await fill(wrapper, 25000, 'transfer bank')
  expect(wrapper.find('[role=dialog]').text()).toContain('Rp 25.000')
  expect(wrapper.find('[role=dialog]').text()).toContain('Rp 35.000')
  expect(calls.filter((c) => c.method === 'POST')).toHaveLength(0)
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  const post = calls.find((c) => c.method === 'POST')!
  expect(post.body).toMatchObject({ amount: 25000, reason: 'transfer bank' })
  expect(String((post.body as { idempotency_key: string }).idempotency_key)).toMatch(/^panel-/)
})

it('memakai kunci idempotensi yang sama saat mencoba lagi setelah gagal jaringan', async () => {
  let attempt = 0
  const { wrapper, calls } = await open({
    'POST /customers/7/topups': () => (++attempt === 1 ? (Promise.reject(new TypeError('x')) as Promise<never> ) : { body: { transaction_id: 1, balance: 35000 } }),
  })
  await fill(wrapper, 25000, 'transfer bank')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(wrapper.find('[role=alert]').text()).toContain('terhubung')
  await wrapper.find('form').trigger('submit')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  const keys = calls.filter((c) => c.method === 'POST').map((c) => (c.body as { idempotency_key: string }).idempotency_key)
  expect(keys).toHaveLength(2)
  expect(keys[0]).toBe(keys[1])
})

it('membatalkan dialog tidak mengirim apa pun', async () => {
  const { wrapper, calls } = await open({})
  await fill(wrapper, 25000, 'transfer bank')
  await wrapper.find('button[data-cancel]').trigger('click')
  expect(wrapper.find('[role=dialog]').exists()).toBe(false)
  expect(calls.filter((c) => c.method === 'POST')).toHaveLength(0)
})
