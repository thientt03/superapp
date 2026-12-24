import { clearToken, setToken, token } from './auth'

export interface User {
  id: string
  full_name: string
  avatar_url: string | null
}
export interface Attendance {
  shift_start: string
  shift_end: string
  checked_in_at: string | null
  checked_out_at: string | null
  sites_today: string[]
}
export interface EventItem {
  id: string
  title: string
  start_time: string
  end_time: string | null
  location: string | null
}
export interface PinnedApp {
  id: string
  name: string
}
export interface Dashboard {
  user: User
  attendance: Attendance
  events_today: EventItem[]
  pinned_apps: PinnedApp[]
  notifications: { unread_count: number }
  my_task: Task | null
  pending_approval_count: number
}

export interface Employee {
  id: string
  full_name: string
  avatar_url: string | null
}
export type TaskStatus = 'todo' | 'in_progress' | 'done'
export type TaskPriority = 'low' | 'medium' | 'high'
export interface Task {
  id: number
  title: string
  description: string | null
  status: TaskStatus
  priority: TaskPriority
  due_date: string | null
  is_overdue: boolean
  can_edit: boolean
  assigner: Employee
  assignee: Employee
  created_at: string
  updated_at: string
}
export interface TaskPage {
  items: Task[]
  next_cursor: string | null
}
export interface TaskCreate {
  title: string
  description?: string | null
  assignee_id: string
  due_date?: string | null
  priority?: TaskPriority
}
export type TaskUpdate = Partial<{
  title: string
  description: string | null
  assignee_id: string
  due_date: string | null
  priority: TaskPriority
  status: TaskStatus
}>

export interface FlowStep {
  level: number
  approver: Employee
  /** Duyệt đến số tiền này; null: cấp giữa thì luôn chuyển tiếp, cấp cuối thì không giới hạn */
  max_amount?: number | null
}
export interface ApprovalType {
  code: string
  name: string
  has_amount: boolean
  has_date_range: boolean
  steps: FlowStep[]
}
export interface ApprovalTypeList {
  can_edit: boolean
  items: ApprovalType[]
}
export type ApprovalStatus = 'pending' | 'approved' | 'rejected' | 'cancelled'
export interface ApprovalStep {
  level: number
  approver: Employee
  decision: 'approved' | 'rejected' | null
  comment: string | null
  decided_at: string | null
}
export interface ApprovalRequest {
  id: number
  doc_type: string
  doc_type_name: string
  title: string
  description: string | null
  ref_no: string | null
  amount: number | null
  start_date: string | null
  end_date: string | null
  status: ApprovalStatus
  current_level: number | null
  requester: Employee
  steps: ApprovalStep[]
  can_approve: boolean
  can_cancel: boolean
  created_at: string
  updated_at: string
}
export interface ApprovalPage {
  items: ApprovalRequest[]
  next_cursor: string | null
}
export interface ApprovalCreate {
  doc_type: string
  title: string
  description?: string | null
  ref_no?: string | null
  amount?: number | null
  start_date?: string | null
  end_date?: string | null
}

export type Channel = 'zalo' | 'facebook' | 'zalo_personal'
export type InboxStatus = 'open' | 'done'
export interface ChannelInfo {
  channel: Channel
  connected: boolean
}
export interface InboxMessage {
  id: number
  direction: 'in' | 'out'
  body: string
  sender: Employee | null
  created_at: string
  by_agent: boolean
  sender_name?: string | null
}
export interface Conversation {
  id: number
  channel: Channel
  customer_name: string
  customer_avatar: string | null
  assignees: Employee[]
  status: InboxStatus
  unread: number
  last_message_at: string
  last_message_preview: string
  has_draft: boolean
  agent_enabled: boolean
  is_group?: boolean
}
export interface AgentDraft {
  id: number
  reply: string
  topic: string
  risk: 'low' | 'medium' | 'high'
  reason: string
  review_reason: string
  facts: string[]
  created_at: string
  expires_at: string | null
}
export interface ConversationDetail extends Conversation {
  messages: InboxMessage[]
  draft: AgentDraft | null
}

