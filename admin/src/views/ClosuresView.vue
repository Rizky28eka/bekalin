<script setup lang="ts">
import { computed, ref } from 'vue'
import { ApiError, api } from '../api'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { dateID, isoDate } from '../format'
import { session } from '../session'
import { useLoad } from '../useLoad'

interface Closure { date: string; reason: string; created_by: string }

const isOwner = computed(() => session.user?.role === 'owner')
const { data, loading, error, reload } = useLoad(() => api.get<Closure[]>('/closures'))

const tomorrow = new Date()
tomorrow.setDate(tomorrow.getDate() + 1)
const date = ref(isoDate(tomorrow))
const reason = ref('')
const confirming = ref(false)
const removing = ref<Closure | null>(null)
const busy = ref(false)
const message = ref('')
const problem = ref('')

async function run(fn: () => Promise<string>) {
  busy.value = true
  problem.value = ''
  message.value = ''
  try {
    message.value = await fn()
    reason.value = ''
    await reload()
  } catch (e) {
    problem.value = e instanceof ApiError ? e.message : 'Gagal. Coba lagi.'
  } finally {
    busy.value = false
    confirming.value = false
    removing.value = null
  }
}

const close = () =>
  run(async () => {
    const r = await api.post<{ cancelled_orders: number; refunded_total: number }>('/closures', { date: date.value, reason: reason.value.trim() })
    return `${dateID(date.value)} ditutup. ${r.cancelled_orders} pesanan dibatalkan; pelanggan diberi tahu.`
  })

const reopen = () =>
  run(async () => {
    const day = removing.value!.date
    const r = await api.del<{ restored: number }>(`/closures/${day}`)
    return `${dateID(day)} dibuka kembali. ${r.restored} pesanan langganan dibuat ulang.`
  })
</script>

<template>
  <header class="page-head"><div><h1>Hari libur dapur</h1><p class="muted">Pesanan hari yang ditutup dibatalkan, dan yang sudah ditagih dikembalikan penuh ke saldo.</p></div></header>
  <p v-if="message" class="ok" role="status">{{ message }}</p>
  <p v-if="problem || error" class="error" role="alert">{{ problem || error }}</p>

  <section v-if="isOwner" class="card">
    <h2>Tutup satu hari</h2>
    <form class="inline-form" @submit.prevent="confirming = true">
      <div><label for="date">Tanggal</label><input id="date" v-model="date" type="date" required /></div>
      <div><label for="reason">Alasan (dikirim ke pelanggan)</label><input id="reason" v-model="reason" required minlength="3" maxlength="200" placeholder="mis. Libur nasional" /></div>
      <button class="btn" type="submit">Lanjut</button>
    </form>
  </section>

  <section class="card table-card">
    <table>
      <thead><tr><th>Tanggal</th><th>Alasan</th><th>Dibuat oleh</th><th v-if="isOwner"></th></tr></thead>
      <tbody>
        <tr v-for="c in data ?? []" :key="c.date">
          <td>{{ dateID(c.date) }}</td><td>{{ c.reason }}</td><td>{{ c.created_by }}</td>
          <td v-if="isOwner"><button type="button" class="btn ghost" @click="removing = c">Buka kembali</button></td>
        </tr>
        <tr v-if="!loading && !(data ?? []).length"><td colspan="4" class="empty">Tidak ada hari libur dapur.</td></tr>
      </tbody>
    </table>
  </section>

  <ConfirmDialog v-if="confirming" title="Tutup dapur" confirm-label="Tutup hari ini" danger :busy="busy" @confirm="close" @cancel="confirming = false">
    <p>Tutup dapur pada <strong>{{ dateID(date) }}</strong>?</p>
    <p class="muted">Semua pesanan hari itu dibatalkan. Yang sudah ditagih dikembalikan penuh ke saldo pelanggan, dan setiap pelanggan yang terdampak menerima pesan WhatsApp berisi alasan "{{ reason }}".</p>
  </ConfirmDialog>
  <ConfirmDialog v-if="removing" title="Buka kembali" confirm-label="Buka kembali" :busy="busy" @confirm="reopen" @cancel="removing = null">
    <p>Buka kembali <strong>{{ dateID(removing.date) }}</strong>? Pesanan langganan dibuat ulang; pesanan manual yang sudah dibatalkan tidak dihidupkan lagi.</p>
  </ConfirmDialog>
</template>
