<script setup lang="ts">
import { ref } from 'vue'
import { ApiError, api } from '../api'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { dateTimeID } from '../format'
import { useLoad } from '../useLoad'

interface Conv { id: number; phone: string; customer: string | null; last_inbound_at: string | null }

const { data, loading, error, reload } = useLoad(() => api.get<Conv[]>('/conversations?handed_over=true'))
const closing = ref<Conv | null>(null)
const busy = ref(false)
const problem = ref('')

async function close() {
  if (!closing.value) return
  busy.value = true
  try {
    await api.post(`/conversations/${closing.value.id}/close-handover`)
    closing.value = null
    await reload()
  } catch (e) {
    problem.value = e instanceof ApiError ? e.message : 'Gagal.'
    closing.value = null
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <header class="page-head"><div><h1>Percakapan</h1><p class="muted">Pelanggan yang meminta admin. Bot diam sampai Anda mengembalikannya (atau 12 jam tanpa pesan).</p></div></header>
  <p v-if="error || problem" class="error" role="alert">{{ error || problem }}</p>
  <section class="card table-card">
    <table>
      <thead><tr><th>Pelanggan</th><th>WhatsApp</th><th>Pesan terakhir</th><th></th></tr></thead>
      <tbody>
        <tr v-for="c in data ?? []" :key="c.id">
          <td>{{ c.customer ?? 'Belum terdaftar' }}</td><td>{{ c.phone }}</td>
          <td>{{ c.last_inbound_at ? dateTimeID(c.last_inbound_at) : '-' }}</td>
          <td><button type="button" class="btn ghost" @click="closing = c">Kembalikan ke bot</button></td>
        </tr>
        <tr v-if="!loading && !(data ?? []).length"><td colspan="4" class="empty">Tidak ada percakapan yang menunggu admin.</td></tr>
      </tbody>
    </table>
  </section>
  <ConfirmDialog v-if="closing" title="Kembalikan ke bot" confirm-label="Kembalikan" :busy="busy" @confirm="close" @cancel="closing = null">
    <p>Bot akan melanjutkan percakapan dengan <strong>{{ closing.customer ?? closing.phone }}</strong> dan kembali ke menu.</p>
  </ConfirmDialog>
</template>
