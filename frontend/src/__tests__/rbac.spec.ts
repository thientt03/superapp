import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AccountOut, MyPermissions, PermCatalog, RoleMatrix, RoleOut } from '../api'
import { setToken } from '../auth'
import { perms } from '../session'
import { toasts } from '../toast'
import { createMemoryHistory, createRouter } from 'vue-router'
import { calls, mockFetch, res, testRouter } from './helpers'

const ROLES: RoleOut[] = [
  { id: 'ROLE-ADMIN', name: 'Quản Trị Viên', description: 'Toàn quyền', is_system: true, user_count: 1 },
  { id: 'ROLE-KTV', name: 'Kỹ Thuật Viên (KTV)', description: 'Chấm công', is_system: false, user_count: 11 },
]
const CATALOG: PermCatalog = {
  actions: { view: 'Xem', create: 'Tạo', edit: 'Sửa', delete: 'Xoá', approve: 'Duyệt', export: 'Xuất' },
  modules: [
    { key: 'general', label: 'Chung', scoped: false, screens: [{ path: '/dashboard', label: 'Tổng Quan', actions: ['view'] }] },
    {
      key: 'hr', label: 'Nhân Sự (HR)', scoped: true, screens: [
        { path: '/hr/timekeeping', label: 'Chấm Công', actions: ['view', 'approve', 'export'] },
        { path: '/hr/leaves', label: 'Quản Lý Nghỉ Phép', actions: ['view', 'create', 'edit', 'delete', 'approve', 'export'] },
      ],
    },
  ],
  scopes: { own: 'Của tôi', department: 'Phòng ban của tôi', branch: 'Chi nhánh của tôi', all: 'Toàn công ty' },
  flags: { see_salary: 'Xem lương' },
}
const matrix = (over: Partial<RoleMatrix> = {}): RoleMatrix => ({
  role: ROLES[1]!, screens: { '/dashboard': ['view'], '/hr/timekeeping': ['view'] }, scopes: { hr: 'own' }, flags: [], audit: [], ...over,
})
const ACC: AccountOut = {
  id: 'test01', full_name: 'Nguyễn Thị Hương', username: 'test01', active: true, department_code: 'PB-KT',
  department_name: 'Phòng Kỹ Thuật', branch_code: 'HCM-TD', branch_name: 'Chi Nhánh Thủ Đức', role_ids: ['ROLE-KTV'],
}

beforeEach(() => {
  setToken('t')
  perms.value = null
  toasts.value = []
})
afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

async function mountAt(path: string, component: () => Promise<{ default: object }>) {
  const router = await testRouter(path)
  return mount((await component()).default, { attachTo: document.body, global: { plugins: [router] } })
}

describe('nhóm quyền', () => {
  it('liệt kê từ API, đếm tài khoản; nút cấu hình mở ma trận', async () => {
    mockFetch(() => res(200, ROLES))
    const router = await testRouter('/settings/roles')
    const w = mount((await import('../views/settings/SettingsRolesView.vue')).default, { attachTo: document.body, global: { plugins: [router] } })
    await flushPromises()
    expect(w.text()).toContain('11 Tài khoản')
    expect(w.text()).toContain('Quản Trị Viên · toàn quyền')
    await w.get('[aria-label="Cấu hình quyền Kỹ Thuật Viên (KTV)"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/settings/roles/ROLE-KTV')
  })
})

