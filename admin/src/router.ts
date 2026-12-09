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
  { path: '/produksi', name: 'production', component: () => import('./views/ProductionView.vue'), meta: { extra: ['cook'] } },
  { path: '/bahan', name: 'ingredients', component: () => import('./views/IngredientsView.vue'), meta: { extra: ['cook'] } },
  { path: '/rute', name: 'route', component: () => import('./views/RouteView.vue'), meta: { extra: ['courier'] } },
  { path: '/zona', name: 'zones', component: () => import('./views/ZonesView.vue') },
  { path: '/pembayaran', name: 'payments', component: () => import('./views/PaymentsView.vue') },
  { path: '/laporan', name: 'reports', component: () => import('./views/ReportsView.vue') },
  { path: '/voucher', name: 'vouchers', component: () => import('./views/VouchersView.vue') },
  { path: '/paket', name: 'plans', component: () => import('./views/PlansView.vue') },
  { path: '/pengguna', name: 'users', component: () => import('./views/UsersView.vue'), meta: { roles: ['owner'] } },
  { path: '/audit', name: 'audit', component: () => import('./views/AuditView.vue'), meta: { roles: ['owner'] } },
  { path: '/tanpa-akses', name: 'no-access', component: () => import('./views/NoAccessView.vue'), meta: { anyUser: true } },
  { path: '/:rest(.*)*', redirect: '/' },
]

export function makeRouter(history: RouterHistory = createWebHistory(import.meta.env.BASE_URL)) {
  const router = createRouter({ history, routes })
  router.beforeEach(async (to) => {
    if (!session.ready) await loadSession()
    const isPublic = to.meta.public === true
    if (!session.user) return isPublic ? true : { name: 'login' }
    const role = session.user.role
    const home = canUsePanel() ? 'dashboard' : role === 'cook' ? 'production' : role === 'courier' ? 'route' : 'no-access'
    if (isPublic) return { name: home }
    if (to.meta.anyUser) return true
    if (!canUsePanel()) return (to.meta.extra as string[] | undefined)?.includes(role) ? true : { name: home }
    const roles = to.meta.roles as string[] | undefined
    if (roles && !roles.includes(session.user.role)) return { name: 'dashboard' }
    return true
  })
  return router
}
