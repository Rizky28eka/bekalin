<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { ApiError, api } from '../api'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { KIND_LABEL, STATUS_LABEL, dateID, dateTimeID, rupiah } from '../format'
import { useLoad } from '../useLoad'

const props = defineProps<{ id: string }>()

interface Detail {
  id: number; name: string; phone: string; address: string | null; zone_id: number | null; slot_id: number | null; allergies: string[]; balance: number; opted_out_reminders: boolean
  ledger: { amount: number; kind: string; reason: string | null; created_at: string }[]
  orders: { id: number; delivery_date: string; plan: string; quantity: number; total: number; status: string }[]
  subscriptions: { id: number; plan: string; quantity: number; weekdays_label: string; status: string }[]
}

const { data, loading, error, reload } = useLoad(() => api.get<Detail>(`/customers/${props.id}`))

interface Option { id: number; name?: string; label?: string; active: boolean }
const zones = useLoad(() => api.get<Option[]>('/zones'))
const slots = useLoad(() => api.get<Option[]>('/slots'))
const place = ref({ zone_id: null as number | null, slot_id: null as number | null, address: '' })
const placeMsg = ref('')
watch(data, (d) => { if (d) place.value = { zone_id: d.zone_id, slot_id: d.slot_id, address: d.address ?? '' } }, { immediate: true })
async function savePlacement() {
  placeMsg.value = ''
  try {
    await api.patch(`/customers/${props.id}/delivery`, place.value)
    placeMsg.value = 'Penempatan pengiriman disimpan.'
    await reload()
  } catch (e) {
    placeMsg.value = e instanceof ApiError ? e.message : 'Gagal menyimpan.'
  }
}

const vocab = useLoad(() => api.get<{ code: string; label: string }[]>('/allergens'))
const allergies = ref<string[]>([])
const allergyMsg = ref('')
watch(data, (d) => { if (d) allergies.value = [...(d.allergies ?? [])] }, { immediate: true })
async function saveAllergies() {
  allergyMsg.value = ''
  try {
    await api.patch(`/customers/${props.id}/allergies`, { allergies: allergies.value })
    allergyMsg.value = 'Catatan alergi disimpan.'
    await reload()
  } catch (e) {
    allergyMsg.value = e instanceof ApiError ? e.message : 'Gagal menyimpan.'
  }
}

const amount = ref<number | null>(null)
const reason = ref('')
const confirming = ref(false)
const busy = ref(false)
const formError = ref('')
const done = ref('')
// Kunci idempotensi dibuat sekali per niat top-up dan dipakai ulang bila kirim ulang setelah gagal jaringan,
// sehingga dua klik atau percobaan ulang tidak pernah menambah saldo dua kali.
let key = ''

const valid = computed(() => Number.isInteger(amount.value) && (amount.value ?? 0) > 0 && reason.value.trim().length >= 3)

function ask() {
  formError.value = ''
  done.value = ''
  if (!valid.value) {
    formError.value = 'Isi jumlah (bilangan bulat rupiah) dan alasan minimal 3 huruf.'
    return
  }
  if (!key) key = `panel-${crypto.randomUUID()}`
  confirming.value = true
}

