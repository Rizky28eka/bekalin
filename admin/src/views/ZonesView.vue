<script setup lang="ts">
import { reactive, ref } from 'vue'
import { ApiError, api } from '../api'
import { useLoad } from '../useLoad'

interface Zone { id: number; name: string; active: boolean }
interface Slot { id: number; label: string; sort_order: number; active: boolean }

const zones = useLoad(() => api.get<Zone[]>('/zones'))
const slots = useLoad(() => api.get<Slot[]>('/slots'))
const problem = ref('')
const zoneName = ref('')
const slot = reactive({ label: '', sort_order: 1 })
const fail = (e: unknown, fallback: string) => (problem.value = e instanceof ApiError ? e.message : fallback)

async function addZone() {
  problem.value = ''
  try {
    await api.post('/zones', { name: zoneName.value })
    zoneName.value = ''
    await zones.reload()
  } catch (e) { fail(e, 'Gagal menambah zona.') }
}
async function addSlot() {
  problem.value = ''
  try {
    await api.post('/slots', { label: slot.label, sort_order: slot.sort_order })
    slot.label = ''
    await slots.reload()
  } catch (e) { fail(e, 'Gagal menambah jadwal.') }
}
async function toggle(kind: 'zones' | 'slots', item: Zone | Slot) {
  problem.value = ''
  try {
    await api.patch(`/${kind}/${item.id}`, { active: !item.active })
    await (kind === 'zones' ? zones : slots).reload()
  } catch (e) { fail(e, 'Gagal menyimpan.') }
}
</script>

<template>
  <header class="page-head"><div><h1>Zona dan jadwal kirim</h1><p class="muted">Pelanggan ditempatkan ke zona dan jadwal di halaman detailnya. Rute dikelompokkan menurut keduanya.</p></div></header>
  <p v-if="zones.error.value || slots.error.value || problem" class="error" role="alert">{{ zones.error.value || slots.error.value || problem }}</p>
  <div class="grid-2">
    <section class="card table-card">
      <h2>Zona</h2>
      <table>
        <tbody>
          <tr v-for="z in zones.data.value ?? []" :key="z.id">
            <td>{{ z.name }}</td><td><span class="pill" :class="z.active ? 's-confirmed' : 's-skipped'">{{ z.active ? 'Aktif' : 'Nonaktif' }}</span></td>
            <td class="actions"><button type="button" class="btn ghost" @click="toggle('zones', z)">{{ z.active ? 'Nonaktifkan' : 'Aktifkan' }}</button></td>
          </tr>
          <tr v-if="!zones.loading.value && !(zones.data.value ?? []).length"><td class="empty">Belum ada zona.</td></tr>
        </tbody>
      </table>
      <form class="inline-form" @submit.prevent="addZone">
        <div><label for="zname">Zona baru</label><input id="zname" v-model="zoneName" required maxlength="60" placeholder="mis. Kelurahan Sukamaju" /></div>
        <button class="btn" type="submit">Tambah</button>
      </form>
    </section>
    <section class="card table-card">
      <h2>Jadwal kirim</h2>
      <table>
        <tbody>
          <tr v-for="s in slots.data.value ?? []" :key="s.id">
            <td>{{ s.label }}</td><td><span class="pill" :class="s.active ? 's-confirmed' : 's-skipped'">{{ s.active ? 'Aktif' : 'Nonaktif' }}</span></td>
            <td class="actions"><button type="button" class="btn ghost" @click="toggle('slots', s)">{{ s.active ? 'Nonaktifkan' : 'Aktifkan' }}</button></td>
          </tr>
          <tr v-if="!slots.loading.value && !(slots.data.value ?? []).length"><td class="empty">Belum ada jadwal.</td></tr>
        </tbody>
      </table>
      <form class="inline-form" @submit.prevent="addSlot">
        <div><label for="slabel">Jadwal baru</label><input id="slabel" v-model="slot.label" required maxlength="40" placeholder="mis. 06.00-08.00" /></div>
        <div><label for="sorder">Urutan</label><input id="sorder" v-model.number="slot.sort_order" type="number" min="0" step="1" /></div>
        <button class="btn" type="submit">Tambah</button>
      </form>
    </section>
  </div>
</template>
