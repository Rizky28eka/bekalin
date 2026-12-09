import { createRouter, createWebHistory, type RouterHistory } from 'vue-router'
import { canUsePanel, loadSession, session } from './session'

export const routes = [
  { path: '/masuk', name: 'login', component: () => import('./views/LoginView.vue'), meta: { public: true } },
  { path: '/', name: 'dashboard', component: () => import('./views/DashboardView.vue') },
  { path: '/pelanggan', name: 'customers', component: () => import('./views/CustomersView.vue') },
  { path: '/pelanggan/:id', name: 'customer', component: () => import('./views/CustomerDetailView.vue'), props: true },
  { path: '/pesanan', name: 'orders', component: () => import('./views/OrdersView.vue') },
  { path: '/percakapan', name: 'conversations', component: () => import('./views/ConversationsView.vue') },
  { path: '/langganan', name: 'subscriptions', component: () => import('./views/SubscriptionsView.vue') },
  { path: '/hari-libur', name: 'closures', component: () => import('./views/ClosuresView.vue') },
  { path: '/paket', name: 'plans', component: () => import('./views/PlansView.vue') },
  { path: '/audit', name: 'audit', component: () => import('./views/AuditView.vue'), meta: { roles: ['owner'] } },
  { path: '/tanpa-akses', name: 'no-access', component: () => import('./views/NoAccessView.vue'), meta: { anyUser: true } },
  { path: '/:rest(.*)*', redirect: '/' },
]

export function makeRouter(history: RouterHistory = createWebHistory()) {
  const router = createRouter({ history, routes })
  router.beforeEach(async (to) => {
    if (!session.ready) await loadSession()
    const isPublic = to.meta.public === true
    if (!session.user) return isPublic ? true : { name: 'login' }
    if (isPublic) return canUsePanel() ? { name: 'dashboard' } : { name: 'no-access' }
    if (to.meta.anyUser) return true
    if (!canUsePanel()) return { name: 'no-access' }
    const roles = to.meta.roles as string[] | undefined
    if (roles && !roles.includes(session.user.role)) return { name: 'dashboard' }
    return true
  })
  return router
}
