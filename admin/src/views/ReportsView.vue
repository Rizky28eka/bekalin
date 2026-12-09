<script setup lang="ts">
import { computed, ref } from 'vue'
import KpiCard from '../components/KpiCard.vue'
import MiniBars from '../components/MiniBars.vue'
import { api } from '../api'
import { dateID, isoDate, rupiah } from '../format'
import { useLoad } from '../useLoad'

interface Daily { date: string; orders: number; portions_sold: number; portions_produced: number | null; waste: number; revenue: number }
interface Report {
  from: string; to: string
  summary: { promo_cost: number; revenue: number; portions_sold: number; portions_produced: number; waste: number; waste_percent: number | null }
  daily: Daily[]
  plans: { plan: string; sold: number; revenue: number; produced: number; waste: number }[]
  accuracy: { rows: { date: string; plan: string; target: number; actual: number; error: number }[]; count: number; mean_abs_error: number | null; bias: number | null; mean_abs_percent: number | null }
  customers: { active: number; new: number; active_subscriptions: number; stopped_subscriptions: number }
  receivables: { held_orders: number; held_total: number }
}

const shift = (days: number) => {
  const d = new Date()
  d.setDate(d.getDate() + days)
  return isoDate(d)
}
const from = ref(shift(-13))
const to = ref(shift(0))
const query = computed(() => `from=${from.value}&to=${to.value}`)
const { data, loading, error, reload } = useLoad(() => api.get<Report>(`/reports?${query.value}`))

const bars = computed(() => (data.value?.daily ?? []).map((d) => ({ label: dateID(d.date).slice(5, 11), value: d.revenue })))
const bias = computed(() => {
  const b = data.value?.accuracy.bias
  if (b === null || b === undefined) return ''
  if (b > 0) return `Rata-rata dimasak ${b} porsi lebih banyak dari yang terjual.`
  if (b < 0) return `Rata-rata kurang ${Math.abs(b)} porsi dari yang terjual.`
  return 'Perkiraan rata-rata pas.'
})
</script>

<template>
  <header class="page-head"><div><h1>Laporan</h1><p class="muted">Dihitung dari pesanan yang terkonfirmasi (sudah ditagih) per tanggal pengiriman.</p></div></header>
  <form class="toolbar" @submit.prevent="reload">
    <label for="from">Dari</label><input id="from" v-model="from" type="date" required />
    <label for="to">Sampai</label><input id="to" v-model="to" type="date" required />
    <button class="btn" type="submit">Tampilkan</button>
    <a class="btn ghost" :href="`/api/reports.csv?${query}`" download>Unduh CSV</a>
  </form>
  <p v-if="error" class="error" role="alert">{{ error }}</p>

  <template v-if="data">
    <div class="grid-2">
      <KpiCard tone="teal" label="Pendapatan" :value="rupiah(data.summary.revenue)" :hint="`${data.summary.portions_sold} porsi terjual · biaya promo ${rupiah(data.summary.promo_cost)}`" />
      <KpiCard tone="blue" label="Pelanggan aktif" :value="String(data.customers.active)" :hint="`${data.customers.new} baru, ${data.customers.active_subscriptions} langganan aktif`" />
    </div>
    <div class="grid-2">
      <KpiCard tone="pink" label="Sisa masakan" :value="data.summary.waste_percent === null ? '–' : `${data.summary.waste_percent}%`" :hint="`${data.summary.waste} dari ${data.summary.portions_produced} porsi dimasak`" />
      <KpiCard tone="teal" label="Piutang (pesanan ditahan)" :value="rupiah(data.receivables.held_total)" :hint="`${data.receivables.held_orders} pesanan; ${data.customers.stopped_subscriptions} langganan berhenti`" />
    </div>

    <section class="card"><h2>Pendapatan harian</h2><MiniBars :points="bars" /></section>

    <section class="card table-card">
      <h2>Per paket</h2>
      <table>
        <thead><tr><th>Paket</th><th class="num">Terjual</th><th class="num">Dimasak</th><th class="num">Sisa</th><th class="num">Pendapatan</th></tr></thead>
        <tbody>
          <tr v-for="p in data.plans" :key="p.plan"><td>{{ p.plan }}</td><td class="num">{{ p.sold }}</td><td class="num">{{ p.produced || '–' }}</td><td class="num">{{ p.produced ? p.waste : '–' }}</td><td class="num">{{ rupiah(p.revenue) }}</td></tr>
          <tr v-if="!data.plans.length"><td colspan="5" class="empty">Belum ada paket.</td></tr>
        </tbody>
      </table>
    </section>

    <section class="card table-card">
      <h2>Akurasi perkiraan</h2>
      <p v-if="data.accuracy.count" class="muted">
        {{ data.accuracy.count }} hari-paket dinilai. Selisih rata-rata {{ data.accuracy.mean_abs_error }} porsi<template v-if="data.accuracy.mean_abs_percent !== null"> ({{ data.accuracy.mean_abs_percent }}%)</template>. {{ bias }}
      </p>
      <p v-else class="muted">Belum ada hari yang dinilai. Catat hasil masak di halaman Produksi agar perkiraan bisa dibandingkan dengan yang terjual.</p>
      <table v-if="data.accuracy.count">
        <thead><tr><th>Tanggal</th><th>Paket</th><th class="num">Target</th><th class="num">Terjual</th><th class="num">Selisih</th></tr></thead>
        <tbody><tr v-for="a in data.accuracy.rows" :key="a.date + a.plan"><td>{{ dateID(a.date) }}</td><td>{{ a.plan }}</td><td class="num">{{ a.target }}</td><td class="num">{{ a.actual }}</td><td class="num">{{ a.error > 0 ? '+' : '' }}{{ a.error }}</td></tr></tbody>
      </table>
    </section>
  </template>
  <p v-else-if="loading" class="muted">Memuat…</p>
</template>