export class ApiError extends Error {
  status: number
  detail: string
  constructor(status: number, detail: string) {
    super(detail)
    this.status = status
    this.detail = detail
  }
}

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const sent = token.value
  const headers = new Headers(init.headers)
  if (sent) headers.set('Authorization', `Bearer ${sent}`)
  const res = await fetch(`${BASE_URL}${path}`, { ...init, headers })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      if (typeof body?.detail === 'string') detail = body.detail
      else if (Array.isArray(body?.detail) && typeof body.detail[0]?.msg === 'string') detail = body.detail[0].msg
    } catch {
      // body không phải JSON: giữ statusText
    }
    if (res.status === 401 && sent) clearToken('Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại')
    throw new ApiError(res.status, detail)
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export const fetchDashboard = () => request<Dashboard>('/api/dashboard')

const json = (method: string, body?: unknown): RequestInit =>
  body === undefined
    ? { method }
    : { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }

function qs(p: Record<string, string | number | undefined>): string {
  const u = new URLSearchParams()
  for (const [k, v] of Object.entries(p)) if (v !== undefined && v !== '') u.set(k, String(v))
  const s = u.toString()
  return s ? `?${s}` : ''
}

export const fetchEmployees = () => request<Employee[]>('/api/employees')

export const listTasks = (p: { scope: 'assigned_to_me' | 'assigned_by_me'; status?: TaskStatus; cursor?: string; limit?: number }) =>
  request<TaskPage>(`/api/tasks${qs(p)}`)
export const createTask = (b: TaskCreate) => request<Task>('/api/tasks', json('POST', b))
export const updateTask = (id: number, patch: TaskUpdate) => request<Task>(`/api/tasks/${id}`, json('PATCH', patch))
export const deleteTask = (id: number) => request<void>(`/api/tasks/${id}`, json('DELETE'))

export const fetchApprovalTypes = () => request<ApprovalTypeList>('/api/approval-types')
export const updateApprovalFlow = (code: string, approverIds: string[], maxAmounts?: (number | null)[]) =>
  request<ApprovalType>(
    `/api/approval-types/${encodeURIComponent(code)}/steps`,
    json('PUT', maxAmounts ? { approver_ids: approverIds, max_amounts: maxAmounts } : { approver_ids: approverIds }),
  )

export const listApprovals = (p: { scope: 'to_approve' | 'submitted'; status?: ApprovalStatus; cursor?: string; limit?: number }) =>
  request<ApprovalPage>(`/api/approvals${qs(p)}`)
export const getApproval = (id: number) => request<ApprovalRequest>(`/api/approvals/${id}`)
export const createApproval = (b: ApprovalCreate) => request<ApprovalRequest>('/api/approvals', json('POST', b))
export const approveApproval = (id: number, comment?: string) =>
  request<ApprovalRequest>(`/api/approvals/${id}/approve`, json('POST', comment ? { comment } : {}))
export const rejectApproval = (id: number, comment: string) =>
  request<ApprovalRequest>(`/api/approvals/${id}/reject`, json('POST', { comment }))
export const cancelApproval = (id: number) => request<ApprovalRequest>(`/api/approvals/${id}/cancel`, json('POST'))

export const fetchInboxChannels = () => request<ChannelInfo[]>('/api/inbox/channels')
export const listConversations = (p: { channel?: Channel; status?: InboxStatus; mine?: 'true'; limit?: number; before_at?: string; before_id?: number }) =>
  request<Conversation[]>(`/api/inbox/conversations${qs(p)}`)
export const getConversation = (id: number) => request<ConversationDetail>(`/api/inbox/conversations/${id}`)
export const replyConversation = (id: number, body: string) =>
  request<ConversationDetail>(`/api/inbox/conversations/${id}/messages`, json('POST', { body }))
export interface AppNotification {
  id: number
  kind: string
  title: string
  body: string
  link: string
  created_at: string
  read: boolean
}
export const fetchNotifications = () => request<{ unread_count: number; items: AppNotification[] }>('/api/notifications')
export const markNotificationRead = (id: number) => request<void>(`/api/notifications/${id}/read`, json('POST'))
export const markAllNotificationsRead = () => request<void>('/api/notifications/read-all', json('POST'))
export const updateConversation = (id: number, patch: { assignee_ids?: string[]; status?: InboxStatus; agent_enabled?: boolean }) =>
  request<ConversationDetail>(`/api/inbox/conversations/${id}`, json('PATCH', patch))
