<script setup lang="ts">
import { api } from '../api'
import { dateTimeID } from '../format'
import { useLoad } from '../useLoad'

interface Entry { id: number; actor: string; action: string; details: Record<string, unknown>; created_at: string }
const { data, loading, error } = useLoad(() => api.get<Entry[]>('/audit?limit=200'))
</script>

<template>
  <header class="page-head"><div><h1>Log audit</h1><p class="muted">Siapa melakukan apa dan kapan. Hanya bisa ditambah.</p></div></header>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <section class="card table-card">
    <table>
      <thead><tr><th>Waktu</th><th>Pelaku</th><th>Aksi</th><th>Rincian</th></tr></thead>
      <tbody>
        <tr v-for="e in data ?? []" :key="e.id">
          <td>{{ dateTimeID(e.created_at) }}</td><td>{{ e.actor }}</td><td><code>{{ e.action }}</code></td>
          <td class="details">{{ JSON.stringify(e.details) }}</td>
        </tr>
        <tr v-if="!loading && !(data ?? []).length"><td colspan="4" class="empty">Belum ada catatan.</td></tr>
      </tbody>
    </table>
  </section>
</template>
