<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { ApiError } from '../api'
import { login } from '../session'

const router = useRouter()
const username = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)

async function submit() {
  error.value = ''
  busy.value = true
  try {
    await login(username.value, password.value)
    await router.push({ name: 'dashboard' })
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : 'Terjadi kesalahan. Coba lagi.'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <form class="login-card" @submit.prevent="submit">
      <h1>Bekalin</h1>
      <p class="muted">Masuk ke panel admin</p>
      <label for="username">Nama pengguna</label>
      <input id="username" v-model="username" autocomplete="username" required autofocus />
      <label for="password">Kata sandi</label>
      <input id="password" v-model="password" type="password" autocomplete="current-password" required />
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button class="btn block" type="submit" :disabled="busy">{{ busy ? 'Masuk…' : 'Masuk' }}</button>
    </form>
  </div>
</template>
