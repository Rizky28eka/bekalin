<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ApiError, api } from '../api'
import ConfirmDialog from '../components/ConfirmDialog.vue'
import { session } from '../session'
import { useLoad } from '../useLoad'

interface Ingredient { id: number; name: string; unit: string; supplier: string | null; stock: number; active: boolean }
interface Line { ingredient_id: number; name?: string; unit?: string; quantity: number; waste_percent: number }
interface Recipe { plan_id: number; code: string; name: string; active: boolean; safety_margin_percent: number; lines: Line[] }

const isOwner = computed(() => session.user?.role === 'owner')
const canCount = computed(() => session.user?.role === 'owner' || session.user?.role === 'cook')
const ingredients = useLoad(() => api.get<Ingredient[]>('/ingredients'))
const recipes = useLoad(() => api.get<Recipe[]>('/recipes'))
const problem = ref('')
const notice = ref('')

const unitOf = (id: number) => (ingredients.data.value ?? []).find((i) => i.id === id)?.unit ?? ''
const fail = (e: unknown, fallback: string) => (problem.value = e instanceof ApiError ? e.message : fallback)

// ---- bahan baru (pemilik) ----
const form = reactive({ name: '', unit: 'g', supplier: '', stock: 0 })
async function createIngredient() {
  problem.value = notice.value = ''
  try {
    await api.post('/ingredients', { name: form.name, unit: form.unit, supplier: form.supplier || null, stock: form.stock })
    Object.assign(form, { name: '', unit: 'g', supplier: '', stock: 0 })
    await ingredients.reload()
  } catch (e) {
    fail(e, 'Gagal menambah bahan.')
  }
}

// ---- hitung ulang stok (pemilik dan juru masak) ----
const count = ref<{ item: Ingredient; stock: number | null; reason: string } | null>(null)
const busy = ref(false)
async function saveStock() {
  if (!count.value || count.value.stock === null) return
  busy.value = true
  try {
    await api.post(`/ingredients/${count.value.item.id}/stock`, { stock: count.value.stock, reason: count.value.reason })
    notice.value = `Stok ${count.value.item.name} diperbarui.`
    count.value = null
    await ingredients.reload()
  } catch (e) {
    fail(e, 'Gagal menyimpan stok.')
    count.value = null
  } finally {
    busy.value = false
  }
}

// ---- resep per paket ----
const selected = ref<number | null>(null)
watch(
  () => recipes.data.value,
  (rows) => {
    if (rows?.length && !rows.some((r) => r.plan_id === selected.value)) selected.value = rows[0].plan_id
  },
)
const recipe = computed(() => recipes.data.value?.find((r) => r.plan_id === selected.value) ?? null)
const draft = ref<Line[]>([])
const margin = ref(0)
watch(recipe, (r) => {
  draft.value = r ? r.lines.map((l) => ({ ...l })) : []
  margin.value = r?.safety_margin_percent ?? 0
}, { immediate: true })

const unused = computed(() => (ingredients.data.value ?? []).filter((i) => i.active && !draft.value.some((l) => l.ingredient_id === i.id)))
const pick = ref<number | null>(null)
function addLine() {
  if (pick.value === null) return
  draft.value.push({ ingredient_id: pick.value, quantity: 1, waste_percent: 0 })
  pick.value = null
}
const nameOf = (id: number) => (ingredients.data.value ?? []).find((i) => i.id === id)?.name ?? '?'

async function saveRecipe() {
  if (!recipe.value) return
  problem.value = notice.value = ''
  try {
    const lines = draft.value.map(({ ingredient_id, quantity, waste_percent }) => ({ ingredient_id, quantity, waste_percent }))
    await api.put(`/plans/${recipe.value.plan_id}/recipe`, { lines })
    if (margin.value !== recipe.value.safety_margin_percent) {
      await api.patch(`/plans/${recipe.value.plan_id}`, { safety_margin_percent: margin.value })
    }
    notice.value = `Resep ${recipe.value.name} disimpan.`
    await recipes.reload()
  } catch (e) {
    fail(e, 'Gagal menyimpan resep.')
  }
}
</script>

