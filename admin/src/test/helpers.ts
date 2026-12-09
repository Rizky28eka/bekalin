import { vi } from 'vitest'

type Reply = { status?: number; body?: unknown } | (() => { status?: number; body?: unknown } | Promise<never>)
export interface Call { method: string; path: string; body: unknown; headers: Record<string, string> }

/** Pasang fetch palsu. Kunci: "METHOD /jalur" (tanpa awalan /api, tanpa query). */
export function mockFetch(routes: Record<string, Reply>) {
  const calls: Call[] = []
  const fn = vi.fn(async (url: string, init: RequestInit = {}) => {
    const path = url.replace(/^\/api/, '')
    const method = init.method ?? 'GET'
    calls.push({
      method,
      path,
      body: init.body ? JSON.parse(String(init.body)) : undefined,
      headers: (init.headers ?? {}) as Record<string, string>,
    })
    const key = `${method} ${path.split('?')[0]}`
    const route = routes[key]
    if (!route) throw new Error(`rute tidak dimock: ${key}`)
    const reply = typeof route === 'function' ? await route() : route
    const status = reply.status ?? 200
    return { ok: status < 400, status, json: async () => reply.body ?? {} } as Response
  })
  vi.stubGlobal('fetch', fn)
  return { calls, fn }
}

export const settle = async () => {
  await flush()
  await flush()
}

export const flush = () => new Promise((resolve) => setTimeout(resolve, 0))
