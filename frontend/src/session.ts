import { ref, watch } from 'vue'
import { fetchDashboard, fetchMyPermissions, type Attendance, type MyPermissions, type PermAction, type User } from './api'
import { token } from './auth'

export const me = ref<User | null>(null)
export const pendingCount = ref(0)
export const unread = ref(0)
export const attendance = ref<Attendance | null>(null)
/** Quyền của người đang đăng nhập; null = chưa tải (khi đó không ẩn gì, server vẫn chặn). */
export const perms = ref<MyPermissions | null>(null)
watch(token, () => (perms.value = null))

export function can(path: string, action: PermAction = 'view'): boolean {
  const p = perms.value
  if (!p || p.admin) return true
  return (p.screens[path] ?? []).includes(action)
}
export const hasFlag = (f: string) => !perms.value || perms.value.admin || perms.value.flags.includes(f)

export async function loadPerms(): Promise<void> {
  try {
    const r = await fetchMyPermissions()
    if (r && typeof r.screens === 'object' && Array.isArray(r.flags)) perms.value = r
  } catch {
    // lỗi mạng: giữ nguyên, server vẫn kiểm quyền
  }
}

export async function refreshSession(): Promise<void> {
  try {
    const d = await fetchDashboard()
    me.value = d.user
    pendingCount.value = d.pending_approval_count
    unread.value = d.notifications.unread_count
    attendance.value = d.attendance
  } catch {
    // lỗi mạng/API (401 đã xử lý trong request): giữ số liệu cũ
  }
}
