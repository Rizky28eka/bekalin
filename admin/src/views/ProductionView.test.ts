import { mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { isoDate } from '../format'
import { session } from '../session'
import { type Call, flush, mockFetch } from '../test/helpers'
import ProductionView from './ProductionView.vue'

afterEach(() => vi.unstubAllGlobals())

const sheet = {
  date: '2099-01-02', closed: false,
  plans: [{ plan_id: 1, code: 'sarapan', name: 'Sarapan', committed: 10, walkup: 6, forecast: 16, low: 12, high: 18, margin_percent: 0, override: null, target: 16, produced: null, variants: [{ name: 'Standar', portions: 7 }, { name: 'Tanpa pedas', portions: 3 }], allergy_flags: [{ allergen: 'telur', portions: 2 }], allergy_conflicts: 1, contains: ['susu'] }],
  ingredients: [{ id: 1, name: 'Beras', unit: 'g', supplier: 'Pasar', stock: 50, needed: 1600, shortfall: 1550 }],
  shopping: [{ supplier: 'Pasar', items: [{ name: 'Beras', unit: 'g', quantity: 1550 }] }],
  shopping_text: 'Belanja untuk 2099-01-02:\n\nPasar\n- Beras: 1550 g',
}
const tomorrow = (() => { const d = new Date(); d.setDate(d.getDate() + 1); return isoDate(d) })()
const week = [{ date: '2099-01-02', closed: false, plans: [{ plan_id: 1, target: 16 }] }]
const writes = (calls: Call[]) => calls.filter((c) => c.method !== 'GET')

async function open(role: 'owner' | 'admin' | 'cook', routes: Parameters<typeof mockFetch>[0] = {}) {
  session.user = { id: 1, username: 'rina', role }
  const mocks = mockFetch({ 'GET /production': { body: sheet }, 'GET /forecast': { body: week }, ...routes })
  const wrapper = mount(ProductionView)
  await flush()
  return { wrapper, ...mocks }
}

it('menampilkan rincian perkiraan, kebutuhan bahan, dan daftar belanja', async () => {
  const { wrapper } = await open('owner')
  expect(wrapper.text()).toContain('Sarapan')
  expect(wrapper.text()).toContain('12–18')
  expect(wrapper.text()).toContain('1550 g')
  expect(wrapper.find('[data-shopping]').text()).toContain('Beras: 1550 g')
})

it('juru masak tidak memuat peramalan pekanan dan tidak bisa mengoreksi', async () => {
  const { wrapper, calls } = await open('cook')
  expect(calls.some((c) => c.path.startsWith('/forecast'))).toBe(false)
  expect(wrapper.text()).not.toContain('Koreksi')
  expect(wrapper.text()).not.toContain('Target masak 7 hari')
})

it('admin melihat peramalan tetapi tanpa tombol koreksi dan catat hasil', async () => {
  const { wrapper } = await open('admin')
  expect(wrapper.text()).toContain('Target masak 7 hari')
  expect(wrapper.text()).not.toContain('Koreksi')
  expect(wrapper.text()).not.toContain('Catat hasil')
})

it('pemilik mengoreksi angka dengan alasan', async () => {
  const { wrapper, calls } = await open('owner', { [`PUT /production/${tomorrow}/1/override`]: { body: sheet } })
  const button = wrapper.findAll('button').find((b) => b.text() === 'Koreksi')!
  await button.trigger('click')
  await wrapper.find('#portions').setValue(30)
  await wrapper.find('#reason').setValue('pesanan kantor')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(writes(calls)[0].body).toEqual({ portions: 30, reason: 'pesanan kantor' })
  expect(wrapper.find('[role=status]').text()).toContain('30 porsi')
})

it('menampilkan varian, penerima alergi, dan peringatan bentrok tanpa data pelanggan', async () => {
  const { wrapper } = await open('cook')
  const text = wrapper.text()
  expect(text).toContain('7 porsi Standar')
  expect(text).toContain('3 porsi Tanpa pedas')
  expect(text).toContain('Penerima alergi telur: 2 porsi')
  expect(text).toContain('Mengandung: susu')
  expect(wrapper.find('[role=alert]').text()).toContain('1 porsi dipesan pelanggan yang alergi')
})
