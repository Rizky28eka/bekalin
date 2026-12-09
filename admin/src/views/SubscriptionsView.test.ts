import { mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { type Call, flush, mockFetch } from '../test/helpers'
import SubscriptionsView from './SubscriptionsView.vue'

afterEach(() => vi.unstubAllGlobals())

const sub = (over = {}) => ({
  id: 5, customer: 'Ani', plan: 'Sarapan Harian', weekdays: [1, 2, 3, 4, 5], weekdays_label: 'Senin sampai Jumat',
  quantity: 2, status: 'active', paused_until: null,
  term: 'open', term_label: 'fleksibel', term_end: null as string | null, auto_renew: true, discount_percent: 0, unit_price: 15000, ...over,
})

async function open(routes: Parameters<typeof mockFetch>[0], subs = [sub()]) {
  const mocks = mockFetch({ 'GET /subscriptions': { body: subs }, ...routes })
  const wrapper = mount(SubscriptionsView)
  await flush()
  return { wrapper, ...mocks }
}
const buttonByText = (w: ReturnType<typeof mount>, text: string) => w.findAll('button').find((b) => b.text() === text)!
const posts = (calls: Call[]) => calls.filter((c) => c.method !== 'GET')

it('menampilkan langganan dengan hari dan status', async () => {
  const { wrapper } = await open({})
  expect(wrapper.text()).toContain('Ani')
  expect(wrapper.text()).toContain('Senin sampai Jumat')
  expect(wrapper.text()).toContain('Aktif')
})

it('jeda tanpa batas butuh konfirmasi dulu', async () => {
  const { wrapper, calls } = await open({ 'POST /subscriptions/5/pause': { body: { cancelled: 3 } } })
  await buttonByText(wrapper, 'Jeda').trigger('click')
  expect(posts(calls)).toHaveLength(0)
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(posts(calls)[0].body).toEqual({ until: null })
  expect(wrapper.find('[role=status]').text()).toContain('3 pesanan dibatalkan')
})

it('jeda sampai tanggal mengirim tanggal itu', async () => {
  const { wrapper, calls } = await open({ 'POST /subscriptions/5/pause': { body: { cancelled: 1 } } })
  await buttonByText(wrapper, 'Jeda').trigger('click')
  await wrapper.find('[role=dialog] input[type=checkbox]').setValue(false)
  await wrapper.find('#until').setValue('2099-01-05')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(posts(calls)[0].body).toEqual({ until: '2099-01-05' })
})

it('tidak bisa mengonfirmasi jeda bertanggal tanpa memilih tanggal', async () => {
  const { wrapper } = await open({})
  await buttonByText(wrapper, 'Jeda').trigger('click')
  await wrapper.find('[role=dialog] input[type=checkbox]').setValue(false)
  expect(wrapper.find('[role=dialog]').text()).toContain('Pilih tanggal')
})

it('berhenti butuh konfirmasi dan tidak jalan bila dibatalkan', async () => {
  const { wrapper, calls } = await open({ 'POST /subscriptions/5/stop': { body: { cancelled: 2 } } })
  await buttonByText(wrapper, 'Berhenti').trigger('click')
  await wrapper.find('button[data-cancel]').trigger('click')
  expect(posts(calls)).toHaveLength(0)
  await buttonByText(wrapper, 'Berhenti').trigger('click')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(posts(calls)[0].path).toBe('/subscriptions/5/stop')
})

it('melanjutkan langganan yang dijeda cukup satu klik', async () => {
  const { wrapper, calls } = await open({ 'POST /subscriptions/5/resume': { body: sub() } }, [sub({ status: 'paused' })])
  await buttonByText(wrapper, 'Lanjutkan').trigger('click')
  await flush()
  expect(posts(calls)[0].path).toBe('/subscriptions/5/resume')
})

it('mengubah porsi dan hari mengirim hari terurut', async () => {
  const { wrapper, calls } = await open({ 'PATCH /subscriptions/5': { body: sub({ quantity: 4 }) } })
  await buttonByText(wrapper, 'Ubah').trigger('click')
  await wrapper.find('#qty').setValue(4)
  const boxes = wrapper.findAll('fieldset.days input')
  await boxes[5].setValue(true) // Sabtu
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(posts(calls)[0].body).toEqual({ quantity: 4, weekdays: [1, 2, 3, 4, 5, 6] })
})

it('menampilkan alasan dari server saat aksi ditolak', async () => {
  const { wrapper } = await open({ 'POST /subscriptions/5/stop': { status: 409, body: { detail: 'langganan sudah berhenti' } } })
  await buttonByText(wrapper, 'Berhenti').trigger('click')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(wrapper.find('[role=alert]').text()).toContain('sudah berhenti')
})

const weekly = { term: 'weekly', term_label: 'mingguan', term_end: '2026-12-17', discount_percent: 5, unit_price: 14250 }

it('menampilkan masa langganan, diskon, dan status perpanjangan', async () => {
  const { wrapper } = await open({}, [sub(), sub({ id: 6, customer: 'Budi', ...weekly })])
  const text = wrapper.text()
  expect(text).toContain('Fleksibel')
  expect(text).toContain('mingguan, hemat 5%')
  expect(text).toContain('diperpanjang otomatis')
})

it('mematikan perpanjangan otomatis hanya untuk langganan bermasa', async () => {
  const { wrapper, calls } = await open({ 'PATCH /subscriptions/6': { body: {} } }, [sub(), sub({ id: 6, customer: 'Budi', ...weekly })])
  expect(wrapper.findAll('button').filter((b) => b.text().includes('perpanjangan'))).toHaveLength(1)
  await buttonByText(wrapper, 'Matikan perpanjangan').trigger('click')
  await flush()
  expect(posts(calls)[0].body).toEqual({ auto_renew: false })
  expect(wrapper.find('[role=status]').text()).toContain('berakhir di akhir masa')
})
