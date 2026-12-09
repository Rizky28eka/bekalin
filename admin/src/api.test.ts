import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, setUnauthorizedHandler } from './api'
import { mockFetch } from './test/helpers'

afterEach(() => {
  vi.unstubAllGlobals()
  setUnauthorizedHandler(null)
})

describe('api', () => {
  it('mengirim header panel dan JSON', async () => {
    const { calls } = mockFetch({ 'POST /x': { body: { ok: true } } })
    await api.post('/x', { a: 1 })
    expect(calls[0].headers['X-Requested-With']).toBe('bekalin-panel')
    expect(calls[0].headers['Content-Type']).toBe('application/json')
    expect(calls[0].body).toEqual({ a: 1 })
  })

  it('mengubah galat validasi FastAPI menjadi kalimat ramah', async () => {
    mockFetch({ 'POST /x': { status: 422, body: { detail: [{ loc: ['body', 'amount'], msg: 'x' }] } } })
    await expect(api.post('/x', {})).rejects.toMatchObject({ status: 422, message: expect.stringContaining('Isian') })
  })

  it('memakai detail teks dari server', async () => {
    mockFetch({ 'GET /x': { status: 409, body: { detail: 'batas jam belum tiba' } } })
    await expect(api.get('/x')).rejects.toThrow('batas jam belum tiba')
  })

  it('melaporkan koneksi putus tanpa membocorkan galat mentah', async () => {
    mockFetch({ 'GET /x': () => Promise.reject(new TypeError('Failed to fetch')) as Promise<never> })
    const error = (await api.get('/x').catch((e: unknown) => e)) as ApiError
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(0)
    expect(error.message).toContain('terhubung')
  })

  it('401 di luar halaman masuk memicu penangan keluar, 401 saat login tidak', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    mockFetch({ 'GET /dashboard': { status: 401, body: {} }, 'POST /auth/login': { status: 401, body: { detail: 'salah' } } })
    await api.get('/dashboard').catch(() => {})
    expect(handler).toHaveBeenCalledTimes(1)
    await api.post('/auth/login', {}).catch(() => {})
    expect(handler).toHaveBeenCalledTimes(1)
  })
})
