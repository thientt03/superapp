<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import {
  ApiError, fetchPermCatalog, getRoleMatrix, listRoles, saveRoleMatrix,
  type DataScope, type PermAction, type PermCatalog, type RoleMatrix, type RoleOut,
} from '../../api'
import PageHeader from '../../components/PageHeader.vue'
import { dateTime } from '../../format'
import { can, loadPerms } from '../../session'
import { toast } from '../../toast'

const route = useRoute()
const roleId = computed(() => String(route.params.id))
const ACTIONS: PermAction[] = ['view', 'create', 'edit', 'delete', 'approve', 'export']

const catalog = ref<PermCatalog | null>(null)
const matrix = ref<RoleMatrix | null>(null)
const roles = ref<RoleOut[]>([])
const error = ref('')
const saving = ref(false)
// trạng thái đang sửa: "màn:hành động" đang bật
const on = reactive(new Set<string>())
const scopes = reactive<Record<string, DataScope>>({})
const flags = reactive(new Set<string>())
const saved = ref('')
const collapsed = reactive<Record<string, boolean>>({})

const locked = computed(() => !!matrix.value?.role.is_system || !can('/settings/roles', 'edit'))
const snapshot = () => JSON.stringify([[...on].sort(), { ...scopes }, [...flags].sort()])
const dirty = computed(() => saved.value !== snapshot())

function apply(m: RoleMatrix) {
  matrix.value = m
  on.clear()
  for (const [s, acts] of Object.entries(m.screens)) for (const a of acts) on.add(`${s}:${a}`)
  Object.assign(scopes, m.scopes)
  flags.clear()
  m.flags.forEach((f) => flags.add(f))
  saved.value = snapshot()
}

async function load() {
  error.value = ''
  try {
    const [c, m, r] = await Promise.all([fetchPermCatalog(), getRoleMatrix(roleId.value), listRoles()])
    catalog.value = c
    roles.value = r
    apply(m)
  } catch (e) {
    error.value = e instanceof ApiError ? e.detail : 'Không tải được ma trận quyền'
  }
}
onMounted(load)

const has = (s: string, a: PermAction) => on.has(`${s}:${a}`)
function set(s: string, a: PermAction, v: boolean, acts: PermAction[]) {
  if (v) {
    on.add(`${s}:${a}`)
    on.add(`${s}:view`) // có thao tác nào thì phải xem được màn
  } else if (a === 'view') {
    acts.forEach((x) => on.delete(`${s}:${x}`)) // bỏ xem thì bỏ hết
  } else on.delete(`${s}:${a}`)
}
type Screen = PermCatalog['modules'][number]['screens'][number]
const rowAll = (sc: Screen) => sc.actions.every((a) => has(sc.path, a))
function toggleRow(sc: Screen) {
  const v = !rowAll(sc)
  sc.actions.forEach((a) => set(sc.path, a, v, sc.actions))
}
// ô đầu cột trong một phân hệ: bật/tắt hành động đó cho mọi màn có hành động ấy
const colScreens = (m: PermCatalog['modules'][number], a: PermAction) => m.screens.filter((s) => s.actions.includes(a))
const colState = (m: PermCatalog['modules'][number], a: PermAction) => {
  const list = colScreens(m, a)
  const n = list.filter((s) => has(s.path, a)).length
  return n === 0 ? 'none' : n === list.length ? 'all' : 'some'
}
function toggleCol(m: PermCatalog['modules'][number], a: PermAction) {
  const v = colState(m, a) !== 'all'
  colScreens(m, a).forEach((s) => set(s.path, a, v, s.actions))
}
const moduleCount = (m: PermCatalog['modules'][number]) => m.screens.filter((s) => has(s.path, 'view')).length

async function copyFrom(id: string) {
  if (!id) return
  try {
    const m = await getRoleMatrix(id)
    const keep = matrix.value!
    apply({ ...m, role: keep.role, audit: keep.audit })
    saved.value = '' // đã thay nội dung, cần Lưu
    toast(`Đã chép quyền từ ${m.role.name}. Bấm Lưu để áp dụng.`)
  } catch (e) {
    toast(e instanceof ApiError ? e.detail : 'Không chép được', 'error')
  }
}

