import { mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, expect, it, vi } from 'vitest'
import { flush, mockFetch } from '../test/helpers'
import OrdersView from './OrdersView.vue'

afterEach(() => vi.unstubAllGlobals())

async function open(routes: Parameters<typeof mockFetch>[0]) {
  const mocks = mockFetch({ 'GET /orders': { body: [] }, ...routes })
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { template: '<i/>' } }] })
  await router.push('/')
  const wrapper = mount(OrdersView, { global: { plugins: [router] } })
  await flush()
  return { wrapper, ...mocks }
}

it('batas jam butuh konfirmasi dan tidak jalan tanpanya', async () => {
  const { wrapper, calls } = await open({ 'POST /orders/cutoff/2099-01-01': { body: { results: [] } } })
  await wrapper.find('.toolbar .btn').trigger('click')
  expect(wrapper.find('[role=dialog]').exists()).toBe(true)
  expect(calls.some((c) => c.method === 'POST')).toBe(false)
})

it('menampilkan alasan dari server bila batas jam belum tiba', async () => {
  const { wrapper } = await open({ 'POST /orders/cutoff/2099-01-01': { status: 409, body: { detail: 'batas jam untuk 2099-01-01 belum tiba' } } })
  await wrapper.find('#date').setValue('2099-01-01')
  await flush()
  await wrapper.find('.toolbar .btn').trigger('click')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(wrapper.find('[role=alert]').text()).toContain('belum tiba')
})

it('merangkum hasil penagihan', async () => {
  const { wrapper } = await open({
    'POST /orders/cutoff/2099-01-01': { body: { results: [{ order_id: 1, outcome: 'confirmed' }, { order_id: 2, outcome: 'released' }] } },
  })
  await wrapper.find('#date').setValue('2099-01-01')
  await flush()
  await wrapper.find('.toolbar .btn').trigger('click')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(wrapper.find('[role=status]').text()).toContain('1 pesanan ditagih, 1 dilepas')
})
