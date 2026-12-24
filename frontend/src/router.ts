import { createRouter, createWebHistory } from 'vue-router'
import { token } from './auth'
import { LEAVES } from './menu'
import { can, loadPerms, perms } from './session'
import LoginView from './views/LoginView.vue'

export function safeRedirect(r: unknown): string {
  if (typeof r === 'string' && r.startsWith('/') && !r.startsWith('//') && !r.startsWith('/\\') && !r.startsWith('/login')) return r
  return '/dashboard'
}

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/dashboard' },
    { path: '/login', component: LoginView, meta: { public: true, title: 'Đăng nhập' } },
    ...LEAVES.map((l) => ({ path: l.path, component: l.component as () => Promise<object>, meta: { title: l.label } })),
    { path: '/settings/roles/:id', component: () => import('./views/settings/SettingsRoleMatrixView.vue'), meta: { title: 'Phân quyền', screen: '/settings/roles' } },
    { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
  ],
})

router.beforeEach(async (to) => {
  if (to.path === '/login') return token.value ? safeRedirect(to.query.redirect) : true
  if (!token.value) return { path: '/login', query: { redirect: to.fullPath } }
  if (!perms.value) await loadPerms()
  // không có quyền xem màn: về Tổng quan (server vẫn chặn API)
  if (to.path !== '/dashboard' && !can((to.meta.screen as string | undefined) ?? to.path)) return '/dashboard'
  return true
})
