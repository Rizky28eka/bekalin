<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ points: { label: string; value: number }[] }>()
const max = computed(() => Math.max(1, ...props.points.map((p) => p.value)))
</script>

<template>
  <div class="bars" role="img" :aria-label="`Grafik batang: ${points.map((p) => `${p.label} ${p.value}`).join(', ')}`">
    <div v-for="p in points" :key="p.label" class="bar-col">
      <div class="bar" :style="{ height: `${Math.max(6, (p.value / max) * 100)}%` }" :title="`${p.label}: ${p.value}`" />
      <span>{{ p.label }}</span>
    </div>
  </div>
</template>
