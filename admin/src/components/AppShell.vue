<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, RouterView, useRouter } from 'vue-router'
import { logout, session } from '../session'
import AppIcon from './AppIcon.vue'

const router = useRouter()
const isOwner = computed(() => session.user?.role === 'owner')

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
        <RouterLink :to="{ name: 'dashboard' }"><AppIcon name="home" /> Dasbor</RouterLink>
        <RouterLink :to="{ name: 'customers' }"><AppIcon name="users" /> Pelanggan</RouterLink>
        <RouterLink :to="{ name: 'orders' }"><AppIcon name="bag" /> Pesanan</RouterLink>
        <RouterLink :to="{ name: 'subscriptions' }"><AppIcon name="repeat" /> Langganan</RouterLink>
        <RouterLink :to="{ name: 'conversations' }"><AppIcon name="chat" /> Percakapan</RouterLink>
        <p class="nav-group">Usaha</p>
        <RouterLink :to="{ name: 'plans' }"><AppIcon name="tag" /> Paket</RouterLink>
        <RouterLink :to="{ name: 'closures' }"><AppIcon name="calendar" /> Hari libur dapur</RouterLink>
        <RouterLink v-if="isOwner" :to="{ name: 'audit' }"><AppIcon name="list" /> Log audit</RouterLink>
      </nav>
      <div class="sidebar-foot">
        <p class="who">{{ session.user?.username }} <span class="role">{{ session.user?.role === 'owner' ? 'Pemilik' : 'Admin' }}</span></p>
        <button type="button" class="signout" @click="signOut"><AppIcon name="out" /> Keluar</button>
      </div>
    </aside>
    <main class="content"><RouterView /></main>
  </div>
</template>