async function save() {
  if (locked.value || saving.value) return
  const screens: Record<string, PermAction[]> = {}
  for (const k of on) {
    const i = k.lastIndexOf(':')
    ;(screens[k.slice(0, i)] ??= []).push(k.slice(i + 1) as PermAction)
  }
  saving.value = true
  try {
    apply(await saveRoleMatrix(roleId.value, { screens, scopes: { ...scopes }, flags: [...flags] }))
    await loadPerms() // nếu đang sửa nhóm của chính mình thì menu cập nhật luôn
    toast('Đã lưu phân quyền')
  } catch (e) {
    toast(e instanceof ApiError ? e.detail : 'Không lưu được', 'error')
  } finally {
    saving.value = false
  }
}

function auditText(a: RoleMatrix['audit'][number]): string {
  const d = a.detail as { added?: string[]; removed?: string[]; scopes?: Record<string, string>; flags_added?: string[]; flags_removed?: string[]; name?: string }
  if (a.action === 'create') return `Tạo nhóm "${d.name ?? ''}"`
  if (a.action === 'rename') return 'Đổi tên / mô tả'
  const parts = []
  if (d.added?.length) parts.push(`+${d.added.length} quyền`)
  if (d.removed?.length) parts.push(`−${d.removed.length} quyền`)
  const sc = Object.entries(d.scopes ?? {})
  if (sc.length) parts.push(`phạm vi: ${sc.map(([m, s]) => `${catalog.value?.modules.find((x) => x.key === m)?.label ?? m} → ${catalog.value?.scopes[s as DataScope] ?? s}`).join(', ')}`)
  if (d.flags_added?.length || d.flags_removed?.length) parts.push('đổi công tắc dữ liệu')
  return parts.join(' · ') || 'Lưu, không thay đổi'
}
</script>

