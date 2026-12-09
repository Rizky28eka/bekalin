import { mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { session } from '../session'
import { type Call, flush, mockFetch } from '../test/helpers'
import IngredientsView from './IngredientsView.vue'

afterEach(() => vi.unstubAllGlobals())

const ingredients = [
  { id: 1, name: 'Beras', unit: 'g', supplier: 'Pasar', stock: 500, active: true, allergens: [] as string[] },
  { id: 2, name: 'Telur', unit: 'pcs', supplier: null, stock: 20, active: true, allergens: ['egg'] },
]
const recipes = [
  { plan_id: 7, code: 'sarapan', name: 'Sarapan', active: true, safety_margin_percent: 5, allergens: ['egg'], variants: [{ id: 3, name: 'Tanpa pedas', active: true }], lines: [{ ingredient_id: 1, name: 'Beras', unit: 'g', quantity: 100, waste_percent: 10 }] },
]
const writes = (calls: Call[]) => calls.filter((c) => c.method !== 'GET')

async function open(role: 'owner' | 'admin' | 'cook', routes: Parameters<typeof mockFetch>[0] = {}) {
  session.user = { id: 1, username: 'rina', role }
  const mocks = mockFetch({ 'GET /ingredients': { body: ingredients }, 'GET /recipes': { body: recipes }, 'GET /allergens': { body: [{ code: 'egg', label: 'telur' }, { code: 'milk', label: 'susu' }] }, ...routes })
  const wrapper = mount(IngredientsView)
  await flush()
  return { wrapper, ...mocks }
}

it('admin hanya membaca: tanpa formulir, tanpa hitung ulang, resep tidak bisa diubah', async () => {
  const { wrapper } = await open('admin')
  expect(wrapper.text()).toContain('Beras')
  expect(wrapper.find('form').exists()).toBe(false)
  expect(wrapper.text()).not.toContain('Hitung ulang')
  expect(wrapper.text()).toContain('Hanya pemilik')
})

it('juru masak menghitung ulang stok dengan alasan tetapi tidak mengubah resep', async () => {
  const { wrapper, calls } = await open('cook', { 'POST /ingredients/1/stock': { body: {} } })
  expect(wrapper.find('form').exists()).toBe(false)
  await wrapper.findAll('button').find((b) => b.text() === 'Hitung ulang')!.trigger('click')
  await wrapper.find('#cstock').setValue(800)
  await wrapper.find('#creason').setValue('belanja masuk')
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(writes(calls)[0].body).toEqual({ stock: 800, reason: 'belanja masuk' })
})

it('pemilik menyimpan resep dan margin aman', async () => {
  const { wrapper, calls } = await open('owner', { 'PUT /plans/7/recipe': { body: [] }, 'PATCH /plans/7': { body: {} } })
  await wrapper.find('input[aria-label="Takaran Beras"]').setValue(120)
  await wrapper.find('#margin').setValue(8)
  await wrapper.findAll('form')[1].trigger('submit')
  await flush()
  const [put, patch] = writes(calls)
  expect(put.body).toEqual({ lines: [{ ingredient_id: 1, quantity: 120, waste_percent: 10 }] })
  expect(patch.body).toEqual({ safety_margin_percent: 8 })
})

it('pemilik menambah bahan ke resep dari daftar yang belum dipakai', async () => {
  const { wrapper } = await open('owner')
  const pick = wrapper.find('#pick')
  expect(pick.text()).not.toContain('Beras')
  await pick.setValue(2)
  expect(wrapper.find('input[aria-label="Takaran Telur"]').exists()).toBe(true)
})

it('menampilkan alergen bahan dan varian paket, dan pemilik menyimpan alergen', async () => {
  const { wrapper, calls } = await open('owner', { 'PATCH /ingredients/1': { body: {} } })
  expect(wrapper.text()).toContain('telur')
  expect(wrapper.text()).toContain('Tanpa pedas')
  expect(wrapper.text()).toContain('Mengandung: telur')
  await wrapper.findAll('button').find((b) => b.text() === 'Alergen')!.trigger('click')
  await wrapper.findAll('[role=dialog] input[type=checkbox]')[1].setValue(true)
  await wrapper.find('button[data-confirm]').trigger('click')
  await flush()
  expect(writes(calls)[0].body).toEqual({ allergens: ['milk'] })
})

it('pemilik menambah varian, admin tidak punya formulirnya', async () => {
  const { wrapper, calls } = await open('owner', { 'POST /plans/7/variants': { body: {} } })
  await wrapper.find('#vname').setValue('Porsi besar')
  await wrapper.findAll('form')[2].trigger('submit')
  await flush()
  expect(writes(calls)[0].body).toEqual({ name: 'Porsi besar' })
  const admin = await open('admin')
  expect(admin.wrapper.find('#vname').exists()).toBe(false)
})
