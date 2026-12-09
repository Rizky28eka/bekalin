import { mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { session } from '../session'
import { type Call, flush, mockFetch } from '../test/helpers'
import UsersView from './UsersView.vue'

afterEach(() => vi.unstubAllGlobals())

const users = [
  { id: 1, username: 'rina', role: 'owner', active: true, locked: false },
  { id: 2, username: 'juru', role: 'cook', active: true, locked: true },
]
const writes = (calls: Call[]) => calls.filter((c) => c.method !== 'GET')
const button = (w: ReturnType<typeof mount>, label: string) => w.findAll('button').find((b) => b.text() === label)!

async function open(routes: Parameters<typeof mockFetch>[0] = {}) {
  session.user = { id: 1, username: 'rina', role: 'owner' }
  const mocks = mockFetch({ 'GET /users': { body: users }, ...routes })
  const wrapper = mount(UsersView)
  await flush()
  return { wrapper, ...mocks }
}

it('akun sendiri tidak punya tombol ubah peran atau nonaktifkan', async () => {
  const { wrapper } = await open()
  const own = wrapper.findAll('tbody tr')[0]
  expect(own.text()).toContain('(Anda)')
  expect(own.text()).not.toContain('Ubah peran')
  expect(own.text()).not.toContain('Nonaktifkan')
  expect(own.text()).toContain('Setel sandi')
})

it('menandai akun terkunci dan membuka kuncinya', async () => {
  const { wrapper, calls } = await open({ 'POST /users/2/unlock': { body: {} } })
  expect(wrapper.text()).toContain('Terkunci')
  await button(wrapper, 'Buka kunci').trigger('click')
  await flush()
  expect(writes(calls)[0].path).toBe('/users/2/unlock')
})

it('membuat pengguna baru', async () => {
  const { wrapper, calls } = await open({ 'POST /users': { body: {} } })
  await wrapper.find('#uname').setValue('kasir.baru')
  await wrapper.find('#urole').setValue('admin')
  await wrapper.find('#upass').setValue('sandi-panjang-1')
  await wrapper.find('form').trigger('submit')
  await flush()
  expect(writes(calls)[0].body).toEqual({ username: 'kasir.baru', role: 'admin', password: 'sandi-panjang-1' })
  expect(wrapper.find('[role=status]').text()).toContain('kasir.baru')
})

it('menonaktifkan akun meminta konfirmasi lebih dulu', async () => {
  const { wrapper, calls } = await open({ 'PATCH /users/2': { body: {} } })
  await button(wrapper, 'Nonaktifkan').trigger('click')
  expect(writes(calls)).toHaveLength(0)
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(writes(calls)[0].body).toEqual({ active: false })
})

it('menyetel kata sandi dan menampilkan galat dari server', async () => {
  const { wrapper } = await open({ 'POST /users/2/password': { status: 422, body: { detail: 'kata sandi minimal 10 karakter' } } })
  await wrapper.findAll('tbody tr')[1].findAll('button').find((b) => b.text() === 'Setel sandi')!.trigger('click')
  await wrapper.find('#dpass').setValue('pendek')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(wrapper.find('[role=alert]').text()).toContain('minimal 10')
})
