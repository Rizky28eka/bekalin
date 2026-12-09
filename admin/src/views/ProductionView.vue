<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ApiError, api } from '../api'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import MiniBars from '../components/MiniBars.vue'
import { dateID, isoDate } from '../format'
import { session } from '../session'
import { useLoad } from '../useLoad'

interface PlanRow {
  plan_id: number; code: string; name: string; committed: number; walkup: number; forecast: number
  low: number; high: number; margin_percent: number; override: number | null; target: number; produced: number | null
  variants: { name: string; portions: number }[]; allergy_flags: { allergen: string; portions: number }[]; allergy_conflicts: number; contains: string[]
}
interface Need { id: number; name: string; unit: string; supplier: string | null; stock: number; needed: number; shortfall: number }
interface Sheet {
  date: string; closed: boolean; plans: PlanRow[]; ingredients: Need[]
  shopping: { supplier: string; items: { name: string; unit: string; quantity: number }[] }[]; shopping_text: string
}
interface WeekDay { date: string; closed: boolean; plans: { plan_id: number; target: number }[] }

const role = computed(() => session.user?.role)
const isOwner = computed(() => role.value === 'owner')
const canCook = computed(() => role.value === 'owner' || role.value === 'cook')
const seesWeek = computed(() => role.value === 'owner' || role.value === 'admin')

const shift = (days: number) => {
  const d = new Date()
  d.setDate(d.getDate() + days)
  return isoDate(d)
}
const today = shift(0)
const day = ref(shift(1))
const isFuture = computed(() => day.value > today)

const sheetLoad = useLoad(() => api.get<Sheet>(`/production?date=${day.value}`))
const weekLoad = seesWeek.value ? useLoad(() => api.get<WeekDay[]>('/forecast?days=7')) : null
watch(day, () => sheetLoad.reload())

function move(days: number) {
  const [y, m, d] = day.value.split('-').map(Number)
  const next = new Date(y, m - 1, d + days)
  day.value = isoDate(next)
}

const sheet = computed(() => sheetLoad.data.value)
const problem = ref('')
const notice = ref('')
const busy = ref(false)
const copied = ref(false)

const dialog = ref<{ kind: 'override' | 'produced'; plan: PlanRow; portions: number | null; reason: string } | null>(null)
function open(kind: 'override' | 'produced', plan: PlanRow) {
  problem.value = notice.value = ''
  dialog.value = { kind, plan, portions: kind === 'produced' ? (plan.produced ?? plan.target) : (plan.override ?? plan.target), reason: '' }
}

async function submit() {
  const d = dialog.value
  if (!d || d.portions === null) return
  busy.value = true
  try {
    if (d.kind === 'override') {
      await api.put(`/production/${day.value}/${d.plan.plan_id}/override`, { portions: d.portions, reason: d.reason })
      notice.value = `Koreksi ${d.plan.name} disimpan: ${d.portions} porsi.`
    } else {
      const res = await api.post<{ shortage: Record<string, number> }>(`/production/${day.value}/${d.plan.plan_id}/produced`, { produced: d.portions })
      const lacking = Object.entries(res.shortage).map(([name, n]) => `${name} kurang ${n}`)
      notice.value = lacking.length
        ? `Tercatat ${d.portions} porsi ${d.plan.name}. Stok tidak cukup: ${lacking.join(', ')}. Hitung ulang stoknya.`
        : `Tercatat ${d.portions} porsi ${d.plan.name}; stok bahan sudah dipotong.`
    }
    dialog.value = null
    await Promise.all([sheetLoad.reload(), weekLoad?.reload()])
  } catch (e) {
    problem.value = e instanceof ApiError ? e.message : 'Gagal menyimpan.'
    dialog.value = null
  } finally {
    busy.value = false
  }
}

async function clearOverride(plan: PlanRow) {
  problem.value = notice.value = ''
  try {
    await api.del(`/production/${day.value}/${plan.plan_id}/override`)
    notice.value = `Koreksi ${plan.name} dihapus; kembali ke perkiraan sistem.`
    await Promise.all([sheetLoad.reload(), weekLoad?.reload()])
  } catch (e) {
    problem.value = e instanceof ApiError ? e.message : 'Gagal menghapus koreksi.'
  }
}

async function copyList() {
  if (!sheet.value) return
  try {
    await navigator.clipboard.writeText(sheet.value.shopping_text)
    copied.value = true
    setTimeout(() => (copied.value = false), 2500)
  } catch {
    problem.value = 'Tidak bisa menyalin otomatis. Blok teksnya lalu salin manual.'
  }
}

const weekBars = computed(() =>
  (weekLoad?.data.value ?? []).map((d) => ({ label: dateID(d.date).slice(0, 3), value: d.plans.reduce((t, p) => t + p.target, 0) })),
)
</script>