async function submit() {
  busy.value = true
  try {
    const r = await api.post<{ balance: number }>(`/customers/${props.id}/topups`, {
      amount: amount.value, reason: reason.value.trim(), idempotency_key: key,
    })
    done.value = `Saldo bertambah ${rupiah(amount.value ?? 0)}. Saldo sekarang ${rupiah(r.balance)}.`
    amount.value = null
    reason.value = ''
    key = ''
    confirming.value = false
    await reload()
  } catch (e) {
    formError.value = e instanceof ApiError ? e.message : 'Gagal menyimpan.'
    confirming.value = false
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <RouterLink class="back" :to="{ name: 'customers' }">← Pelanggan</RouterLink>
  <p v-if="loading && !data" class="muted">Memuat…</p>
  <p v-else-if="error" class="error" role="alert">{{ error }}</p>
  <template v-else-if="data">
    <header class="page-head">
      <div><h1>{{ data.name }}</h1><p class="muted">{{ data.phone }}<span v-if="data.address"> · {{ data.address }}</span></p></div>
      <div class="balance-chip"><span>Saldo</span><strong>{{ rupiah(data.balance) }}</strong></div>
    </header>

    <div class="grid-2">
      <section class="card">
        <h2>Isi saldo</h2>
        <form @submit.prevent="ask">
          <label for="amount">Jumlah (Rp)</label>
          <input id="amount" v-model.number="amount" type="number" min="1" step="1" inputmode="numeric" />
          <label for="reason">Alasan atau bukti</label>
          <input id="reason" v-model="reason" maxlength="200" placeholder="mis. transfer BCA 9 Des" />
          <p v-if="formError" class="error" role="alert">{{ formError }}</p>
          <p v-if="done" class="ok" role="status">{{ done }}</p>
          <button class="btn" type="submit">Lanjut</button>
        </form>
      </section>
      <section class="card">
        <h2>Pesanan terakhir</h2>
        <table>
          <tbody>
            <tr v-for="o in data.orders" :key="o.id">
              <td>{{ dateID(o.delivery_date) }}</td><td>{{ o.plan }} ×{{ o.quantity }}</td>
              <td class="num">{{ rupiah(o.total) }}</td><td><span class="pill" :class="`s-${o.status}`">{{ STATUS_LABEL[o.status] }}</span></td>
            </tr>
            <tr v-if="!data.orders.length"><td class="empty">Belum ada pesanan.</td></tr>
          </tbody>
        </table>
      </section>
    </div>

    <section class="card">
      <h2>Pengiriman</h2>
      <form class="inline-form" @submit.prevent="savePlacement">
        <div><label for="pzone">Zona</label><select id="pzone" v-model="place.zone_id"><option :value="null">Belum diatur</option><option v-for="z in zones.data.value ?? []" :key="z.id" :value="z.id">{{ z.name }}</option></select></div>
        <div><label for="pslot">Jadwal</label><select id="pslot" v-model="place.slot_id"><option :value="null">Belum diatur</option><option v-for="s in slots.data.value ?? []" :key="s.id" :value="s.id">{{ s.label }}</option></select></div>
        <div><label for="paddr">Alamat</label><input id="paddr" v-model="place.address" maxlength="300" /></div>
        <button class="btn" type="submit">Simpan</button>
      </form>
      <p v-if="placeMsg" class="ok" role="status">{{ placeMsg }}</p>
    </section>

    <section class="card">
      <h2>Alergi makanan</h2>
      <form @submit.prevent="saveAllergies">
        <div class="allergens"><label v-for="a in vocab.data.value ?? []" :key="a.code" class="check"><input v-model="allergies" type="checkbox" :value="a.code" /> {{ a.label }}</label></div>
        <p class="muted">Paket yang mengandung alergen ini tidak bisa dipesan pelanggan lewat chat. Ini alat bantu, bukan jaminan medis.</p>
        <button class="btn" type="submit">Simpan alergi</button>
        <p v-if="allergyMsg" class="ok" role="status">{{ allergyMsg }}</p>
      </form>
    </section>

    <section v-if="data.subscriptions.length" class="card">
      <h2>Langganan</h2>
      <ul class="plain">
        <li v-for="s in data.subscriptions" :key="s.id">{{ s.plan }} ×{{ s.quantity }}, {{ s.weekdays_label }} <span class="pill" :class="s.status === 'active' ? 's-confirmed' : 's-placed'">{{ s.status === 'active' ? 'Aktif' : 'Dijeda' }}</span></li>
      </ul>
    </section>

    <section class="card table-card">
      <h2>Buku besar</h2>
      <table>
        <thead><tr><th>Waktu</th><th>Jenis</th><th>Keterangan</th><th class="num">Jumlah</th></tr></thead>
        <tbody>
          <tr v-for="(e, i) in data.ledger" :key="i">
            <td>{{ dateTimeID(e.created_at) }}</td><td>{{ KIND_LABEL[e.kind] ?? e.kind }}</td><td>{{ e.reason }}</td>
            <td class="num" :class="e.amount < 0 ? 'neg' : 'pos'">{{ e.amount > 0 ? '+' : '' }}{{ rupiah(e.amount) }}</td>
          </tr>
          <tr v-if="!data.ledger.length"><td colspan="4" class="empty">Belum ada mutasi saldo.</td></tr>
        </tbody>
      </table>
    </section>

    <ConfirmDialog v-if="confirming" title="Konfirmasi isi saldo" confirm-label="Tambah saldo" :busy="busy" @confirm="submit" @cancel="confirming = false">
      <p>Tambah <strong>{{ rupiah(amount ?? 0) }}</strong> ke saldo <strong>{{ data.name }}</strong>?</p>
      <p class="muted">Saldo menjadi {{ rupiah(data.balance + (amount ?? 0)) }}. Pelanggan menerima pesan WhatsApp. Mutasi tercatat permanen dan tidak bisa dihapus.</p>
    </ConfirmDialog>
  </template>
</template>
