<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ApiError, api } from '../api'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { SUB_STATUS_LABEL, WEEKDAYS, dateID } from '../format'
import { useLoad } from '../useLoad'

interface Sub {
  id: number; customer: string; plan: string; weekdays: number[]; weekdays_label: string
  quantity: number; status: string; paused_until: string | null
  term: string; term_label: string; term_end: string | null; auto_renew: boolean; discount_percent: number; unit_price: number
}

const status = ref('')
const { data, loading, error, reload } = useLoad(() => api.get<Sub[]>(`/subscriptions${status.value ? `?status=${status.value}` : ''}`))
watch(status, reload)

async function toggleRenew(sub: Sub) {
  problem.value = message.value = ''
  busy.value = true
  try {
    await api.patch(`/subscriptions/${sub.id}`, { auto_renew: !sub.auto_renew })
    message.value = sub.auto_renew ? 'Perpanjangan otomatis dimatikan; langganan berakhir di akhir masa.' : 'Perpanjangan otomatis dinyalakan.'
    await reload()
  } catch (e) {
    problem.value = e instanceof ApiError ? e.message : 'Gagal menyimpan.'
  } finally {
    busy.value = false
  }
}

const message = ref('')
const problem = ref('')
const busy = ref(false)
type Action = { kind: 'pause' | 'stop' | 'edit'; sub: Sub }
const action = ref<Action | null>(null)

// Jeda
const pauseForever = ref(true)
const pauseUntil = ref('')
// Ubah
const edit = reactive({ quantity: 1, weekdays: [] as number[] })

function open(kind: Action['kind'], sub: Sub) {
  action.value = { kind, sub }
  problem.value = ''
  message.value = ''
  pauseForever.value = true
  pauseUntil.value = ''
  edit.quantity = sub.quantity
  edit.weekdays = [...sub.weekdays]
}

const canConfirm = computed(() => {
  if (!action.value) return false
  if (action.value.kind === 'pause') return pauseForever.value || !!pauseUntil.value
  if (action.value.kind === 'edit') return edit.quantity >= 1 && edit.quantity <= 50 && edit.weekdays.length > 0
  return true
})

async function run<T>(fn: () => Promise<T>, done: (r: T) => string) {
  busy.value = true
  problem.value = ''
  try {
    message.value = done(await fn())
    action.value = null
    await reload()
  } catch (e) {
    problem.value = e instanceof ApiError ? e.message : 'Gagal. Coba lagi.'
    action.value = null
  } finally {
    busy.value = false
  }
}

function confirm() {
  const a = action.value
  if (!a) return
  if (a.kind === 'pause')
    return run(() => api.post<{ cancelled: number }>(`/subscriptions/${a.sub.id}/pause`, { until: pauseForever.value ? null : pauseUntil.value }),
      (r) => `Langganan ${a.sub.customer} dijeda. ${r.cancelled} pesanan dibatalkan; pelanggan diberi tahu.`)
  if (a.kind === 'stop')
    return run(() => api.post<{ cancelled: number }>(`/subscriptions/${a.sub.id}/stop`),
      (r) => `Langganan ${a.sub.customer} dihentikan. ${r.cancelled} pesanan dibatalkan.`)
  return run(() => api.patch(`/subscriptions/${a.sub.id}`, { quantity: edit.quantity, weekdays: [...edit.weekdays].sort() }),
    () => `Langganan ${a.sub.customer} diubah. Berlaku mulai batas jam berikutnya.`)
}

function resume(sub: Sub) {
  return run(() => api.post(`/subscriptions/${sub.id}/resume`), () => `Langganan ${sub.customer} dilanjutkan.`)
}

const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 10)
</script>

