import { beforeEach, describe, expect, it } from 'vitest'
import { THEME_KEY, applyTheme, cycleTheme, nextTheme, setTheme, theme } from './theme'

beforeEach(() => {
  localStorage.clear()
  document.documentElement.removeAttribute('data-theme')
  setTheme('auto')
})

describe('tema', () => {
  it('urutan ganti: otomatis, terang, gelap, lalu kembali ke otomatis', () => {
    expect(nextTheme('auto')).toBe('light')
    expect(nextTheme('light')).toBe('dark')
    expect(nextTheme('dark')).toBe('auto')
  })
  it('terang dan gelap dipasang ke html dan disimpan; otomatis menghapus keduanya', () => {
    setTheme('dark')
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    expect(localStorage.getItem(THEME_KEY)).toBe('dark')
    setTheme('auto')
    expect(document.documentElement.hasAttribute('data-theme')).toBe(false)
    expect(localStorage.getItem(THEME_KEY)).toBeNull()
  })
  it('cycleTheme berjalan melalui tiga pilihan', () => {
    cycleTheme()
    expect(theme.value).toBe('light')
    cycleTheme()
    expect(theme.value).toBe('dark')
    cycleTheme()
    expect(theme.value).toBe('auto')
  })
  it('applyTheme tanpa argumen memakai pilihan yang sedang aktif', () => {
    theme.value = 'light'
    applyTheme()
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
  })
})
