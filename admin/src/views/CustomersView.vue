<script setup lang="ts">
import { ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { api } from '../api'
import { rupiah } from '../format'
import { useLoad } from '../useLoad'

interface Customer { id: number; name: string; phone: string; address: string | null; balance: number; opted_out_reminders: boolean }

const q = ref('')
const { data, loading, error, reload } = useLoad(() => api.get<Customer[]>(`/customers?q=${encodeURIComponent(q.value)}`))
let timer: ReturnType<typeof setTimeout> | undefined
watch(q, () => {
  clearTimeout(timer)
  timer = setTimeout(reload, 250)
})
</script>

<template>
  <header class="page-head"><h1>Pelanggan</h1></header>
  <div class="toolbar">
    <label class="sr-only" for="q">Cari pelanggan</label>
    <input id="q" v-model="q" type="search" placeholder="Cari nama atau nomor WhatsApp" />
  </div>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <section class="card table-card">
    <table>
      <thead><tr><th>Nama</th><th>WhatsApp</th><th class="num">Saldo</th><th></th></tr></thead>
      <tbody>
        <tr v-for="c in data ?? []" :key="c.id">
          <td>{{ c.name }}</td>
          <td>{{ c.phone }}</td>
          <td class="num" :class="{ neg: c.balance < 0 }">{{ rupiah(c.balance) }}</td>
          <td><RouterLink :to="{ name: 'customer', params: { id: c.id } }">Detail</RouterLink></td>
        </tr>
        <tr v-if="!loading && !(data ?? []).length"><td colspan="4" class="empty">Belum ada pelanggan{{ q ? ' yang cocok' : '' }}. Pelanggan muncul saat mereka pertama kali menyapa bot.</td></tr>
      </tbody>
    </table>
  </section>
</template>