export const approveDraft = (id: number, body?: string) =>
  request<ConversationDetail>(`/api/inbox/drafts/${id}/approve`, json('POST', body === undefined ? {} : { body }))
export const rejectDraft = (id: number) => request<ConversationDetail>(`/api/inbox/drafts/${id}/reject`, json('POST'))
export interface StyleInfo {
  style_guide: string
  imported: number
  approved: number
}
export interface StyleImportResult {
  conversations: number
  pairs: number
  added: number
  duplicates: number
  samples: { customer_text: string; reply: string }[]
}
export const fetchStyle = () => request<StyleInfo>('/api/agent/style')
export const importStyle = (b: { format: 'text' | 'facebook'; content: string; staff_names: string[]; dry_run: boolean }) =>
  request<StyleImportResult>('/api/agent/style/import', json('POST', b))
export const saveStyleGuide = (style_guide: string) => request<StyleInfo>('/api/agent/style/guide', json('PUT', { style_guide }))
export const draftStyleGuide = () => request<{ style_guide: string }>('/api/agent/style/guide/draft', json('POST'))
export const clearStyleExamples = () => request<StyleInfo>('/api/agent/style/examples', json('DELETE'))
export interface ZaloPersonalStatus {
  configured: boolean
  state: 'off' | 'bridge_down' | 'logged_out' | 'qr' | 'connecting' | 'connected' | 'kicked' | 'error'
  account_name: string | null
  qr: string | null
  error: string | null
  sync?: { status: 'requesting' | 'waiting_confirm' | 'running' | 'done' | 'error'; days: number; conversations: number; messages: number; error: string | null } | null
  quality: { reviewed: number; exact: number; edited: number; rejected: number; window: number; auto_blocked: string }
}
export const fetchZaloPersonal = () => request<ZaloPersonalStatus>('/api/zalo-personal')
export const zaloPersonalCommand = (cmd: 'login' | 'logout' | 'sync', days?: number) =>
  request<ZaloPersonalStatus>(`/api/zalo-personal/${cmd}${days ? `?days=${days}` : ''}`, json('POST'))
export const simulateIncoming = (b: { channel: Channel; customer_name: string; body: string }) =>
  request<ConversationDetail>('/api/inbox/simulate', json('POST', b))

export interface AttendanceLog {
  id: number
  at: string
  site_name: string
  distance_m: number | null
  explained: boolean
}
export type ExplanationKind = 'in' | 'out' | 'both'
export type ExplanationStatus = 'pending' | 'approved' | 'rejected'
export interface Explanation {
  id: number
  employee: Employee
  work_date: string
  kind: ExplanationKind
  check_in: string | null
  check_out: string | null
  location: 'office' | 'field'
  site_id: number | null
  site_name: string | null
  reason: string
  photo_count: number
  status: ExplanationStatus
  review_note: string | null
  reviewer_name: string | null
  reviewed_at: string | null
  created_at: string
}
export interface AttendanceDay {
  date: string
  employee: Employee
  check_in: AttendanceLog | null
  check_out: AttendanceLog | null
  late_minutes: number
  overtime_minutes: number
}
export interface WorkSite {
  id: number
  name: string
  address: string | null
  map_url: string | null
  lat: number
  lng: number
  radius_m: number
  active: boolean
}
export type WorkSiteInput = Omit<WorkSite, 'id'>
export interface EmployeeDevice {
  employee: Employee
  device_name: string | null
  bound_at: string
}
export interface SiteAssignment {
  id: number
  employee: Employee
  site_id: number
  site_name: string
  date_from: string
  date_to: string | null
  start_time: string | null
  end_time: string | null
}
export interface SiteAssignmentCreate {
  employee_id: string
  site_id: number
  date_from: string
  date_to: string | null
  start_time: string | null
  end_time: string | null
}