<template>
  <header class="page-head"><div><h1>Bahan dan resep</h1><p class="muted">Takaran per porsi menentukan kebutuhan bahan dan daftar belanja di halaman Produksi.</p></div></header>
  <p v-if="ingredients.error.value || recipes.error.value || problem" class="error" role="alert">{{ ingredients.error.value || recipes.error.value || problem }}</p>
  <p v-if="notice" class="ok" role="status">{{ notice }}</p>

  <section class="card table-card">
    <h2>Stok bahan</h2>
    <table>
      <thead><tr><th>Bahan</th><th>Satuan</th><th>Pemasok</th><th class="num">Stok</th><th v-if="canCount"></th></tr></thead>
      <tbody>
        <tr v-for="i in ingredients.data.value ?? []" :key="i.id">
          <td>{{ i.name }}</td><td>{{ i.unit }}</td><td>{{ i.supplier ?? '–' }}</td><td class="num">{{ i.stock }}</td>
          <td v-if="canCount" class="actions"><button type="button" class="btn ghost" @click="count = { item: i, stock: i.stock, reason: '' }">Hitung ulang</button></td>
        </tr>
        <tr v-if="!ingredients.loading.value && !(ingredients.data.value ?? []).length"><td colspan="5" class="empty">Belum ada bahan.{{ isOwner ? ' Tambahkan di bawah.' : '' }}</td></tr>
      </tbody>
    </table>
  </section>

  <section v-if="isOwner" class="card">
    <h2>Bahan baru</h2>
    <form class="inline-form" @submit.prevent="createIngredient">
      <div><label for="iname">Nama</label><input id="iname" v-model="form.name" required maxlength="60" /></div>
      <div><label for="iunit">Satuan</label><select id="iunit" v-model="form.unit"><option value="g">gram (g)</option><option value="ml">mililiter (ml)</option><option value="pcs">buah (pcs)</option></select></div>
      <div><label for="isup">Pemasok</label><input id="isup" v-model="form.supplier" maxlength="60" /></div>
      <div><label for="istock">Stok awal</label><input id="istock" v-model.number="form.stock" type="number" min="0" step="1" /></div>
      <button class="btn" type="submit">Tambah bahan</button>
    </form>
  </section>

  <section class="card">
    <h2>Resep per paket</h2>
    <div class="toolbar">
      <label for="plan">Paket</label>
      <select id="plan" v-model="selected"><option v-for="r in recipes.data.value ?? []" :key="r.plan_id" :value="r.plan_id">{{ r.name }}</option></select>
    </div>
    <template v-if="recipe">
      <table>
        <thead><tr><th>Bahan</th><th class="num">Takaran per porsi</th><th class="num">Susut (%)</th><th v-if="isOwner"></th></tr></thead>
        <tbody>
          <tr v-for="(l, idx) in draft" :key="l.ingredient_id">
            <td>{{ l.name ?? nameOf(l.ingredient_id) }}</td>
            <td class="num"><template v-if="isOwner"><input v-model.number="l.quantity" class="narrow" type="number" min="1" step="1" :aria-label="`Takaran ${nameOf(l.ingredient_id)}`" /> </template><template v-else>{{ l.quantity }} </template>{{ l.unit ?? unitOf(l.ingredient_id) }}</td>
            <td class="num"><input v-if="isOwner" v-model.number="l.waste_percent" class="narrow" type="number" min="0" max="100" step="1" :aria-label="`Susut ${nameOf(l.ingredient_id)}`" /><template v-else>{{ l.waste_percent }}</template></td>
            <td v-if="isOwner" class="actions"><button type="button" class="btn ghost" @click="draft.splice(idx, 1)">Hapus</button></td>
          </tr>
          <tr v-if="!draft.length"><td colspan="4" class="empty">Resep ini belum punya bahan.</td></tr>
        </tbody>
      </table>
      <form v-if="isOwner" class="inline-form" @submit.prevent="saveRecipe">
        <div>
          <label for="pick">Tambah bahan</label>
          <select id="pick" v-model="pick" @change="addLine"><option :value="null" disabled>Pilih bahan…</option><option v-for="i in unused" :key="i.id" :value="i.id">{{ i.name }} ({{ i.unit }})</option></select>
        </div>
        <div><label for="margin">Margin aman paket (%)</label><input id="margin" v-model.number="margin" type="number" min="0" max="50" step="1" /></div>
        <button class="btn" type="submit">Simpan resep</button>
      </form>
      <p v-else class="muted">Margin aman: {{ recipe.safety_margin_percent }}%. Hanya pemilik yang bisa mengubah resep.</p>
    </template>
    <p v-else-if="!recipes.loading.value" class="empty">Belum ada paket.</p>
  </section>

  <ConfirmDialog v-if="count" :title="`Hitung ulang ${count.item.name}`" confirm-label="Simpan stok" :busy="busy" @confirm="saveStock" @cancel="count = null">
    <label for="cstock">Stok sekarang ({{ count.item.unit }})</label>
    <input id="cstock" v-model.number="count.stock" type="number" min="0" step="1" />
    <label for="creason">Alasan</label>
    <input id="creason" v-model="count.reason" maxlength="200" placeholder="mis. belanja masuk atau hasil hitung" />
  </ConfirmDialog>
</template>
