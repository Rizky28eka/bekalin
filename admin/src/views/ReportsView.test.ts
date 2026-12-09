import { mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { flush, mockFetch } from '../test/helpers'
import ReportsView from './ReportsView.vue'

afterEach(() => vi.unstubAllGlobals())

const report = {
  from: '2026-12-01', to: '2026-12-02',
  summary: { promo_cost: 12000, revenue: 100000, portions_sold: 8, portions_produced: 10, waste: 2, waste_percent: 20 },
  daily: [{ date: '2026-12-01', orders: 2, portions_sold: 8, portions_produced: 10, waste: 2, revenue: 100000 }],
  plans: [{ plan: 'Sarapan', sold: 8, revenue: 100000, produced: 10, waste: 2 }],
  accuracy: { rows: [{ date: '2026-12-01', plan: 'Sarapan', target: 10, actual: 8, error: 2 }], count: 1, mean_abs_error: 2, bias: 2, mean_abs_percent: 25 },
  customers: { active: 3, new: 1, active_subscriptions: 2, stopped_subscriptions: 0 },
  receivables: { held_orders: 1, held_total: 15000 },
}

it('menampilkan ringkasan, sisa masakan, dan akurasi dengan bahasa yang jelas', async () => {
  const { calls } = mockFetch({ 'GET /reports': { body: report } })
  const wrapper = mount(ReportsView)
  await flush()
  const text = wrapper.text()
  expect(text).toContain('Rp 100.000')
  expect(text).toContain('20%')
  expect(text).toContain('2 dari 10 porsi dimasak')
  expect(text).toContain('Rp 15.000')
  expect(text).toContain('biaya promo Rp 12.000')
  expect(text).toContain('dimasak 2 porsi lebih banyak')
  expect(calls[0].path).toMatch(/^\/reports\?from=\d{4}-\d\d-\d\d&to=\d{4}-\d\d-\d\d$/)
})

it('tautan CSV memakai rentang yang dipilih', async () => {
  mockFetch({ 'GET /reports': { body: report } })
  const wrapper = mount(ReportsView)
  await flush()
  await wrapper.find('#from').setValue('2026-12-01')
  await wrapper.find('#to').setValue('2026-12-02')
  expect(wrapper.find('a[download]').attributes('href')).toBe('/api/reports.csv?from=2026-12-01&to=2026-12-02')
})

it('tanpa data akurasi memberi petunjuk mencatat hasil masak', async () => {
  mockFetch({ 'GET /reports': { body: { ...report, accuracy: { rows: [], count: 0, mean_abs_error: null, bias: null, mean_abs_percent: null }, summary: { ...report.summary, waste_percent: null } } } })
  const wrapper = mount(ReportsView)
  await flush()
  expect(wrapper.text()).toContain('Catat hasil masak')
})
