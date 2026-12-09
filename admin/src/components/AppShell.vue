<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, RouterView, useRouter } from 'vue-router'
import { isCook, logout, session } from '../session'
import AppIcon from './AppIcon.vue'

const router = useRouter()
const isOwner = computed(() => session.user?.role === 'owner')
const cook = computed(isCook)
const ROLE_LABEL: Record<string, string> = { owner: 'Pemilik', admin: 'Admin', cook: 'Juru masak' }
const roleLabel = computed(() => ROLE_LABEL[session.user?.role ?? ''] ?? '')

async function signOut() {
  await logout()
  await router.push({ name: 'login' })
}
</script>

<template>
  <div class="shell">
    <aside class="sidebar" aria-label="Menu utama">
      <div class="brand">Bekalin</div>
      <nav>
        <p class="nav-group">Menu</p>
        <template v-if="!cook">
          <RouterLink :to="{ name: 'dashboard' }"><AppIcon name="home" /> Dasbor</RouterLink>
          <RouterLink :to="{ name: 'customers' }"><AppIcon name="users" /> Pelanggan</RouterLink>
          <RouterLink :to="{ name: 'orders' }"><AppIcon name="bag" /> Pesanan</RouterLink>
          <RouterLink :to="{ name: 'subscriptions' }"><AppIcon name="repeat" /> Langganan</RouterLink>
          <RouterLink :to="{ name: 'conversations' }"><AppIcon name="chat" /> Percakapan</RouterLink>
        </template>
        <p class="nav-group">Dapur</p>
        <RouterLink :to="{ name: 'production' }"><AppIcon name="pot" /> Produksi</RouterLink>
        <RouterLink :to="{ name: 'ingredients' }"><AppIcon name="box" /> Bahan dan resep</RouterLink>
        <template v-if="!cook">
          <p class="nav-group">Usaha</p>
          <RouterLink :to="{ name: 'reports' }"><AppIcon name="chart" /> Laporan</RouterLink>
          <RouterLink :to="{ name: 'payments' }"><AppIcon name="wallet" /> Pembayaran</RouterLink>
          <RouterLink :to="{ name: 'plans' }"><AppIcon name="tag" /> Paket</RouterLink>
          <RouterLink :to="{ name: 'closures' }"><AppIcon name="calendar" /> Hari libur dapur</RouterLink>
        </template>
        <RouterLink v-if="isOwner" :to="{ name: 'users' }"><AppIcon name="key" /> Pengguna</RouterLink>
        <RouterLink v-if="isOwner" :to="{ name: 'audit' }"><AppIcon name="list" /> Log audit</RouterLink>
      </nav>
      <div class="sidebar-foot">
        <p class="who">{{ session.user?.username }} <span class="role">{{ roleLabel }}</span></p>
        <button type="button" class="signout" @click="signOut"><AppIcon name="out" /> Keluar</button>
      </div>
    </aside>
    <main class="content"><RouterView /></main>
  </div>
</template>