export const listAttendance = (p: { date_from: string; date_to: string }) =>
  request<AttendanceDay[]>(`/api/attendance${qs(p)}`)
/** Ảnh chấm công cần header Bearer nên tải qua fetch rồi tạo object URL (nhớ revoke). */
// Ảnh cần header Authorization nên không gán thẳng vào <img src>; tải về rồi tạo blob URL (nhớ revoke).
async function photoBlobUrl(path: string): Promise<string> {
  const headers = new Headers()
  if (token.value) headers.set('Authorization', `Bearer ${token.value}`)
  const r = await fetch(`${BASE_URL}${path}`, { headers })
  if (!r.ok) throw new ApiError(r.status, 'Không tải được ảnh')
  return URL.createObjectURL(await r.blob())
}
export const attendancePhotoUrl = (logId: number) => photoBlobUrl(`/api/attendance/photos/${logId}`)
export const explanationPhotoUrl = (id: number, idx: number) => photoBlobUrl(`/api/attendance/explanations/${id}/photos/${idx}`)
export const listExplanations = (status?: ExplanationStatus, mine = false) =>
  request<Explanation[]>(`/api/attendance/explanations${qs({ status, mine: mine ? 'true' : undefined })}`)
export interface ExplanationCreate {
  work_date: string
  kind: ExplanationKind
  check_in?: string
  check_out?: string
  location: 'office' | 'field'
  site_id?: number
  reason: string
  photos: string[]
}
export const createExplanation = (b: ExplanationCreate) => request<Explanation>('/api/attendance/explanations', json('POST', b))
export const approveExplanation = (id: number, note?: string) =>
  request<Explanation>(`/api/attendance/explanations/${id}/approve`, json('POST', { note: note || null }))
export const rejectExplanation = (id: number, note: string) =>
  request<Explanation>(`/api/attendance/explanations/${id}/reject`, json('POST', { note }))
export const resolveMapsLink = (url: string) => request<{ url: string }>(`/api/maps/resolve${qs({ url })}`)
export const listWorkSites = () => request<WorkSite[]>('/api/work-sites')
export const createWorkSite = (b: WorkSiteInput) => request<WorkSite>('/api/work-sites', json('POST', b))
export const updateWorkSite = (id: number, b: Partial<WorkSiteInput>) => request<WorkSite>(`/api/work-sites/${id}`, json('PATCH', b))
export const deleteWorkSite = (id: number) => request<void>(`/api/work-sites/${id}`, json('DELETE'))
export const listDevices = () => request<EmployeeDevice[]>('/api/employee-devices')
export const unbindDevice = (employeeId: string) => request<void>(`/api/employee-devices/${encodeURIComponent(employeeId)}`, json('DELETE'))
export const listAssignments = (day?: string, mine = false) =>
  request<SiteAssignment[]>(`/api/site-assignments${qs({ day, mine: mine ? 'true' : undefined })}`)
export const createAssignment = (b: SiteAssignmentCreate) => request<SiteAssignment>('/api/site-assignments', json('POST', b))
export const deleteAssignment = (id: number) => request<void>(`/api/site-assignments/${id}`, json('DELETE'))

