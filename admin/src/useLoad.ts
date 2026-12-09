import { onMounted, ref, type Ref } from 'vue'
import { ApiError } from './api'

/** Muat data dengan status memuat dan galat yang ramah. `reload` aman dipanggil berulang. */
export function useLoad<T>(fetcher: () => Promise<T>): {
  data: Ref<T | null>
  loading: Ref<boolean>
  error: Ref<string>
  reload: () => Promise<void>
} {
  const data = ref(null) as Ref<T | null>
  const loading = ref(true)
  const error = ref('')
  let ticket = 0

  async function reload() {
    const mine = ++ticket
    loading.value = true
    error.value = ''
    try {
      const result = await fetcher()
      if (mine === ticket) data.value = result // abaikan balasan lama bila ada permintaan yang lebih baru
    } catch (e) {
      if (mine === ticket) error.value = e instanceof ApiError ? e.message : 'Gagal memuat data.'
    } finally {
      if (mine === ticket) loading.value = false
    }
  }
  onMounted(reload)
  return { data, loading, error, reload }
}
