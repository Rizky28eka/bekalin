<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ApiError } from '../api'
import ThemeToggle from '../components/ThemeToggle.vue'
import { login } from '../session'

const router = useRouter()
const username = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)
const show = ref(false)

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

// Panel kanan bergilir antar tiga pesan; berhenti bila pengguna memilih mengurangi gerakan.
const slides = [
  { title: 'Satu tempat untuk memasak, mengantar, dan menagih', text: 'Pesanan dari WhatsApp, saldo pelanggan, daftar belanja, dan rute kirim tersusun dalam satu panel.' },
  { title: 'Tahu berapa porsi yang dimasak besok', text: 'Pesanan pasti ditambah kebiasaan pemesan langsung, dengan koreksi pemilik yang tercatat alasannya.' },
  { title: 'Setiap rupiah bisa dijelaskan', text: 'Saldo dihitung dari buku besar yang hanya bisa ditambah, jadi tidak ada angka yang berubah diam-diam.' },
]
const slide = ref(0)
let timer: number | undefined
onMounted(() => {
  if (!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
    timer = window.setInterval(() => (slide.value = (slide.value + 1) % slides.length), 6000)
  }
})
onBeforeUnmount(() => window.clearInterval(timer))
</script>

<template>
  <div class="auth">
    <section class="auth-form" aria-labelledby="auth-title">
      <div class="auth-top">
        <a class="auth-brand" href="/" aria-label="Bekalin, ke beranda"><span class="auth-mark" aria-hidden="true">B</span> Bekalin</a>
        <ThemeToggle />
      </div>

      <form class="auth-box" @submit.prevent="submit">
        <h1 id="auth-title">Selamat datang di Bekalin</h1>
        <p class="muted">Masuk dengan akun yang diberikan pemilik usaha.</p>

        <label for="username">Nama pengguna</label>
        <input id="username" v-model="username" autocomplete="username" required autofocus placeholder="mis. rina" />

        <label for="password">Kata sandi</label>
        <div class="pw">
          <input id="password" v-model="password" :type="show ? 'text' : 'password'" autocomplete="current-password" required placeholder="Masukkan kata sandi" />
          <button type="button" class="pw-toggle" :aria-pressed="show" :aria-label="show ? 'Sembunyikan sandi' : 'Tampilkan sandi'" @click="show = !show">
            {{ show ? 'Sembunyikan' : 'Lihat' }}
          </button>
        </div>

        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button class="btn block auth-submit" type="submit" :disabled="busy">{{ busy ? 'Masuk…' : 'Masuk' }}</button>
        <p class="auth-help">Lupa kata sandi? Minta pemilik usaha menyetel yang baru di halaman Pengguna.</p>
      </form>

      <p class="auth-foot">Bekalin oleh <a href="https://hellobolo.id/">Bolo Technology</a> · <a href="/">Beranda</a></p>
    </section>

    <aside class="auth-art" aria-label="Ringkasan Bekalin">
      <div class="art-cards" aria-hidden="true">
        <div class="art-card art-a">
          <p class="art-k">Porsi besok</p>
          <p class="art-v">128</p>
          <div class="art-row"><span>Sarapan Harian</span><b>84</b></div>
          <div class="art-bar"><i style="width: 66%"></i></div>
          <div class="art-row"><span>Bekal Siang</span><b>44</b></div>
          <div class="art-bar"><i style="width: 34%"></i></div>
        </div>
        <div class="art-card art-b">
          <p class="art-k">Daftar belanja</p>
          <div class="art-row"><span>Beras</span><b>750 g</b></div>
          <div class="art-row"><span>Telur</span><b>13 pcs</b></div>
          <div class="art-row"><span>Ayam</span><b>2.400 g</b></div>
          <p class="art-tag">Pasar Induk</p>
        </div>
        <div class="art-card art-c">
          <p class="art-k">Rute 06.00-08.00</p>
          <div class="art-row"><span>Selatan</span><b>12 kotak</b></div>
          <div class="art-bar"><i style="width: 75%"></i></div>
          <p class="art-tag ok">9 dari 12 terkirim</p>
        </div>
      </div>
      <div class="art-text" aria-live="polite">
        <span class="art-logo" aria-hidden="true">B</span>
        <h2>{{ slides[slide].title }}</h2>
        <p>{{ slides[slide].text }}</p>
      </div>
      <div class="art-dots" aria-hidden="true"><i v-for="(_, i) in slides" :key="i" :class="{ on: i === slide }" /></div>
      <p class="art-note">Contoh tampilan dengan data ilustrasi.</p>
    </aside>
  </div>
</template>