<template>
  <div class="space-y-4">
    <PageHeader :title="matrix ? `Phân quyền: ${matrix.role.name}` : 'Phân quyền'" :subtitle="matrix ? `${matrix.role.id} · ${matrix.role.user_count} tài khoản đang dùng nhóm này` : ''">
      <RouterLink to="/settings/roles" class="px-3 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold"><i class="fa-solid fa-arrow-left mr-1"></i>Nhóm quyền</RouterLink>
      <select v-if="matrix && !locked" aria-label="Sao chép quyền từ nhóm khác" class="px-3 py-2 rounded-xl border border-slate-200 text-xs" @change="copyFrom(($event.target as HTMLSelectElement).value); ($event.target as HTMLSelectElement).value = ''">
        <option value="">Sao chép từ nhóm…</option>
        <option v-for="r in roles.filter((x) => x.id !== roleId)" :key="r.id" :value="r.id">{{ r.name }}</option>
      </select>
      <button v-if="!locked" type="button" :disabled="!dirty || saving" class="px-4 py-2 rounded-xl bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold disabled:opacity-50" @click="save">
        <i class="fa-solid fa-floppy-disk mr-1"></i>{{ saving ? 'Đang lưu…' : 'Lưu' }}
      </button>
    </PageHeader>

    <p v-if="error" role="alert" class="bg-white rounded-2xl border border-rose-200 p-4 text-sm text-rose-700">{{ error }}</p>
    <p v-else-if="!catalog || !matrix" class="text-sm text-slate-500">Đang tải…</p>
    <template v-else>
      <p v-if="matrix.role.is_system" class="rounded-2xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
        <i class="fa-solid fa-lock mr-1"></i>Nhóm Quản trị viên luôn có toàn quyền và phạm vi toàn công ty, không chỉnh được. Hệ thống luôn giữ ít nhất một tài khoản Quản trị viên.
      </p>
      <p v-else-if="locked" class="rounded-2xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">Bạn chỉ có quyền xem ma trận này.</p>
      <p v-else class="text-xs text-slate-500">Tick ô trên cùng của một cột để bật cột đó cho cả phân hệ; bấm tên màn để bật cả dòng. Có thao tác nào thì quyền Xem tự bật; bỏ Xem thì màn biến khỏi menu.</p>

      <section v-for="m in catalog.modules" :key="m.key" class="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-hidden" :data-module="m.key">
        <div class="flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-b border-slate-100">
          <button type="button" class="flex items-center gap-2 font-bold text-sm text-slate-800" :aria-expanded="!collapsed[m.key]" @click="collapsed[m.key] = !collapsed[m.key]">
            <i class="fa-solid fa-chevron-down text-xs text-slate-400 transition-transform" :class="{ '-rotate-90': collapsed[m.key] }"></i>
            {{ m.label }}
            <span class="text-xs font-semibold text-slate-500">{{ moduleCount(m) }}/{{ m.screens.length }} màn</span>
          </button>
          <label v-if="m.scoped" class="flex items-center gap-2 text-xs text-slate-600">
            Phạm vi dữ liệu
            <select v-model="scopes[m.key]" :disabled="locked" :name="`scope-${m.key}`" class="px-2 py-1.5 rounded-lg border border-slate-200 text-xs font-semibold text-slate-800 disabled:bg-slate-50">
              <option v-for="(label, k) in catalog.scopes" :key="k" :value="k">{{ label }}</option>
            </select>
          </label>
        </div>
        <div v-show="!collapsed[m.key]" class="overflow-x-auto">
          <table class="w-full text-xs">
            <thead class="whitespace-nowrap bg-slate-50 text-slate-500">
              <tr>
                <th class="px-4 py-2 text-left font-semibold">Màn hình</th>
                <th v-for="a in ACTIONS" :key="a" class="px-2 py-2 w-16 font-semibold">
                  <label v-if="colScreens(m, a).length" class="flex flex-col items-center gap-1 cursor-pointer">
                    {{ catalog.actions[a] }}
                    <input type="checkbox" :disabled="locked" :checked="colState(m, a) === 'all'" :indeterminate.prop="colState(m, a) === 'some'" :aria-label="`${catalog.actions[a]} tất cả màn ${m.label}`" class="rounded border-slate-300" @change="toggleCol(m, a)" />
                  </label>
                  <span v-else class="text-slate-300">{{ catalog.actions[a] }}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="sc in m.screens" :key="sc.path" class="border-t border-slate-100 hover:bg-slate-50" :data-screen="sc.path">
                <td class="px-4 py-2">
                  <button type="button" :disabled="locked" class="text-left font-medium text-slate-800 hover:text-brand-600 disabled:hover:text-slate-800" :title="`Bật/tắt cả dòng ${sc.label}`" @click="toggleRow(sc)">{{ sc.label }}</button>
                </td>
                <td v-for="a in ACTIONS" :key="a" class="px-2 py-2 text-center">
                  <input v-if="sc.actions.includes(a)" type="checkbox" :disabled="locked" :checked="has(sc.path, a)" :aria-label="`${catalog.actions[a]} ${sc.label}`" class="rounded border-slate-300" @change="set(sc.path, a, ($event.target as HTMLInputElement).checked, sc.actions)" />
                  <span v-else class="text-slate-300" aria-hidden="true">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-4 space-y-2">
        <h2 class="font-bold text-sm text-slate-800">Dữ liệu nhạy cảm</h2>
        <p class="text-xs text-slate-500">Tắt thì cột tương ứng bị ẩn ở mọi màn, kể cả khi được xem màn đó.</p>
        <label v-for="(label, k) in catalog.flags" :key="k" class="flex items-center gap-2 text-sm text-slate-700">
          <input type="checkbox" :disabled="locked" :checked="flags.has(k)" :name="`flag-${k}`" class="rounded border-slate-300" @change="($event.target as HTMLInputElement).checked ? flags.add(k) : flags.delete(k)" />{{ label }}
        </label>
      </section>

      <section class="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-4">
        <h2 class="font-bold text-sm text-slate-800 mb-2">Lịch sử thay đổi</h2>
        <p v-if="!matrix.audit.length" class="text-xs text-slate-500">Chưa có thay đổi nào.</p>
        <ul v-else class="divide-y divide-slate-100 text-xs" data-audit>
          <li v-for="(a, i) in matrix.audit" :key="i" class="py-2 flex flex-wrap justify-between gap-2">
            <span class="text-slate-700">{{ auditText(a) }}</span>
            <span class="text-slate-500">{{ a.actor_name ?? 'Hệ thống' }} · {{ dateTime(a.at) }}</span>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>
