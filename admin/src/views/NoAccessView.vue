<script setup lang="ts">
import { useRouter } from 'vue-router'
import { logout, session } from '../session'

const router = useRouter()
async function signOut() {
  await logout()
  await router.push({ name: 'login' })
}
</script>

<template>
  <div class="login-page">
    <div class="login-card">
      <h1>Belum ada akses</h1>
      <p>
        Peran <strong>{{ session.user?.role }}</strong> belum punya halaman di panel ini. Daftar produksi dan rute
        pengiriman menyusul di fase berikutnya.
      </p>
      <button class="btn block" type="button" @click="signOut">Keluar</button>
    </div>
  </div>
</template>
