<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ApiError, api } from '../api'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { dateID, isoDate } from '../format'
import { useLoad } from '../useLoad'

interface Stop { order_id: number; customer: string; phone: string; address: string | null; plan: string; variant: string | null; quantity: number; result: string | null; reason: string | null }
interface Sheet { date: string; groups: { slot: string; zone: string; stops: Stop[] }[]; total: number; done: number; failed: number }

const RESULT: Record<string, string> = { delivered: 'Terkirim', neighbour: 'Dititipkan', failed: 'Gagal' }
const day = ref(isoDate(new Date()))
const { data, loading, error, reload } = useLoad(() => api.get<Sheet>(`/route?date=${day.value}`))
watch(day, () => reload())
const problem = ref('')
const busy = ref(false)
const failing = ref<{ stop: Stop; reason: string } | null>(null)
const remaining = computed(() => (data.value ? data.value.total - data.value.done : 0))

async function send(stop: Stop, status: string, reason?: string) {
  problem.value = ''
  busy.value = true
  try {
    data.value = await api.post<Sheet>(`/route/${stop.order_id}/result`, { status, reason })
    failing.value = null
  } catch (e) {
    problem.value = e instanceof ApiError ? e.message : 'Gagal menyimpan hasil.'
    failing.value = null
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <header class="page-head"><div><h1>Rute kirim</h1><p class="muted">Dikelompokkan menurut jadwal lalu zona. Catat hasil tiap kotak begitu selesai.</p></div></header>
  <div class="toolbar">
    <input v-model="day" type="date" aria-label="Tanggal pengiriman" />
    <strong>{{ dateID(day) }}</strong>
    <span v-if="data" class="muted">{{ data.done }} dari {{ data.total }} selesai<template v-if="remaining"> · {{ remaining }} lagi</template></span>
  </div>
  <p v-if="error || problem" class="error" role="alert">{{ error || problem }}</p>
  <p v-if="data && !data.total && !loading" class="card empty">Tidak ada kotak yang harus dikirim pada hari ini.</p>

  <section v-for="g in data?.groups ?? []" :key="g.slot + g.zone" class="card table-card">
    <h2>{{ g.slot }} · {{ g.zone }}</h2>
    <table>
      <thead><tr><th>Penerima</th><th>Alamat</th><th>Isi</th><th>Hasil</th><th></th></tr></thead>
      <tbody>
        <tr v-for="s in g.stops" :key="s.order_id">
          <td>{{ s.customer }}<br /><a class="muted" :href="`tel:+${s.phone}`">{{ s.phone }}</a></td>
          <td>{{ s.address ?? '–' }}</td>
          <td>{{ s.plan }}<span v-if="s.variant"> ({{ s.variant }})</span> ×{{ s.quantity }}</td>
          <td>
            <span v-if="s.result" class="pill" :class="s.result === 'failed' ? 's-released' : 's-confirmed'">{{ RESULT[s.result] }}</span>
            <span v-if="s.reason" class="muted"> {{ s.reason }}</span>
          </td>
          <td class="actions">
            <template v-if="s.result !== 'failed'">
              <button v-if="s.result !== 'delivered'" type="button" class="btn" :disabled="busy" @click="send(s, 'delivered')">Terkirim</button>
              <button v-if="s.result !== 'neighbour'" type="button" class="btn ghost" :disabled="busy" @click="send(s, 'neighbour', 'dititipkan ke tetangga')">Ke tetangga</button>
              <button type="button" class="btn ghost" :disabled="busy" @click="failing = { stop: s, reason: '' }">Gagal</button>
            </template>
          </td>
        </tr>
      </tbody>
    </table>
  </section>

  <ConfirmDialog v-if="failing" :title="`Gagal kirim ke ${failing.stop.customer}`" confirm-label="Catat gagal" danger :busy="busy" @confirm="send(failing.stop, 'failed', failing.reason)" @cancel="failing = null">
    <p class="muted">Pelanggan diberi tahu. Sesuai kebijakan usaha, pesanan dibatalkan dan uangnya dikembalikan, atau tetap ditagih. Hasil gagal tidak bisa diubah lagi.</p>
    <label for="why">Alasan</label>
    <input id="why" v-model="failing.reason" maxlength="200" placeholder="mis. rumah kosong, tidak bisa dihubungi" />
  </ConfirmDialog>
</template>
