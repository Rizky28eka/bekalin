<script setup lang="ts">
import { computed, onMounted, onUnmounted } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import { setUnauthorizedHandler } from './api'
import AppShell from './components/AppShell.vue'
import { session } from './session'

const route = useRoute()
const router = useRouter()
const bare = computed(() => route.meta.public === true || route.name === 'no-access')

onMounted(() =>
  setUnauthorizedHandler(() => {
    session.user = null
    router.push({ name: 'login' })
  }),
)
onUnmounted(() => setUnauthorizedHandler(null))
</script>

<template>
  <RouterView v-if="bare" />
  <AppShell v-else />
</template>
