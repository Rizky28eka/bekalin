import { mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { type Call, flush, mockFetch } from '../test/helpers'
import PaymentsView from './PaymentsView.vue'

afterEach(() => vi.unstubAllGlobals())

const queued = { id: 4, reference: 'unmatched-e1', provider_ref: 'e1', amount: 25000, status: 'unmatched', customer_id: null, customer: null, note: 'kode referensi tidak dikenal', paid_at: '2026-12-10T03:00:00Z', created_at: '2026-12-10T03:00:00Z' }
const writes = (calls: Call[]) => calls.filter((c) => c.method !== 'GET')

async function open(routes: Parameters<typeof mockFetch>[0] = {}) {
  const mocks = mockFetch({ 'GET /payments': { body: [queued] }, ...routes })
  const wrapper = mount(PaymentsView)
  await flush()
  return { wrapper, ...mocks }
}

it('menampilkan antrean yang belum cocok dengan catatannya', async () => {
  const { wrapper } = await open()
  expect(wrapper.text()).toContain('Rp 25.000')
  expect(wrapper.text()).toContain('kode referensi tidak dikenal')
})

it('mencocokkan ke pelanggan yang dicari lalu dipilih', async () => {
  const { wrapper, calls } = await open({
    'GET /customers': { body: [{ id: 9, name: 'Ani', phone: '6281' }] },
    'POST /payments/4/assign': { body: {} },
  })
  await wrapper.findAll('button').find((b) => b.text() === 'Cocokkan')!.trigger('click')
  await wrapper.find('#q').setValue('ani')
  await flush()
  await wrapper.find('.pick button').trigger('click')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(writes(calls)[0].body).toEqual({ customer_id: 9 })
  expect(wrapper.find('[role=status]').text()).toContain('Ani')
})

it('menutup pembayaran harus dengan alasan', async () => {
  const { wrapper, calls } = await open({ 'POST /payments/4/dismiss': { body: {} } })
  await wrapper.findAll('button').find((b) => b.text() === 'Tutup')!.trigger('click')
  await wrapper.find('#note').setValue('dikembalikan')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(writes(calls)[0].body).toEqual({ note: 'dikembalikan' })
})
