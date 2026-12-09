<script setup lang="ts">
import { ref, watch } from 'vue'
import { ApiError, api } from '../api'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { dateTimeID, rupiah } from '../format'
import { useLoad } from '../useLoad'

interface Payment {
  id: number; reference: string; provider_ref: string | null; amount: number; status: string
  customer_id: number | null; customer: string | null; note: string | null; paid_at: string | null; created_at: string
}
interface Customer { id: number; name: string; phone: string }

const STATUS: Record<string, string> = {
  unmatched: 'Belum cocok', pending: 'Menunggu pembayaran', paid: 'Sudah dibayar',
  assigned: 'Dicocokkan admin', dismissed: 'Ditutup', expired: 'Kedaluwarsa',
}
const status = ref('unmatched')
const { data, loading, error, reload } = useLoad(() => api.get<Payment[]>(`/payments?status=${status.value}`))
watch(status, () => reload())
const problem = ref('')
const notice = ref('')
const busy = ref(false)

type Dialog = { kind: 'assign'; payment: Payment; q: string; found: Customer[]; chosen: Customer | null } | { kind: 'dismiss'; payment: Payment; note: string }
const dialog = ref<Dialog | null>(null)

function open(kind: 'assign' | 'dismiss', payment: Payment) {
  problem.value = notice.value = ''
  dialog.value = kind === 'assign' ? { kind, payment, q: '', found: [], chosen: null } : { kind, payment, note: '' }
}

async function search() {
  const d = dialog.value
  if (!d || d.kind !== 'assign' || d.q.trim().length < 2) return
  d.found = await api.get<Customer[]>(`/customers?q=${encodeURIComponent(d.q.trim())}&limit=8`)
}

async function submit() {
  const d = dialog.value
  if (!d) return
  busy.value = true
  try {
    if (d.kind === 'assign') {
      if (!d.chosen) return
      await api.post(`/payments/${d.payment.id}/assign`, { customer_id: d.chosen.id })
      notice.value = `${rupiah(d.payment.amount)} dikreditkan ke ${d.chosen.name}.`
    } else {
      await api.post(`/payments/${d.payment.id}/dismiss`, { note: d.note })
      notice.value = 'Pembayaran ditutup tanpa dikreditkan.'
    }
    dialog.value = null
    await reload()
  } catch (e) {
    problem.value = e instanceof ApiError ? e.message : 'Gagal menyimpan.'
    dialog.value = null
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <header class="page-head"><div><h1>Pembayaran</h1><p class="muted">Pembayaran yang kodenya tidak dikenal, jumlahnya beda, atau dobel tidak dikreditkan otomatis. Putuskan di sini.</p></div></header>
  <div class="toolbar">
    <label for="status">Tampilkan</label>
    <select id="status" v-model="status"><option v-for="(l, k) in STATUS" :key="k" :value="k">{{ l }}</option></select>
  </div>
  <p v-if="error || problem" class="error" role="alert">{{ error || problem }}</p>
  <p v-if="notice" class="ok" role="status">{{ notice }}</p>

  <section class="card table-card">
    <table>
      <thead><tr><th>Waktu</th><th>Kode</th><th>Pelanggan</th><th class="num">Jumlah</th><th>Catatan</th><th v-if="status === 'unmatched'"></th></tr></thead>
      <tbody>
        <tr v-for="p in data ?? []" :key="p.id">
          <td>{{ dateTimeID(p.paid_at ?? p.created_at) }}</td><td>{{ p.reference }}</td><td>{{ p.customer ?? '–' }}</td>
          <td class="num">{{ rupiah(p.amount) }}</td><td class="details">{{ p.note ?? '' }}</td>
          <td v-if="status === 'unmatched'" class="actions">
            <button type="button" class="btn" @click="open('assign', p)">Cocokkan</button>
            <button type="button" class="btn ghost" @click="open('dismiss', p)">Tutup</button>
          </td>
        </tr>
        <tr v-if="!loading && !(data ?? []).length"><td colspan="6" class="empty">Tidak ada pembayaran berstatus “{{ STATUS[status] }}”.</td></tr>
      </tbody>
    </table>
  </section>

  <ConfirmDialog
    v-if="dialog"
    :title="dialog.kind === 'assign' ? `Cocokkan ${rupiah(dialog.payment.amount)}` : 'Tutup pembayaran'"
    :confirm-label="dialog.kind === 'assign' ? 'Kreditkan' : 'Tutup'"
    :busy="busy"
    @confirm="submit"
    @cancel="dialog = null"
  >
    <template v-if="dialog.kind === 'assign'">
      <p class="muted">Saldo pelanggan yang dipilih bertambah {{ rupiah(dialog.payment.amount) }}. Tidak bisa dibatalkan selain lewat koreksi.</p>
      <label for="q">Cari pelanggan (nama atau nomor)</label>
      <input id="q" v-model="dialog.q" @input="search" />
      <ul class="pick">
        <li v-for="c in dialog.found" :key="c.id">
          <button type="button" class="btn ghost" :class="{ chosen: dialog.chosen?.id === c.id }" @click="dialog.chosen = c">{{ c.name }} · {{ c.phone }}</button>
        </li>
      </ul>
      <p v-if="dialog.chosen">Dipilih: <strong>{{ dialog.chosen.name }}</strong></p>
    </template>
    <template v-else>
      <p class="muted">Tidak ada saldo yang ditambahkan. Gunakan bila uangnya sudah dikembalikan ke pengirim atau bukan milik pelanggan.</p>
      <label for="note">Alasan</label>
      <input id="note" v-model="dialog.note" maxlength="200" placeholder="mis. dikembalikan ke pengirim" />
    </template>
  </ConfirmDialog>
</template>
