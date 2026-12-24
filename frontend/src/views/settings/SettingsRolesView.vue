<script setup lang="ts">
import { useRouter } from 'vue-router'
import { createRole, deleteRole, listRoles, updateRole, type RoleOut } from '../../api'
import CrudPage, { type CrudConfig } from '../../components/CrudPage.vue'
import { restRepo } from '../../data/rest'

interface RoleRow { id: string; code: string; name: string; description: string; user_count: number; is_system: boolean }
const row = (r: RoleOut): RoleRow => ({ ...r, code: r.id })
const router = useRouter()

const repo = restRepo<RoleRow>({
  list: async () => (await listRoles()).map(row),
  create: async (i) => row(await createRole({ id: i.code || undefined, name: i.name, description: i.description })),
  update: async (id, p) => row(await updateRole(id, { name: p.name, description: p.description })),
  remove: deleteRole,
  search: ['code', 'name', 'description'],
})

const config: CrudConfig<RoleRow> = {
  title: 'Danh Sách Nhóm Quyền & Phân Phân Hệ (RBAC Matrix)',
  subtitle: 'Mỗi nhóm có ma trận quyền theo màn hình, phạm vi dữ liệu và công tắc dữ liệu nhạy cảm. Một tài khoản có thể thuộc nhiều nhóm.',
  entityLabel: 'nhóm quyền',
  createLabel: 'Thêm Nhóm Quyền Mới',
  repo,
  columns: [
    { key: 'name', label: 'Tên Nhóm Quyền', value: (r) => (r.is_system ? `${r.name} · toàn quyền` : r.name) },
    { key: 'description', label: 'Mô Tả Phạm Vi Quyền Hạn' },
    { key: 'user_count', label: 'Số Lượng Tài Khoản', value: (r) => `${r.user_count} Tài khoản` },
  ],
  fields: [
    { key: 'code', label: 'Mã nhóm (ROLE-xxx, để trống để tự sinh; không đổi được sau khi tạo)', type: 'text' },
    { key: 'name', label: 'Tên nhóm quyền', type: 'text', required: true },
    { key: 'description', label: 'Mô tả phạm vi quyền hạn', type: 'textarea' },
  ],
}
</script>

<template>
  <CrudPage :config="config">
    <template #actions="{ row: r }">
      <button type="button" class="act bg-brand-50 hover:bg-brand-100 text-brand-600" title="Cấu Hình Quyền" :aria-label="`Cấu hình quyền ${r.name}`" @click="router.push(`/settings/roles/${encodeURIComponent(r.id)}`)"><i class="fa-solid fa-user-shield" aria-hidden="true"></i><span class="sr-only">Cấu Hình Quyền</span></button>
    </template>
  </CrudPage>
</template>
