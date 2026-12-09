import { mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { session } from '../session'
import { type Call, flush, mockFetch } from '../test/helpers'
import VouchersView from './VouchersView.vue'

afterEach(() => vi.unstubAllGlobals())

const voucher = { id: 1, code: 'HEMAT10', kind: 'fixed', value: 10000, max_bonus: null, min_topup: 50000, valid_from: null, valid_until: '2026-12-31', usage_cap: 5, active: true, used: 2, bonus_total: 20000 }
const referral = { referrer: 'Ani', referred: 'Budi', created_at: '2026-12-10T03:00:00Z', rewarded: false, reward: null }
const writes = (calls: Call[]) => calls.filter((c) => c.method !== 'GET')

async function open(role: 'owner' | 'admin', routes: Parameters<typeof mockFetch>[0] = {}) {
  session.user = { id: 1, username: 'rina', role }
  const mocks = mockFetch({ 'GET /vouchers': { body: [voucher] }, 'GET /referrals': { body: [referral] }, ...routes })
  const wrapper = mount(VouchersView)
  await flush()
  return { wrapper, ...mocks }
}

it('menampilkan voucher dengan pemakaian dan biaya, serta referral yang menunggu', async () => {
  const { wrapper } = await open('admin')
  const text = wrapper.text()
  expect(text).toContain('HEMAT10')
  expect(text).toContain('Bonus Rp 10.000')
  expect(text).toContain('2 / 5')
  expect(text).toContain('Rp 20.000')
  expect(text).toContain('Menunggu kiriman pertama')
})

it('admin hanya membaca', async () => {
  const { wrapper } = await open('admin')
  expect(wrapper.find('form').exists()).toBe(false)
  expect(wrapper.text()).not.toContain('Nonaktifkan')
})

it('pemilik membuat voucher persen dengan batas bonus', async () => {
  const { wrapper, calls } = await open('owner', { 'POST /vouchers': { body: {} } })
  await wrapper.find('#vcode').setValue('promo20')
  await wrapper.find('#vkind').setValue('percent')
  await wrapper.find('#vvalue').setValue(20)
  await wrapper.find('#vmax').setValue(15000)
  await wrapper.find('#vmin').setValue(50000)
  await wrapper.find('form').trigger('submit')
  await flush()
  expect(writes(calls)[0].body).toMatchObject({ code: 'promo20', kind: 'percent', value: 20, max_bonus: 15000, min_topup: 50000, usage_cap: null })
  expect(wrapper.find('[role=status]').text()).toContain('PROMO20')
})

it('pemilik menonaktifkan voucher', async () => {
  const { wrapper, calls } = await open('owner', { 'PATCH /vouchers/1': { body: {} } })
  await wrapper.findAll('button').find((b) => b.text() === 'Nonaktifkan')!.trigger('click')
  await flush()
  expect(writes(calls)[0].body).toEqual({ active: false })
})
