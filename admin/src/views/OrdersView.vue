<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ApiError, api } from '../api'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { STATUS_LABEL, dateID, isoDate, rupiah } from '../format'
import { useLoad } from '../useLoad'

interface Row { id: number; delivery_date: string; customer: string; customer_id: number; plan: string; quantity: number; total: number; status: string }

const route = useRoute()
const tomorrow = new Date()
tomorrow.setDate(tomorrow.getDate() + 1)
const date = ref(typeof route.query.date === 'string' ? route.query.date : isoDate(tomorrow))
const status = ref('')

const { data, loading, error, reload } = useLoad(() =>
  api.get<Row[]>(`/orders?date=${date.value}${status.value ? `&status=${status.value}` : ''}`),
)
watch([date, status], reload)

const confirming = ref(false)
const busy = ref(false)
const message = ref('')
const problem = ref('')

async function runCutoff() {
  busy.value = true
  problem.value = ''
  message.value = ''
  try {
    const r = await api.post<{ results: { outcome: string }[] }>(`/orders/cutoff/${date.value}`)
    const confirmed = r.results.filter((x) => x.outcome === 'confirmed').length
    const released = r.results.length - confirmed
    message.value = r.results.length
      ? `Batas jam dijalankan: ${confirmed} pesanan ditagih, ${released} dilepas karena saldo kurang. Pelanggan sudah diberi tahu.`
      : 'Tidak ada pesanan yang menunggu penagihan untuk tanggal ini.'
    await reload()
  } catch (e) {
    problem.value = e instanceof ApiError ? e.message : 'Gagal menjalankan batas jam.'
  } finally {
    busy.value = false
    confirming.value = false
  }
}
</script>

<template>
  <header class="page-head"><h1>Pesanan</h1></header>
  <div class="toolbar">
    <label for="date">Tanggal antar</label>
    <input id="date" v-model="date" type="date" />
    <label for="status">Status</label>
    <select id="status" v-model="status">
      <option value="">Semua</option>
      <option v-for="(label, key) in STATUS_LABEL" :key="key" :value="key">{{ label }}</option>
    </select>
    <button type="button" class="btn" @click="confirming = true">Jalankan batas jam</button>
  </div>
  <p v-if="message" class="ok" role="status">{{ message }}</p>
  <p v-if="problem || error" class="error" role="alert">{{ problem || error }}</p>
  <section class="card table-card">
    <table>
      <thead><tr><th>Pelanggan</th><th>Paket</th><th class="num">Porsi</th><th class="num">Total</th><th>Status</th></tr></thead>
      <tbody>
        <tr v-for="o in data ?? []" :key="o.id">
          <td>{{ o.customer }}</td><td>{{ o.plan }}</td><td class="num">{{ o.quantity }}</td><td class="num">{{ rupiah(o.total) }}</td>
          <td><span class="pill" :class="`s-${o.status}`">{{ STATUS_LABEL[o.status] }}</span></td>
        </tr>
        <tr v-if="!loading && !(data ?? []).length"><td colspan="5" class="empty">Tidak ada pesanan untuk {{ dateID(date) }}.</td></tr>
      </tbody>
    </table>
  </section>
  <ConfirmDialog v-if="confirming" title="Jalankan batas jam" confirm-label="Tagih sekarang" danger :busy="busy" @confirm="runCutoff" @cancel="confirming = false">
    <p>Tagih semua pesanan untuk <strong>{{ dateID(date) }}</strong> dari saldo pelanggan?</p>
    <p class="muted">Pesanan yang saldonya kurang dilepas dan tidak diproduksi. Penagihan tidak bisa dibatalkan; koreksi dilakukan dengan pengembalian saldo. Server menolak bila batas jam belum tiba.</p>
  </ConfirmDialog>
</template>