describe('ma trận quyền', () => {
  async function route() {
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/settings/roles/:id', component: { render: () => null } }, { path: '/:p(.*)*', component: { render: () => null } }] })
    await router.push('/settings/roles/ROLE-KTV')
    return mount((await import('../views/settings/SettingsRoleMatrixView.vue')).default, { attachTo: document.body, global: { plugins: [router] } })
  }

  it('tick ô đầu cột bật cả phân hệ (kèm Xem), đổi phạm vi, Lưu gửi đúng dữ liệu', async () => {
    let saved: unknown
    const fn = mockFetch((u, i) => {
      if (u.endsWith('/api/permissions/catalog')) return res(200, CATALOG)
      if (u.endsWith('/api/roles')) return res(200, ROLES)
      if (i.method === 'PUT') {
        saved = JSON.parse(String(i.body))
        return res(200, matrix({ ...(saved as object), audit: [{ action: 'permissions', detail: { added: ['/hr/leaves:approve'] }, at: '2026-12-24T10:00:00', actor_name: 'Nguyễn Văn A' }] }))
      }
      return res(200, matrix())
    })
    const w = await route()
    await flushPromises()
    expect(w.text()).toContain('Phân quyền: Kỹ Thuật Viên (KTV)')
    const save = () => w.findAll('button').find((b) => b.text().includes('Lưu'))!
    expect(save().attributes('disabled')).toBeDefined()

    await w.get('[aria-label="Duyệt tất cả màn Nhân Sự (HR)"]').trigger('change')
    const box = (l: string) => w.get<HTMLInputElement>(`[aria-label="${l}"]`).element.checked
    expect(box('Duyệt Quản Lý Nghỉ Phép') && box('Xem Quản Lý Nghỉ Phép') && box('Duyệt Chấm Công')).toBe(true)
    await w.get('select[name="scope-hr"]').setValue('department')
    // bỏ Xem thì bỏ cả dòng
    await w.get('[aria-label="Xem Chấm Công"]').setValue(false)
    expect(box('Duyệt Chấm Công')).toBe(false)
    await w.get('input[name="flag-see_salary"]').setValue(true)
    expect(save().attributes('disabled')).toBeUndefined()
    await save().trigger('click')
    await flushPromises()
    expect(saved).toEqual({ screens: { '/dashboard': ['view'], '/hr/leaves': ['approve', 'view'] }, scopes: { hr: 'department' }, flags: ['see_salary'] })
    expect(calls(fn, 'PUT', '/api/roles/ROLE-KTV/permissions')).toHaveLength(1)
    expect(w.get('[data-audit]').text()).toContain('+1 quyền')
    expect(toasts.value.at(-1)?.msg).toBe('Đã lưu phân quyền')
  })

  it('nhóm Quản trị viên chỉ xem, không lưu được', async () => {
    mockFetch((u) => {
      if (u.endsWith('/api/permissions/catalog')) return res(200, CATALOG)
      if (u.endsWith('/api/roles')) return res(200, ROLES)
      return res(200, matrix({ role: ROLES[0]!, screens: { '/dashboard': ['view'] } }))
    })
    const w = await route()
    await flushPromises()
    expect(w.text()).toContain('luôn có toàn quyền')
    expect(w.findAll('button').some((b) => b.text().includes('Lưu'))).toBe(false)
    expect(w.get<HTMLInputElement>('[aria-label="Xem Tổng Quan"]').element.disabled).toBe(true)
  })
})

describe('người dùng', () => {
  it('liệt kê tài khoản, sửa nhóm quyền nhiều lựa chọn và phòng ban', async () => {
    const fn = mockFetch((u, i) => {
      if (u.endsWith('/api/roles')) return res(200, ROLES)
      if (u.endsWith('/api/org/departments')) return res(200, [{ code: 'PB-KT', name: 'Phòng Kỹ Thuật', branch_code: 'HCM-TD', branch_name: 'Thủ Đức', parent_code: null }])
      if (i.method === 'PATCH') return res(200, { ...ACC, role_ids: ['ROLE-ADMIN', 'ROLE-KTV'] })
      return res(200, [ACC])
    })
    const w = await mountAt('/settings/users', () => import('../views/settings/SettingsUsersView.vue'))
    await flushPromises()
    expect(w.text()).toContain('Kỹ Thuật Viên (KTV)')
    expect(w.text()).toContain('Phòng Kỹ Thuật')
    await w.get('[aria-label="Sửa test01"]').trigger('click')
    const admin = [...document.body.querySelectorAll<HTMLInputElement>('input[type="checkbox"]')].find((x) => x.value === 'ROLE-ADMIN')!
    admin.checked = true
    admin.dispatchEvent(new Event('change'))
    document.body.querySelector('form')!.dispatchEvent(new Event('submit'))
    await flushPromises()
    const body = JSON.parse(String(calls(fn, 'PATCH', '/api/accounts/test01')[0]![1]!.body))
    expect(body).toMatchObject({ role_ids: ['ROLE-ADMIN', 'ROLE-KTV'], department_code: 'PB-KT', active: true })
    expect(body.password).toBeUndefined()
  })
})

