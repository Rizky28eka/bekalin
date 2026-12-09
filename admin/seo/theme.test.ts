import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const landing = (f: string) => readFileSync(resolve(__dirname, '../../landing', f), 'utf8')

describe('tema landing', () => {
  const css = landing('style.css')
  it('punya palet terang dan gelap, otomatis lewat sistem dan eksplisit lewat atribut', () => {
    expect(css).toContain("@media (prefers-color-scheme: dark)")
    expect(css).toContain(":root[data-theme='dark']")
    expect(css).toContain(":root[data-theme='light']")
  })
  it('halaman memuat skrip tema sebelum gaya dan punya tombolnya', () => {
    const html = landing('index.html')
    expect(html.indexOf('/theme.js')).toBeGreaterThan(-1)
    expect(html.indexOf('/theme.js')).toBeLessThan(html.indexOf('/style.css'))
    expect(html).toContain('id="theme-btn"')
    expect(html).toContain('name="color-scheme" content="light dark"')
  })
  it('panel dan landing memakai kunci penyimpanan yang sama', () => {
    expect(landing('theme.js')).toContain("'bekalin-theme'")
    expect(readFileSync(resolve(__dirname, '../src/theme.ts'), 'utf8')).toContain("'bekalin-theme'")
    expect(readFileSync(resolve(__dirname, '../index.html'), 'utf8')).toContain('bekalin-theme')
  })
})
