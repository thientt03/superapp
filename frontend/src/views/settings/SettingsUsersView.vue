<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { createAccount, deleteAccount, listAccounts, listOrgDepartments, listRoles, updateAccount, type AccountOut, type OrgDepartment, type RoleOut } from '../../api'
import CrudPage, { type CrudConfig } from '../../components/CrudPage.vue'
import { RepoError } from '../../data/repository'
import { restRepo } from '../../data/rest'

interface AccountRow {
  id: string
  code: string
  full_name: string
  username: string
  password: string
  department_code: string
  branch_name: string
  roles: string // các mã nhóm, ngăn cách dấu phẩy (ô checks của CrudPage)
  status: 'active' | 'locked'
}
const row = (a: AccountOut): AccountRow => ({
  id: a.id, code: a.id, full_name: a.full_name, username: a.username, password: '',
  department_code: a.department_code ?? '', branch_name: a.branch_name ?? '',
  roles: a.role_ids.join(','), status: a.active ? 'active' : 'locked',
})
const split = (s: string | undefined) => (s ?? '').split(',').filter(Boolean)

const repo = restRepo<AccountRow>({
  list: async () => (await listAccounts()).map(row),
  create: async (i) => {
    if (!i.password) throw new RepoError('Nhập mật khẩu cho tài khoản mới (tối thiểu 6 ký tự)')
    return row(await createAccount({
      id: i.code || undefined, full_name: i.full_name, username: i.username, password: i.password,
      department_code: i.department_code || null, role_ids: split(i.roles), active: i.status !== 'locked',
    }))
  },
  update: async (id, p) => row(await updateAccount(id, {
    full_name: p.full_name, username: p.username, password: p.password || undefined,
    department_code: p.department_code || null, role_ids: split(p.roles), active: p.status !== 'locked',
  })),
  remove: deleteAccount,
  search: ['code', 'full_name', 'username', 'branch_name'],
})

const roles = ref<RoleOut[]>([])
const departments = ref<OrgDepartment[]>([])
const ready = ref(false)
onMounted(async () => {
  ;[roles.value, departments.value] = await Promise.all([listRoles(), listOrgDepartments()])
  ready.value = true
})
const roleName = (id: string) => roles.value.find((r) => r.id === id)?.name ?? id
const deptName = (code: string) => departments.value.find((d) => d.code === code)?.name ?? code

const config = computed<CrudConfig<AccountRow>>(() => ({
  title: 'Danh Sách Tài Khoản Người Dùng Hệ Thống',
  subtitle: 'Tài khoản đăng nhập web và app. Phòng ban quyết định phạm vi dữ liệu "phòng ban / chi nhánh của tôi".',
  entityLabel: 'tài khoản',
  createLabel: 'Thêm Người Dùng Mới',
  countLabel: 'Tài khoản',
  repo,
  filter: { key: 'status', options: [{ value: 'active', label: 'Đang hoạt động' }, { value: 'locked', label: 'Đã khoá' }] },
  columns: [
    { key: 'full_name', label: 'Họ và Tên' },
    { key: 'username', label: 'Tên Đăng Nhập' },
    { key: 'roles', label: 'Nhóm Quyền', value: (r) => split(r.roles).map(roleName).join(', ') || 'Chưa có' },
    { key: 'department_code', label: 'Phòng Ban', value: (r) => (r.department_code ? deptName(r.department_code) : 'Chưa xếp') },
    { key: 'branch_name', label: 'Chi Nhánh' },
    { key: 'status', label: 'Trạng Thái', format: 'badge', badge: { active: { label: 'Đang Hoạt Động', cls: 'text-emerald-700' }, locked: { label: 'Đã Khoá', cls: 'text-rose-700' } } },
  ],
  fields: [
    { key: 'code', label: 'Mã NV (để trống để tự sinh; không đổi được sau khi tạo)', type: 'text' },
    { key: 'full_name', label: 'Họ và tên', type: 'text', required: true },
    { key: 'username', label: 'Tên đăng nhập', type: 'text', required: true },
    { key: 'password', label: 'Mật khẩu (sửa: để trống = giữ mật khẩu cũ)', type: 'password' },
    { key: 'department_code', label: 'Phòng ban', type: 'select', options: departments.value.map((d) => ({ value: d.code, label: `${d.name} · ${d.branch_name}` })) },
    { key: 'roles', label: 'Nhóm quyền (chọn được nhiều, quyền cộng dồn)', type: 'checks', options: roles.value.map((r) => ({ value: r.id, label: r.name })) },
    { key: 'status', label: 'Trạng thái', type: 'select', required: true, options: [{ value: 'active', label: 'Đang hoạt động' }, { value: 'locked', label: 'Đã khoá (không đăng nhập được)' }] },
  ],
}))
</script>

<template>
  <CrudPage v-if="ready" :config="config" />
</template>
