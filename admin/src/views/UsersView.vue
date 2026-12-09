<script setup lang="ts">
import { reactive, ref } from 'vue'
import { ApiError, api } from '../api'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { session } from '../session'
import { useLoad } from '../useLoad'

interface AppUser { id: number; username: string; role: string; active: boolean; locked: boolean }

const ROLE: Record<string, string> = { owner: 'Pemilik', admin: 'Admin', cook: 'Juru masak', courier: 'Kurir' }
const { data, loading, error, reload } = useLoad(() => api.get<AppUser[]>('/users'))
const problem = ref('')
const notice = ref('')
const busy = ref(false)
const fail = (e: unknown, fallback: string) => (problem.value = e instanceof ApiError ? e.message : fallback)

const form = reactive({ username: '', role: 'admin', password: '' })
async function create() {
  problem.value = notice.value = ''
  try {
    await api.post('/users', { ...form })
    notice.value = `Pengguna ${form.username} dibuat. Sampaikan kata sandinya lewat jalur aman.`
    Object.assign(form, { username: '', role: 'admin', password: '' })
    await reload()
  } catch (e) {
    fail(e, 'Gagal membuat pengguna.')
  }
}

type Dialog =
  | { kind: 'role'; user: AppUser; role: string }
  | { kind: 'password'; user: AppUser; password: string }
  | { kind: 'toggle'; user: AppUser }
  | { kind: 'revoke'; user: AppUser }
const dialog = ref<Dialog | null>(null)
const isSelf = (u: AppUser) => u.id === session.user?.id

async function submit() {
  const d = dialog.value
  if (!d) return
  busy.value = true
  problem.value = notice.value = ''
  try {
    if (d.kind === 'role') {
      await api.patch(`/users/${d.user.id}`, { role: d.role })
      notice.value = `Peran ${d.user.username} menjadi ${ROLE[d.role]}. Sesi lamanya dicabut.`
    } else if (d.kind === 'password') {
      await api.post(`/users/${d.user.id}/password`, { password: d.password })
      notice.value = `Kata sandi ${d.user.username} diganti, akun dibuka kuncinya, dan sesi lamanya dicabut.`
    } else if (d.kind === 'toggle') {
      await api.patch(`/users/${d.user.id}`, { active: !d.user.active })
      notice.value = `${d.user.username} ${d.user.active ? 'dinonaktifkan' : 'diaktifkan kembali'}.`
    } else {
      await api.post(`/users/${d.user.id}/revoke`)
      notice.value = `${d.user.username} dikeluarkan dari semua perangkat.`
    }
    dialog.value = null
    await reload()
  } catch (e) {
    fail(e, 'Gagal menyimpan.')
    dialog.value = null
  } finally {
    busy.value = false
  }
}

async function unlock(u: AppUser) {
  problem.value = notice.value = ''
  try {
    await api.post(`/users/${u.id}/unlock`)
    notice.value = `Kunci akun ${u.username} dibuka.`
    await reload()
  } catch (e) {
    fail(e, 'Gagal membuka kunci.')
  }
}
</script>

<template>
  <header class="page-head"><div><h1>Pengguna</h1><p class="muted">Siapa yang boleh masuk ke panel dan apa perannya. Perubahan peran atau status langsung mencabut sesi yang sedang berjalan.</p></div></header>
  <p v-if="error || problem" class="error" role="alert">{{ error || problem }}</p>
  <p v-if="notice" class="ok" role="status">{{ notice }}</p>

  <section class="card table-card">
    <table>
      <thead><tr><th>Nama pengguna</th><th>Peran</th><th>Status</th><th></th></tr></thead>
      <tbody>
        <tr v-for="u in data ?? []" :key="u.id">
          <td>{{ u.username }}<span v-if="isSelf(u)" class="muted"> (Anda)</span></td>
          <td>{{ ROLE[u.role] }}</td>
          <td>
            <span class="pill" :class="u.active ? 's-confirmed' : 's-skipped'">{{ u.active ? 'Aktif' : 'Nonaktif' }}</span>
            <span v-if="u.locked" class="pill s-released"> Terkunci</span>
          </td>
          <td class="actions">
            <button v-if="!isSelf(u)" type="button" class="btn ghost" @click="dialog = { kind: 'role', user: u, role: u.role }">Ubah peran</button>
            <button type="button" class="btn ghost" @click="dialog = { kind: 'password', user: u, password: '' }">Setel sandi</button>
            <button v-if="u.locked" type="button" class="btn ghost" @click="unlock(u)">Buka kunci</button>
            <button v-if="!isSelf(u)" type="button" class="btn ghost" @click="dialog = { kind: 'revoke', user: u }">Keluarkan</button>
            <button v-if="!isSelf(u)" type="button" class="btn ghost" @click="dialog = { kind: 'toggle', user: u }">{{ u.active ? 'Nonaktifkan' : 'Aktifkan' }}</button>
          </td>
        </tr>
        <tr v-if="!loading && !(data ?? []).length"><td colspan="4" class="empty">Belum ada pengguna.</td></tr>
      </tbody>
    </table>
  </section>

  <section class="card">
    <h2>Pengguna baru</h2>
    <form class="inline-form" @submit.prevent="create">
      <div><label for="uname">Nama pengguna</label><input id="uname" v-model="form.username" required pattern="[a-z0-9][a-z0-9._\-]{2,39}" placeholder="huruf kecil, angka, titik" /></div>
      <div><label for="urole">Peran</label><select id="urole" v-model="form.role"><option v-for="(l, k) in ROLE" :key="k" :value="k">{{ l }}</option></select></div>
      <div><label for="upass">Kata sandi awal (min. 10 karakter)</label><input id="upass" v-model="form.password" type="password" required minlength="10" autocomplete="new-password" /></div>
      <button class="btn" type="submit">Buat pengguna</button>
    </form>
  </section>

  <ConfirmDialog
    v-if="dialog"
    :title="{ role: 'Ubah peran', password: 'Setel kata sandi', toggle: dialog.kind === 'toggle' && dialog.user.active ? 'Nonaktifkan akun' : 'Aktifkan akun', revoke: 'Keluarkan dari semua perangkat' }[dialog.kind] + ' ' + dialog.user.username"
    confirm-label="Lanjutkan"
    :danger="dialog.kind === 'toggle' && dialog.user.active"
    :busy="busy"
    @confirm="submit"
    @cancel="dialog = null"
  >
    <template v-if="dialog.kind === 'role'">
      <label for="drole">Peran baru</label>
      <select id="drole" v-model="dialog.role"><option v-for="(l, k) in ROLE" :key="k" :value="k">{{ l }}</option></select>
      <p class="muted">Sesi {{ dialog.user.username }} yang sedang berjalan dicabut, jadi mereka harus masuk lagi.</p>
    </template>
    <template v-else-if="dialog.kind === 'password'">
      <label for="dpass">Kata sandi baru (min. 10 karakter)</label>
      <input id="dpass" v-model="dialog.password" type="password" minlength="10" autocomplete="new-password" />
      <p class="muted">Akun dibuka kuncinya dan semua sesi lamanya dicabut. Sampaikan kata sandinya lewat jalur aman.</p>
    </template>
    <p v-else-if="dialog.kind === 'toggle'">{{ dialog.user.active ? 'Akun tidak bisa masuk lagi dan sesinya dicabut. Riwayat dan audit tetap ada.' : 'Akun bisa masuk lagi dengan kata sandinya.' }}</p>
    <p v-else>Semua sesi {{ dialog.user.username }} di semua perangkat berakhir. Kata sandinya tidak berubah.</p>
  </ConfirmDialog>
</template>
