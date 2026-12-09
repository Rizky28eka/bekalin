import { reactive } from 'vue'
import { api } from './api'

export interface User {
  id: number
  username: string
  role: 'owner' | 'admin' | 'cook' | 'courier'
}

export const session = reactive({ user: null as User | null, ready: false })

export const PANEL_ROLES = ['owner', 'admin']

export const canUsePanel = () => !!session.user && PANEL_ROLES.includes(session.user.role)
/** Juru masak hanya membuka halaman dapur (produksi dan bahan); pemilik dan admin juga boleh. */
export const isCook = () => session.user?.role === 'cook'
export const isCourier = () => session.user?.role === 'courier'

export async function loadSession(): Promise<void> {
  try {
    session.user = await api.get<User>('/auth/me')
  } catch {
    session.user = null
  } finally {
    session.ready = true
  }
}

export async function login(username: string, password: string): Promise<void> {
  session.user = await api.post<User>('/auth/login', { username, password })
  session.ready = true
}

export async function logout(): Promise<void> {
  try {
    await api.post('/auth/logout')
  } finally {
    session.user = null
  }
}
