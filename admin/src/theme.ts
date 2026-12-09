import { ref } from 'vue'

export type Theme = 'auto' | 'light' | 'dark'
export const THEME_KEY = 'bekalin-theme'
export const THEME_LABEL: Record<Theme, string> = { auto: 'Otomatis', light: 'Terang', dark: 'Gelap' }
const ORDER: Theme[] = ['auto', 'light', 'dark']

function read(): Theme {
  try {
    const v = localStorage.getItem(THEME_KEY)
    return v === 'light' || v === 'dark' ? v : 'auto'
  } catch {
    return 'auto' // penyimpanan diblokir: ikuti sistem
  }
}

export const theme = ref<Theme>(read())

/** Pasang tema ke <html>. Otomatis = tanpa atribut, jadi CSS mengikuti pengaturan sistem. */
export function applyTheme(t: Theme = theme.value) {
  const root = document.documentElement
  if (t === 'auto') root.removeAttribute('data-theme')
  else root.setAttribute('data-theme', t)
}

export function setTheme(t: Theme) {
  theme.value = t
  try {
    if (t === 'auto') localStorage.removeItem(THEME_KEY)
    else localStorage.setItem(THEME_KEY, t)
  } catch {
    /* tidak bisa menyimpan; pilihan hanya berlaku di sesi ini */
  }
  applyTheme(t)
}

export const nextTheme = (t: Theme): Theme => ORDER[(ORDER.indexOf(t) + 1) % ORDER.length]
export const cycleTheme = () => setTheme(nextTheme(theme.value))