<template>
  <header class="page-head">
    <div>
      <h1>Produksi</h1>
      <p class="muted">Perkiraan adalah saran, bukan perintah: pesanan yang sudah pasti selalu dimasak, sisanya dari kebiasaan pemesan langsung.</p>
    </div>
  </header>

  <div class="toolbar">
    <button type="button" class="btn ghost" aria-label="Hari sebelumnya" @click="move(-1)">‹</button>
    <input v-model="day" type="date" aria-label="Tanggal produksi" />
    <button type="button" class="btn ghost" aria-label="Hari berikutnya" @click="move(1)">›</button>
    <strong>{{ dateID(day) }}</strong>
  </div>

  <p v-if="sheetLoad.error.value || problem" class="error" role="alert">{{ sheetLoad.error.value || problem }}</p>
  <p v-if="notice" class="ok" role="status">{{ notice }}</p>
  <p v-if="sheet?.closed" class="card alert">Dapur tutup pada hari ini, jadi tidak ada yang perlu dimasak.</p>

  <section class="card table-card">
    <table>
      <thead>
        <tr>
          <th>Paket</th><th class="num">Pasti</th><th class="num">Pemesan langsung</th><th class="num">Perkiraan</th>
          <th class="num">Rentang</th><th class="num">Target masak</th><th class="num">Sudah dimasak</th><th></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="p in sheet?.plans ?? []" :key="p.plan_id">
          <td>{{ p.name }}<span v-if="p.margin_percent" class="muted"> (+{{ p.margin_percent }}%)</span></td>
          <td class="num">{{ p.committed }}</td>
          <td class="num">{{ p.walkup }}</td>
          <td class="num">{{ p.forecast }}</td>
          <td class="num">{{ p.low }}–{{ p.high }}</td>
          <td class="num"><strong>{{ p.target }}</strong><span v-if="p.override !== null" class="pill s-placed"> dikoreksi</span></td>
          <td class="num">{{ p.produced ?? '–' }}</td>
          <td class="actions">
            <button v-if="isOwner && isFuture && !sheet?.closed" type="button" class="btn ghost" @click="open('override', p)">Koreksi</button>
            <button v-if="isOwner && p.override !== null" type="button" class="btn ghost" @click="clearOverride(p)">Hapus koreksi</button>
            <button v-if="canCook && !isFuture" type="button" class="btn" @click="open('produced', p)">Catat hasil</button>
          </td>
        </tr>
        <tr v-if="!sheetLoad.loading.value && !(sheet?.plans ?? []).length"><td colspan="8" class="empty">Belum ada paket aktif.</td></tr>
      </tbody>
    </table>
  </section>

  <section v-if="(sheet?.plans ?? []).length" class="card">
    <h2>Varian dan alergi (dari pesanan pasti)</h2>
    <div v-for="p in sheet?.plans ?? []" :key="p.plan_id" class="diet">
      <h3>{{ p.name }}</h3>
      <p class="muted">Mengandung: {{ p.contains.length ? p.contains.join(', ') : 'belum ada alergen ditandai' }}</p>
      <p v-if="p.allergy_conflicts" class="error" role="alert">Peringatan: {{ p.allergy_conflicts }} porsi dipesan pelanggan yang alergi pada isi paket ini (resep berubah setelah dipesan). Pisahkan dan hubungi admin sebelum dikirim.</p>
      <ul class="plain">
        <li v-for="v in p.variants" :key="v.name"><strong>{{ v.portions }}</strong> porsi {{ v.name }}</li>
        <li v-for="f in p.allergy_flags" :key="f.allergen">Penerima alergi {{ f.allergen }}: <strong>{{ f.portions }}</strong> porsi</li>
        <li v-if="!p.variants.length" class="muted">Belum ada pesanan pasti.</li>
      </ul>
    </div>
  </section>

  <section class="card table-card">
    <h2>Kebutuhan bahan</h2>
    <table>
      <thead><tr><th>Bahan</th><th>Pemasok</th><th class="num">Dibutuhkan</th><th class="num">Stok</th><th class="num">Perlu dibeli</th></tr></thead>
      <tbody>
        <tr v-for="i in sheet?.ingredients ?? []" :key="i.id">
          <td>{{ i.name }}</td><td>{{ i.supplier ?? '–' }}</td>
          <td class="num">{{ i.needed }} {{ i.unit }}</td><td class="num">{{ i.stock }} {{ i.unit }}</td>
          <td class="num"><span v-if="i.shortfall" class="pill s-placed">{{ i.shortfall }} {{ i.unit }}</span><span v-else>–</span></td>
        </tr>
        <tr v-if="!sheetLoad.loading.value && !(sheet?.ingredients ?? []).length"><td colspan="5" class="empty">Belum ada bahan. Tambahkan di Bahan dan resep.</td></tr>
      </tbody>
    </table>
  </section>

  <section v-if="sheet?.shopping_text" class="card">
    <h2>Daftar belanja</h2>
    <pre class="shopping" data-shopping>{{ sheet.shopping_text }}</pre>
    <button type="button" class="btn" @click="copyList">{{ copied ? 'Tersalin' : 'Salin teks' }}</button>
  </section>

  <section v-if="seesWeek" class="card">
    <h2>Target masak 7 hari ke depan</h2>
    <MiniBars :points="weekBars" />
  </section>

  <ConfirmDialog
    v-if="dialog"
    :title="dialog.kind === 'override' ? `Koreksi ${dialog.plan.name}` : `Catat hasil ${dialog.plan.name}`"
    :confirm-label="dialog.kind === 'override' ? 'Simpan koreksi' : 'Catat'"
    :busy="busy"
    @confirm="submit"
    @cancel="dialog = null"
  >
    <p v-if="dialog.kind === 'override'" class="muted">Menimpa perkiraan sistem untuk {{ dateID(day) }}. Tidak bisa di bawah pesanan yang sudah pasti ({{ dialog.plan.committed }}).</p>
    <p v-else class="muted">Mencatat porsi yang benar-benar dimasak dan memotong stok bahan sesuai resep.</p>
    <label for="portions">Jumlah porsi</label>
    <input id="portions" v-model.number="dialog.portions" type="number" min="0" step="1" />
    <template v-if="dialog.kind === 'override'">
      <label for="reason">Alasan</label>
      <input id="reason" v-model="dialog.reason" maxlength="200" placeholder="mis. pesanan kantor" />
    </template>
  </ConfirmDialog>
</template>
