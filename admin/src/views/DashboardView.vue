<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { api } from '../api'
import KpiCard from '../components/KpiCard.vue'
import MiniBars from '../components/MiniBars.vue'
import { dateID, dateTimeID, rupiah } from '../format'
import { session } from '../session'
import { useLoad } from '../useLoad'

interface Dashboard {
  customers: number
  total_balance: number
  revenue_total: number
  orders_tomorrow: { date: string; placed: number; confirmed: number; released: number; skipped: number; portions: number }
  handed_over: number
  subscriptions_active: number
  subscriptions_paused: number
  next_cutoff: string
  next_cutoff_delivery_date: string
  portions_next_7_days: { date: string; portions: number }[]
}

const { data, loading, error } = useLoad(() => api.get<Dashboard>('/dashboard'))
const bars = computed(() => (data.value?.portions_next_7_days ?? []).map((p) => ({ label: dateID(p.date).slice(0, 3), value: p.portions })))
</script>

<template>
  <header class="page-head">
    <div>
      <h1>Selamat datang, {{ session.user?.username }}</h1>
      <p class="muted">Ringkasan usaha Anda hari ini.</p>
    </div>
  </header>

  <p v-if="loading" class="muted" aria-live="polite">Memuat…</p>
  <p v-else-if="error" class="error" role="alert">{{ error }}</p>
  <template v-else-if="data">
    <div class="kpi-row">
      <KpiCard tone="teal" label="Porsi besok" :value="String(data.orders_tomorrow.portions)" :hint="dateID(data.orders_tomorrow.date)">
        <MiniBars :points="bars" />
      </KpiCard>
      <KpiCard tone="blue" label="Pelanggan" :value="String(data.customers)" :hint="`${data.subscriptions_active} langganan aktif, ${data.subscriptions_paused} dijeda`" />
      <KpiCard tone="pink" label="Saldo pelanggan" :value="rupiah(data.total_balance)" :hint="`Pendapatan tercatat ${rupiah(data.revenue_total)}`" />
    </div>

    <div class="grid-2">
      <section class="card">
        <h2>Pesanan besok</h2>
        <dl class="stats">
          <div><dt>Menunggu penagihan</dt><dd>{{ data.orders_tomorrow.placed }}</dd></div>
          <div><dt>Terkonfirmasi</dt><dd>{{ data.orders_tomorrow.confirmed }}</dd></div>
          <div><dt>Dilepas (saldo kurang)</dt><dd>{{ data.orders_tomorrow.released }}</dd></div>
          <div><dt>Dilewati</dt><dd>{{ data.orders_tomorrow.skipped }}</dd></div>
        </dl>
        <p class="muted">
          Batas jam berikutnya: <strong>{{ dateTimeID(data.next_cutoff) }}</strong> untuk pesanan
          {{ dateID(data.next_cutoff_delivery_date) }}.
          <RouterLink :to="{ name: 'orders', query: { date: data.next_cutoff_delivery_date } }">Buka pesanan</RouterLink>
        </p>
      </section>
      <section class="card" :class="{ alert: data.handed_over > 0 }">
        <h2>Perlu admin</h2>
        <p class="big">{{ data.handed_over }}</p>
        <p class="muted">percakapan menunggu dijawab manusia.</p>
        <RouterLink class="btn ghost" :to="{ name: 'conversations' }">Lihat percakapan</RouterLink>
      </section>
    </div>
  </template>
</template>