<template>
  <header class="page-head">
    <div><h1>Langganan</h1><p class="muted">Pesanan langganan dibuat otomatis 7 hari ke depan dan ditagih per hari saat batas jam.</p></div>
  </header>
  <div class="toolbar">
    <label for="status">Status</label>
    <select id="status" v-model="status">
      <option value="">Semua</option>
      <option value="active">Aktif</option>
      <option value="paused">Dijeda</option>
      <option value="stopped">Berhenti</option>
    </select>
  </div>
  <p v-if="message" class="ok" role="status">{{ message }}</p>
  <p v-if="problem || error" class="error" role="alert">{{ problem || error }}</p>
  <section class="card table-card">
    <table>
      <thead><tr><th>Pelanggan</th><th>Paket</th><th>Hari</th><th>Masa</th><th class="num">Porsi</th><th>Status</th><th></th></tr></thead>
      <tbody>
        <tr v-for="s in data ?? []" :key="s.id">
          <td>{{ s.customer }}</td><td>{{ s.plan }}</td><td>{{ s.weekdays_label }}</td>
          <td>
            <template v-if="s.term === 'open'">Fleksibel</template>
            <template v-else>{{ s.term_label }}, hemat {{ s.discount_percent }}%<br /><span class="muted small">sampai {{ s.term_end ? dateID(s.term_end) : '' }} · {{ s.auto_renew ? 'diperpanjang otomatis' : 'tidak diperpanjang' }}</span></template>
          </td>
          <td class="num">{{ s.quantity }}</td>
          <td>
            <span class="pill" :class="s.status === 'active' ? 's-confirmed' : s.status === 'paused' ? 's-placed' : 's-skipped'">{{ SUB_STATUS_LABEL[s.status] }}</span>
            <span v-if="s.status === 'paused'" class="muted small">{{ s.paused_until ? `sampai ${dateID(s.paused_until)}` : 'tanpa batas' }}</span>
          </td>
          <td class="actions">
            <template v-if="s.status !== 'stopped'">
              <button v-if="s.status === 'active'" type="button" class="btn ghost" @click="open('pause', s)">Jeda</button>
              <button v-else type="button" class="btn ghost" :disabled="busy" @click="resume(s)">Lanjutkan</button>
              <button v-if="s.term !== 'open'" type="button" class="btn ghost" :disabled="busy" @click="toggleRenew(s)">{{ s.auto_renew ? 'Matikan perpanjangan' : 'Nyalakan perpanjangan' }}</button>
              <button type="button" class="btn ghost" @click="open('edit', s)">Ubah</button>
              <button type="button" class="btn ghost" @click="open('stop', s)">Berhenti</button>
            </template>
          </td>
        </tr>
        <tr v-if="!loading && !(data ?? []).length"><td colspan="7" class="empty">Belum ada langganan. Pelanggan membuatnya lewat WhatsApp dengan mengetik BUAT LANGGANAN.</td></tr>
      </tbody>
    </table>
  </section>

  <ConfirmDialog v-if="action?.kind === 'pause'" :title="`Jeda langganan ${action.sub.customer}`" confirm-label="Jeda" :busy="busy" @confirm="confirm" @cancel="action = null">
    <label class="check"><input v-model="pauseForever" type="checkbox" /> Tanpa batas (sampai dilanjutkan)</label>
    <template v-if="!pauseForever">
      <label for="until">Dikirim kembali mulai</label>
      <input id="until" v-model="pauseUntil" type="date" :min="tomorrow" />
    </template>
    <p class="muted">Pesanan masa jeda yang belum ditagih dibatalkan. Pesanan yang batas jamnya sudah lewat tidak berubah. Pelanggan menerima pesan WhatsApp.</p>
    <p v-if="!canConfirm" class="error">Pilih tanggal kembali dikirim.</p>
  </ConfirmDialog>
  <ConfirmDialog v-if="action?.kind === 'stop'" :title="`Hentikan langganan ${action.sub.customer}`" confirm-label="Hentikan" danger :busy="busy" @confirm="confirm" @cancel="action = null">
    <p>Langganan <strong>{{ action.sub.plan }}</strong> dihentikan permanen dan pesanan mendatang yang belum ditagih dibatalkan.</p>
    <p class="muted">Tidak bisa dilanjutkan; pelanggan perlu membuat langganan baru.</p>
  </ConfirmDialog>
  <ConfirmDialog v-if="action?.kind === 'edit'" :title="`Ubah langganan ${action.sub.customer}`" confirm-label="Simpan" :busy="busy" @confirm="confirm" @cancel="action = null">
    <label for="qty">Porsi per hari</label>
    <input id="qty" v-model.number="edit.quantity" type="number" min="1" max="50" />
    <fieldset class="days"><legend>Hari kirim</legend>
      <label v-for="d in WEEKDAYS" :key="d.value" class="check"><input v-model="edit.weekdays" type="checkbox" :value="d.value" /> {{ d.label }}</label>
    </fieldset>
    <p class="muted">Perubahan berlaku mulai batas jam berikutnya; hari yang sudah ditagih tidak berubah.</p>
  </ConfirmDialog>
</template>