describe('ẩn theo quyền', () => {
  const KTV: MyPermissions = { admin: false, screens: { '/dashboard': ['view'], '/hr/timekeeping': ['view'], '/hr/employees': ['view'] }, scopes: { hr: 'own' }, flags: [] }

  it('sidebar chỉ hiện màn được xem; nhóm trống bị ẩn', async () => {
    mockFetch(() => res(200, {}))
    perms.value = KTV
    const w = await mountAt('/dashboard', () => import('../layout/Sidebar.vue'))
    const links = w.findAll('nav a').map((a) => a.attributes('href'))
    expect(links).toEqual(expect.arrayContaining(['/dashboard', '/hr/timekeeping']))
    expect(links).not.toContain('/tasks')
    expect(w.text()).not.toContain('CRM & Khách Hàng')
  })

  it('CrudPage ẩn Thêm/Sửa/Xoá và cột lương khi không có quyền', async () => {
    perms.value = KTV
    const w = await mountAt('/hr/employees', () => import('../views/hr/HrEmployeesView.vue'))
    await flushPromises()
    expect(w.findAll('tbody tr').length).toBeGreaterThan(0)
    expect(w.find('[aria-label^="Sửa "]').exists()).toBe(false)
    expect(w.find('[aria-label^="Xóa "]').exists()).toBe(false)
    expect(w.text()).not.toContain('Thêm Nhân Viên Mới')
    expect(w.text()).not.toContain('Lương Cơ Bản')
    perms.value = { ...KTV, screens: { ...KTV.screens, '/hr/employees': ['view', 'edit'] }, flags: ['see_salary'] }
    await flushPromises()
    expect(w.find('[aria-label^="Sửa "]').exists()).toBe(true)
    expect(w.text()).toContain('Lương Cơ Bản')
  })
})

describe('dữ liệu phân hệ ở server', () => {
  afterEach(() => vi.unstubAllEnvs())

  it('createRepo gọi /api/records; thiếu quyền xem thì rỗng, thiếu quyền ghi thì báo lỗi của server', async () => {
    vi.stubEnv('MODE', 'production')
    const { createRepo } = await import('../data/rest')
    const repo = createRepo<{ id: string; code: string; customer: string }>('sales.quotations', [], { codePrefix: 'BG', searchFields: ['customer'] })
    let deny = false
    const f = mockFetch((_u, i) =>
      deny ? res(403, { detail: 'Bạn không có quyền tạo ở màn này' })
        : (i.method ?? 'GET') === 'GET' ? res(200, [{ id: '1', code: 'BG-1', customer: 'Hòa Bình' }, { id: '2', code: 'BG-2', customer: 'TMA' }])
        : res(201, { id: '3', code: 'BG-3', customer: 'Mới' }))
    expect((await repo.list({ search: 'hoa binh' })).map((r) => r.id)).toEqual(['1'])
    expect((await repo.create({ customer: 'Mới' })).code).toBe('BG-3')
    expect(calls(f, 'POST', '/api/records/sales.quotations')).toHaveLength(1)
    deny = true
    expect(await repo.list()).toEqual([])
    await expect(repo.create({ customer: 'X' })).rejects.toThrow('Bạn không có quyền tạo ở màn này')
  })

  it('nút Duyệt nghỉ phép chỉ hiện khi có quyền Duyệt', async () => {
    perms.value = { admin: false, screens: { '/hr/leaves': ['view'] }, scopes: {}, flags: [] }
    const w = await mountAt('/hr/leaves', () => import('../views/hr/HrLeavesView.vue'))
    await flushPromises()
    expect(w.findAll('tbody tr').length).toBeGreaterThan(0)
    expect(w.find('[title="Duyệt"]').exists()).toBe(false)
    perms.value = { ...perms.value, screens: { '/hr/leaves': ['view', 'approve'] } }
    await flushPromises()
    expect(w.find('[title="Duyệt"]').exists()).toBe(true)
  })
})
