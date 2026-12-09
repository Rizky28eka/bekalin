import { mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { session } from '../session'
import { type Call, flush, mockFetch } from '../test/helpers'
import ClosuresView from './ClosuresView.vue'

afterEach(() => vi.unstubAllGlobals())

async function open(role: 'owner' | 'admin', routes: Parameters<typeof mockFetch>[0] = {}) {
  session.user = { id: 1, username: 'rina', role }
  const mocks = mockFetch({ 'GET /closures': { body: [{ date: '2026-12-25', reason: 'Natal', created_by: 'pemilik' }] }, ...routes })
  const wrapper = mount(ClosuresView)
  await flush()
  return { wrapper, ...mocks }
}
const writes = (calls: Call[]) => calls.filter((c) => c.method !== 'GET')

it('admin hanya melihat daftar, tanpa formulir dan tombol buka kembali', async () => {
  const { wrapper } = await open('admin')
  expect(wrapper.text()).toContain('Natal')
  expect(wrapper.find('form').exists()).toBe(false)
  expect(wrapper.text()).not.toContain('Buka kembali')
})

it('pemilik menutup hari dengan konfirmasi yang menjelaskan akibatnya', async () => {
  const { wrapper, calls } = await open('owner', { 'POST /closures': { body: { cancelled_orders: 4, refunded_total: 60000 } } })
  await wrapper.find('#date').setValue('2026-12-31')
  await wrapper.find('#reason').setValue('Libur tahun baru')
  await wrapper.find('form').trigger('submit')
  const dialog = wrapper.find('[role=dialog]')
  expect(dialog.text()).toContain('dikembalikan penuh')
  expect(dialog.text()).toContain('Libur tahun baru')
  expect(writes(calls)).toHaveLength(0)
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(writes(calls)[0].body).toEqual({ date: '2026-12-31', reason: 'Libur tahun baru' })
  expect(wrapper.find('[role=status]').text()).toContain('4 pesanan dibatalkan')
})

it('membuka kembali hari memakai DELETE setelah konfirmasi', async () => {
  const { wrapper, calls } = await open('owner', { 'DELETE /closures/2026-12-25': { body: { restored: 7 } } })
  await wrapper.findAll('button').find((b) => b.text() === 'Buka kembali')!.trigger('click')
  expect(writes(calls)).toHaveLength(0)
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(writes(calls)[0]).toMatchObject({ method: 'DELETE', path: '/closures/2026-12-25' })
  expect(wrapper.find('[role=status]').text()).toContain('7 pesanan langganan')
})

it('menampilkan galat dari server, mis. hari sudah ditutup', async () => {
  const { wrapper } = await open('owner', { 'POST /closures': { status: 409, body: { detail: 'hari itu sudah ditandai tutup' } } })
  await wrapper.find('#reason').setValue('Libur')
  await wrapper.find('form').trigger('submit')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(wrapper.find('[role=alert]').text()).toContain('sudah ditandai tutup')
})
