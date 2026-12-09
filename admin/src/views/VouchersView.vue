<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ApiError, api } from '../api'
import { dateID, dateTimeID, rupiah } from '../format'
import { session } from '../session'
import { useLoad } from '../useLoad'

interface Voucher {
  id: number; code: string; kind: string; value: number; max_bonus: number | null; min_topup: number
  valid_from: string | null; valid_until: string | null; usage_cap: number | null; active: boolean; used: number; bonus_total: number
}
interface Referral { referrer: string; referred: string; created_at: string; rewarded: boolean; reward: number | null }

const isOwner = computed(() => session.user?.role === 'owner')
const vouchers = useLoad(() => api.get<Voucher[]>('/vouchers'))
const referrals = useLoad(() => api.get<Referral[]>('/referrals'))
const problem = ref('')
const notice = ref('')
const fail = (e: unknown, fallback: string) => (problem.value = e instanceof ApiError ? e.message : fallback)

const form = reactive({ code: '', kind: 'fixed', value: null as number | null, max_bonus: null as number | null, min_topup: 0, valid_from: '', valid_until: '', usage_cap: null as number | null })
const describe = (v: Voucher) => (v.kind === 'fixed' ? `Bonus ${rupiah(v.value)}` : `Bonus ${v.value}%${v.max_bonus ? ` (maks ${rupiah(v.max_bonus)})` : ''}`)

async function create() {
  problem.value = notice.value = ''
  try {
    await api.post('/vouchers', {
      code: form.code, kind: form.kind, value: form.value, max_bonus: form.kind === 'percent' ? form.max_bonus : null,
      min_topup: form.min_topup || 0, valid_from: form.valid_from || null, valid_until: form.valid_until || null, usage_cap: form.usage_cap || null,
    })
    notice.value = `Voucher ${form.code.toUpperCase()} dibuat.`
    Object.assign(form, { code: '', kind: 'fixed', value: null, max_bonus: null, min_topup: 0, valid_from: '', valid_until: '', usage_cap: null })
    await vouchers.reload()
  } catch (e) {
    fail(e, 'Gagal membuat voucher.')
  }
}

async function toggle(v: Voucher) {
  problem.value = notice.value = ''
  try {
    await api.patch(`/vouchers/${v.id}`, { active: !v.active })
    await vouchers.reload()
  } catch (e) {
    fail(e, 'Gagal menyimpan.')
  }
}
</script>

<template>
  <header class="page-head"><div><h1>Voucher dan referral</h1><p class="muted">Voucher menambah saldo gratis saat pelanggan mengisi saldo. Harga pesanan tidak berubah, dan biayanya tercatat sebagai biaya promo.</p></div></header>
  <p v-if="vouchers.error.value || referrals.error.value || problem" class="error" role="alert">{{ vouchers.error.value || referrals.error.value || problem }}</p>
  <p v-if="notice" class="ok" role="status">{{ notice }}</p>

  <section class="card table-card">
    <h2>Voucher</h2>
    <table>
      <thead><tr><th>Kode</th><th>Bonus</th><th class="num">Min. isi saldo</th><th>Berlaku</th><th class="num">Terpakai</th><th class="num">Biaya</th><th>Status</th><th v-if="isOwner"></th></tr></thead>
      <tbody>
        <tr v-for="v in vouchers.data.value ?? []" :key="v.id">
          <td>{{ v.code }}</td><td>{{ describe(v) }}</td><td class="num">{{ rupiah(v.min_topup) }}</td>
          <td>{{ v.valid_from ? dateID(v.valid_from) : 'sekarang' }} – {{ v.valid_until ? dateID(v.valid_until) : 'tanpa batas' }}</td>
          <td class="num">{{ v.used }}<template v-if="v.usage_cap"> / {{ v.usage_cap }}</template></td><td class="num">{{ rupiah(v.bonus_total) }}</td>
          <td><span class="pill" :class="v.active ? 's-confirmed' : 's-skipped'">{{ v.active ? 'Aktif' : 'Nonaktif' }}</span></td>
          <td v-if="isOwner" class="actions"><button type="button" class="btn ghost" @click="toggle(v)">{{ v.active ? 'Nonaktifkan' : 'Aktifkan' }}</button></td>
        </tr>
        <tr v-if="!vouchers.loading.value && !(vouchers.data.value ?? []).length"><td colspan="8" class="empty">Belum ada voucher.</td></tr>
      </tbody>
    </table>
  </section>

  <section v-if="isOwner" class="card">
    <h2>Voucher baru</h2>
    <form class="inline-form" @submit.prevent="create">
      <div><label for="vcode">Kode</label><input id="vcode" v-model="form.code" required pattern="[A-Za-z0-9]{3,30}" placeholder="HEMAT10" /></div>
      <div><label for="vkind">Jenis bonus</label><select id="vkind" v-model="form.kind"><option value="fixed">Nominal tetap (Rp)</option><option value="percent">Persen dari isi saldo</option></select></div>
      <div><label for="vvalue">{{ form.kind === 'fixed' ? 'Bonus (Rp)' : 'Persen' }}</label><input id="vvalue" v-model.number="form.value" type="number" min="1" :max="form.kind === 'percent' ? 100 : undefined" required /></div>
      <div v-if="form.kind === 'percent'"><label for="vmax">Bonus maksimal (Rp)</label><input id="vmax" v-model.number="form.max_bonus" type="number" min="1" /></div>
      <div><label for="vmin">Minimal isi saldo (Rp)</label><input id="vmin" v-model.number="form.min_topup" type="number" min="0" /></div>
      <div><label for="vfrom">Berlaku dari</label><input id="vfrom" v-model="form.valid_from" type="date" /></div>
      <div><label for="vuntil">Berlaku sampai</label><input id="vuntil" v-model="form.valid_until" type="date" /></div>
      <div><label for="vcap">Kuota total pemakaian</label><input id="vcap" v-model.number="form.usage_cap" type="number" min="1" placeholder="tanpa batas" /></div>
      <button class="btn" type="submit">Buat voucher</button>
    </form>
    <p class="muted">Aturan tetap: satu kali per pelanggan dan satu voucher per isi saldo (tidak ditumpuk).</p>
  </section>

  <section class="card table-card">
    <h2>Referral</h2>
    <table>
      <thead><tr><th>Pengajak</th><th>Teman</th><th>Sejak</th><th>Hadiah</th></tr></thead>
      <tbody>
        <tr v-for="r in referrals.data.value ?? []" :key="r.created_at + r.referred">
          <td>{{ r.referrer }}</td><td>{{ r.referred }}</td><td>{{ dateTimeID(r.created_at) }}</td>
          <td><span class="pill" :class="r.rewarded ? 's-confirmed' : 's-placed'">{{ r.rewarded ? `Cair ${rupiah(r.reward ?? 0)}` : 'Menunggu kiriman pertama' }}</span></td>
        </tr>
        <tr v-if="!referrals.loading.value && !(referrals.data.value ?? []).length"><td colspan="4" class="empty">Belum ada referral.</td></tr>
      </tbody>
    </table>
  </section>
</template>
