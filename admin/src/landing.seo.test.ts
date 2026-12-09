import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

// Menjaga SEO landing publik dan memastikan panel tidak diindeks.
const landing = (f: string) => resolve(__dirname, '../../landing', f)
const html = readFileSync(landing('index.html'), 'utf8')
const meta = (re: RegExp) => html.match(re)?.[1] ?? ''

describe('SEO landing', () => {
  it('judul dan deskripsi dalam batas yang aman untuk hasil pencarian', () => {
    const title = meta(/<title>(.*?)<\/title>/)
    const description = meta(/<meta name="description" content="(.*?)"/)
    expect(title.length).toBeGreaterThan(20)
    expect(title.length).toBeLessThanOrEqual(60)
    expect(description.length).toBeGreaterThanOrEqual(70)
    expect(description.length).toBeLessThanOrEqual(160)
  })
  it('punya satu h1, bahasa Indonesia, canonical, dan boleh diindeks', () => {
    expect(html.match(/<h1[ >]/g)).toHaveLength(1)
    expect(html).toContain('<html lang="id">')
    expect(meta(/<link rel="canonical" href="(.*?)"/)).toBe('https://bekalin.hellobolo.id/')
    expect(meta(/<meta name="robots" content="(.*?)"/)).toContain('index')
    expect(meta(/<meta name="robots" content="(.*?)"/)).not.toContain('noindex')
  })
  it('punya Open Graph dan Twitter card dengan gambar yang ada', () => {
    for (const p of ['og:title', 'og:description', 'og:url', 'og:image', 'og:type']) expect(html).toContain(`property="${p}"`)
    expect(html).toContain('name="twitter:card" content="summary_large_image"')
    expect(existsSync(landing('og.png'))).toBe(true)
    expect(readFileSync(landing('og.png')).subarray(1, 4).toString()).toBe('PNG')
  })
  it('data terstruktur berupa JSON sah dan FAQ cocok dengan yang tampil', () => {
    const raw = html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)?.[1] ?? ''
    const data = JSON.parse(raw)
    const types = data['@graph'].map((n: { '@type': string }) => n['@type'])
    expect(types).toEqual(expect.arrayContaining(['SoftwareApplication', 'Organization', 'WebSite', 'FAQPage']))
    const faq = data['@graph'].find((n: { '@type': string }) => n['@type'] === 'FAQPage')
    for (const q of faq.mainEntity) expect(html).toContain(`<summary>${q.name}</summary>`)
  })
  it('robots.txt melarang panel, API, dan webhook, dan menunjuk ke sitemap', () => {
    const robots = readFileSync(landing('robots.txt'), 'utf8')
    for (const path of ['/panel/', '/api/', '/webhooks/']) expect(robots).toContain(`Disallow: ${path}`)
    expect(robots).toContain('Sitemap: https://bekalin.hellobolo.id/sitemap.xml')
    expect(readFileSync(landing('sitemap.xml'), 'utf8')).toContain('<loc>https://bekalin.hellobolo.id/</loc>')
  })
  it('semua gambar dan tautan internal merujuk berkas yang ada', () => {
    for (const f of ['style.css', 'favicon.svg', 'og.png', 'robots.txt', 'sitemap.xml']) expect(existsSync(landing(f))).toBe(true)
  })
})

describe('panel tidak diindeks', () => {
  it('index.html panel memakai noindex', () => {
    const panel = readFileSync(resolve(__dirname, '../index.html'), 'utf8')
    expect(panel).toMatch(/<meta name="robots" content="noindex/)
  })
  it('nginx menambahkan X-Robots-Tag untuk panel, API, dan webhook', () => {
    const nginx = readFileSync(resolve(__dirname, '../../deploy/nginx-bekalin.conf'), 'utf8')
    const proxy = readFileSync(resolve(__dirname, '../../deploy/bekalin-proxy.conf'), 'utf8')
    expect(nginx.match(/X-Robots-Tag "noindex/g)?.length).toBeGreaterThanOrEqual(2)
    expect(proxy).toContain('X-Robots-Tag "noindex')
  })
})
