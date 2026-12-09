<script setup lang="ts">
import { nextTick, onMounted, ref } from 'vue'

defineProps<{ title: string; confirmLabel: string; busy?: boolean; danger?: boolean }>()
const emit = defineEmits<{ confirm: []; cancel: [] }>()
const panel = ref<HTMLElement | null>(null)

onMounted(async () => {
  await nextTick()
  panel.value?.querySelector<HTMLElement>('button[data-cancel]')?.focus()
})
</script>

<template>
  <div class="overlay" @keydown.esc="emit('cancel')" @click.self="emit('cancel')">
    <div ref="panel" class="dialog" role="dialog" aria-modal="true" :aria-label="title">
      <h2>{{ title }}</h2>
      <div class="dialog-body"><slot /></div>
      <div class="dialog-actions">
        <button type="button" class="btn ghost" data-cancel :disabled="busy" @click="emit('cancel')">Batal</button>
        <button type="button" class="btn" :class="{ danger }" :disabled="busy" data-confirm @click="emit('confirm')">
          {{ busy ? 'Memproses…' : confirmLabel }}
        </button>
      </div>
    </div>
  </div>
</template>
