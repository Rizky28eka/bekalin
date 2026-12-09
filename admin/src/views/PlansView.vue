<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ApiError, api } from '../api'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { MEAL_LABEL, rupiah } from '../format'
import { session } from '../session'
import { useLoad } from '../useLoad'

interface Plan { id: number; code: string; name: string; meal_type: string; daily_price: number; active: boolean; weekly_discount_percent: number; monthly_discount_percent: number }

const isOwner = computed(() => session.user?.role === 'owner')
const { data, loading, error, reload } = useLoad(() => api.get<Plan[]>('/plans'))
const problem = ref('')

const form = reactive({ code: '', name: '', meal_type: 'breakfast', daily_price: null as number | null })
async function create() {
  problem.value = ''
  try {
    await api.post('/plans', { ...form })
    Object.assign(form, { code: '', name: '', meal_type: 'breakfast', daily_price: null })
    await reload()
  } catch (e) {
    problem.value = e instanceof ApiError ? e.message : 'Gagal membuat paket.'
  }
}

const edit = ref<{ plan: Plan; price: number | null; active: boolean; weekly: number; monthly: number } | null>(null)
const busy = ref(false)
function startEdit(plan: Plan) {
  edit.value = { plan, price: plan.daily_price, active: plan.active, weekly: plan.weekly_discount_percent ?? 0, monthly: plan.monthly_discount_percent ?? 0 }
}
async function save() {
  if (!edit.value) return
  busy.value = true
  try {
    await api.patch(`/plans/${edit.value.plan.id}`, { daily_price: edit.value.price, active: edit.value.active, weekly_discount_percent: edit.value.weekly, monthly_discount_percent: edit.value.monthly })
    edit.value = null
    await reload()
  } catch (e) {
    problem.value = e instanceof ApiError ? e.message : 'Gagal menyimpan.'
    edit.value = null
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <header class="page-head"><div><h1>Paket</h1><p class="muted">Harga yang diubah berlaku untuk pesanan baru; pesanan lama tetap memakai harga saat dipesan.</p></div></header>
  <p v-if="error || problem" class="error" role="alert">{{ error || problem }}</p>
  <section class="card table-card">
    <table>
      <thead><tr><th>Kode</th><th>Nama</th><th>Jenis</th><th class="num">Harga per porsi</th><th>Status</th><th v-if="isOwner"></th></tr></thead>
      <tbody>
        <tr v-for="p in data ?? []" :key="p.id">
          <td>{{ p.code }}</td><td>{{ p.name }}</td><td>{{ MEAL_LABEL[p.meal_type] }}</td><td class="num">{{ rupiah(p.daily_price) }}</td>
          <td><span class="pill" :class="p.active ? 's-confirmed' : 's-skipped'">{{ p.active ? 'Aktif' : 'Nonaktif' }}</span></td>
          <td v-if="isOwner"><button type="button" class="btn ghost" @click="startEdit(p)">Ubah</button></td>
        </tr>
        <tr v-if="!loading && !(data ?? []).length"><td colspan="6" class="empty">Belum ada paket.{{ isOwner ? ' Buat paket pertama di bawah.' : '' }}</td></tr>
      </tbody>
    </table>
  </section>

  <section v-if="isOwner" class="card">
    <h2>Paket baru</h2>
    <form class="inline-form" @submit.prevent="create">
      <div><label for="code">Kode</label><input id="code" v-model="form.code" required pattern="[a-z0-9][a-z0-9\-]{1,29}" placeholder="sarapan" /></div>
      <div><label for="name">Nama</label><input id="name" v-model="form.name" required maxlength="60" /></div>
      <div><label for="meal">Jenis</label><select id="meal" v-model="form.meal_type"><option v-for="(l, k) in MEAL_LABEL" :key="k" :value="k">{{ l }}</option></select></div>
      <div><label for="price">Harga per porsi (Rp)</label><input id="price" v-model.number="form.daily_price" type="number" min="1" step="1" required /></div>
      <button class="btn" type="submit">Buat paket</button>
    </form>
  </section>

  <ConfirmDialog v-if="edit" :title="`Ubah ${edit.plan.name}`" confirm-label="Simpan" :busy="busy" @confirm="save" @cancel="edit = null">
    <label for="eprice">Harga per porsi (Rp)</label>
    <input id="eprice" v-model.number="edit.price" type="number" min="1" step="1" />
    <label for="ewk">Diskon langganan mingguan (%)</label>
    <input id="ewk" v-model.number="edit.weekly" type="number" min="0" max="50" step="1" />
    <label for="emo">Diskon langganan bulanan (%)</label>
    <input id="emo" v-model.number="edit.monthly" type="number" min="0" max="50" step="1" />
    <p class="muted">Diskon dikunci per masa langganan dan dibaca ulang saat masa diperpanjang. Pesanan yang sudah dibuat tidak berubah.</p>
    <label class="check"><input v-model="edit.active" type="checkbox" /> Aktif (bisa dipesan)</label>
  </ConfirmDialog>
</template>