export async function login(username: string, password: string, remember = false): Promise<void> {
  const r = await request<{ access_token: string }>('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  setToken(r.access_token, remember)
}

export async function logout(): Promise<void> {
  try {
    await request<void>('/api/auth/logout', { method: 'POST' })
  } catch {
    // bỏ qua mọi lỗi: luôn đăng xuất phía client
  }
  clearToken()
}

// ---------- Phân quyền, tài khoản, tổ chức ----------
export type PermAction = 'view' | 'create' | 'edit' | 'delete' | 'approve' | 'export'
export type DataScope = 'own' | 'department' | 'branch' | 'all'
export interface MyPermissions {
  admin: boolean
  screens: Record<string, PermAction[]>
  scopes: Record<string, DataScope>
  flags: string[]
}
export interface PermCatalog {
  actions: Record<PermAction, string>
  modules: { key: string; label: string; scoped: boolean; screens: { path: string; label: string; actions: PermAction[] }[] }[]
  scopes: Record<DataScope, string>
  flags: Record<string, string>
}
export interface RoleOut { id: string; name: string; description: string; is_system: boolean; user_count: number }
export interface RoleMatrix {
  role: RoleOut
  screens: Record<string, PermAction[]>
  scopes: Record<string, DataScope>
  flags: string[]
  audit: { action: string; detail: Record<string, unknown>; at: string; actor_name: string | null }[]
}
export interface AccountOut {
  id: string
  full_name: string
  username: string
  active: boolean
  department_code: string | null
  department_name: string | null
  branch_code: string | null
  branch_name: string | null
  role_ids: string[]
}
export interface AccountInput {
  id?: string
  full_name?: string
  username?: string
  password?: string
  department_code?: string | null
  role_ids?: string[]
  active?: boolean
}
export interface OrgDepartment { code: string; name: string; branch_code: string; branch_name: string; parent_code: string | null }
export interface OrgBranchRow { id: string; code: string; name: string; address: string; manager: string }
export interface OrgDepartmentRow { id: string; code: string; name: string; parent: string; branch: string; head: string; status: string }

export const fetchMyPermissions = () => request<MyPermissions>('/api/me/permissions')
export const fetchPermCatalog = () => request<PermCatalog>('/api/permissions/catalog')
export const listRoles = () => request<RoleOut[]>('/api/roles')
export const createRole = (b: { id?: string; name: string; description: string }) => request<RoleOut>('/api/roles', json('POST', b))
export const updateRole = (id: string, b: { name?: string; description?: string }) => request<RoleOut>(`/api/roles/${encodeURIComponent(id)}`, json('PATCH', b))
export const deleteRole = (id: string) => request<void>(`/api/roles/${encodeURIComponent(id)}`, json('DELETE'))
export const getRoleMatrix = (id: string) => request<RoleMatrix>(`/api/roles/${encodeURIComponent(id)}/permissions`)
export const saveRoleMatrix = (id: string, b: { screens: Record<string, PermAction[]>; scopes: Record<string, DataScope>; flags: string[] }) =>
  request<RoleMatrix>(`/api/roles/${encodeURIComponent(id)}/permissions`, json('PUT', b))
export const listAccounts = () => request<AccountOut[]>('/api/accounts')
export const createAccount = (b: AccountInput) => request<AccountOut>('/api/accounts', json('POST', b))
export const updateAccount = (id: string, b: AccountInput) => request<AccountOut>(`/api/accounts/${encodeURIComponent(id)}`, json('PATCH', b))
export const deleteAccount = (id: string) => request<void>(`/api/accounts/${encodeURIComponent(id)}`, json('DELETE'))
export const listOrgDepartments = () => request<OrgDepartment[]>('/api/org/departments')

// Danh mục tổ chức (bảng thật; phân quyền ở server)
const org = (kind: 'branches' | 'departments') => ({
  list: <T>() => request<T[]>(`/api/org/${kind}`),
  create: <T>(b: object) => request<T>(`/api/org/${kind}`, json('POST', b)),
  update: <T>(code: string, b: object) => request<T>(`/api/org/${kind}/${encodeURIComponent(code)}`, json('PATCH', b)),
  remove: (code: string) => request<void>(`/api/org/${kind}/${encodeURIComponent(code)}`, json('DELETE')),
})
export const orgBranches = org('branches')
export const orgDepartments = org('departments')

// Dữ liệu nghiệp vụ các phân hệ: server kiểm quyền màn hình, phạm vi dữ liệu và ẩn trường nhạy cảm
const rec = (c: string, id?: string) => `/api/records/${encodeURIComponent(c)}${id ? `/${encodeURIComponent(id)}` : ''}`
export const records = {
  list: <T>(c: string) => request<T[]>(rec(c)),
  create: <T>(c: string, b: object) => request<T>(rec(c), json('POST', b)),
  update: <T>(c: string, id: string, b: object) => request<T>(rec(c, id), json('PATCH', b)),
  remove: (c: string, id: string) => request<void>(rec(c, id), json('DELETE')),
}
