<script setup lang="ts">
defineProps<{ label: string; value: string; hint?: string; tone: 'teal' | 'blue' | 'pink' }>()
</script>

<template>
  <section class="kpi" :class="`kpi-${tone}`">
    <h3>{{ label }}</h3>
    <p class="kpi-value">{{ value }}</p>
    <p v-if="hint" class="kpi-hint">{{ hint }}</p>
    <div class="kpi-chart"><slot /></div>
  </section>
</template>
