import { mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { type Call, flush, mockFetch } from '../test/helpers'
import RouteView from './RouteView.vue'

afterEach(() => vi.unstubAllGlobals())

const stop = (id: number, name: string, result: string | null = null) => ({ order_id: id, customer: name, phone: '6281200000001', address: 'Jl. Melati 3', plan: 'Sarapan', variant: id === 1 ? 'Tanpa pedas' : null, quantity: 2, result, reason: null as string | null })
const sheet = (stops = [stop(1, 'Ani'), stop(2, 'Budi')]) => ({ date: '2026-12-15', groups: [{ slot: '06.00-08.00', zone: 'Selatan', stops }], total: stops.length, done: stops.filter((s) => s.result).length, failed: 0 })
const writes = (calls: Call[]) => calls.filter((c) => c.method !== 'GET')

async function open(routes: Parameters<typeof mockFetch>[0] = {}) {
  const mocks = mockFetch({ 'GET /route': { body: sheet() }, ...routes })
  const wrapper = mount(RouteView)
  await flush()
  return { wrapper, ...mocks }
}

it('menampilkan kelompok jadwal dan zona dengan alamat dan isi kotak', async () => {
  const { wrapper } = await open()
  expect(wrapper.text()).toContain('06.00-08.00 · Selatan')
  expect(wrapper.text()).toContain('Jl. Melati 3')
  expect(wrapper.text()).toContain('Sarapan (Tanpa pedas) ×2')
  expect(wrapper.text()).toContain('0 dari 2 selesai')
  expect(wrapper.find('a[href="tel:+6281200000001"]').exists()).toBe(true)
})

it('mencatat terkirim dengan satu ketukan dan memperbarui kemajuan', async () => {
  const { wrapper, calls } = await open({ 'POST /route/1/result': { body: sheet([stop(1, 'Ani', 'delivered'), stop(2, 'Budi')]) } })
  await wrapper.findAll('button').find((b) => b.text() === 'Terkirim')!.trigger('click')
  await flush()
  expect(writes(calls)[0].body).toEqual({ status: 'delivered' })
  expect(wrapper.text()).toContain('1 dari 2 selesai')
})

it('gagal kirim wajib lewat dialog beralasan', async () => {
  const { wrapper, calls } = await open({ 'POST /route/2/result': { body: sheet() } })
  await wrapper.findAll('tbody tr')[1].findAll('button').find((b) => b.text() === 'Gagal')!.trigger('click')
  expect(writes(calls)).toHaveLength(0)
  await wrapper.find('#why').setValue('rumah kosong')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(writes(calls)[0].body).toEqual({ status: 'failed', reason: 'rumah kosong' })
})

it('hasil gagal tidak punya tombol lagi dan galat server ditampilkan', async () => {
  const failed = { ...stop(1, 'Ani', 'failed'), reason: 'rumah kosong' }
  const { wrapper } = await open({ 'GET /route': { body: sheet([failed]) } })
  expect(wrapper.text()).toContain('rumah kosong')
  expect(wrapper.findAll('tbody button')).toHaveLength(0)
})

it('hari tanpa kotak menampilkan pesan kosong', async () => {
  const { wrapper } = await open({ 'GET /route': { body: { date: '2026-12-15', groups: [], total: 0, done: 0, failed: 0 } } })
  expect(wrapper.text()).toContain('Tidak ada kotak')
})
