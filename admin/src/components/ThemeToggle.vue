<script setup lang="ts">
import { THEME_LABEL, cycleTheme, nextTheme, theme } from '../theme'
</script>

<template>
  <button type="button" class="theme-btn" :aria-label="`Tema: ${THEME_LABEL[theme]}. Ketuk untuk ganti ke ${THEME_LABEL[nextTheme(theme)]}`" @click="cycleTheme">
    Tema: {{ THEME_LABEL[theme] }}
  </button>
</template>
