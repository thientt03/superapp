<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  approveDraft,
  fetchEmployees,
  fetchInboxChannels,
  getConversation,
  listConversations,
  rejectDraft,
  replyConversation,
  simulateIncoming,
  updateConversation,
  type Channel,
  type ChannelInfo,
  type Conversation,
  type ConversationDetail,
  type Employee,
  type InboxStatus,
} from '../../api'
import FormModal from '../../components/FormModal.vue'
import PageHeader from '../../components/PageHeader.vue'
import MultiPick from '../../components/MultiPick.vue'
import { dateTime } from '../../format'
import { me } from '../../session'
import { toast } from '../../toast'

const POLL_MS = 10_000
const PAGE = 50
const CHANNEL: Record<Channel, { label: string; short: string; badge: string }> = {
  zalo: { label: 'Zalo', short: 'Zalo', badge: 'bg-sky-500' },
  facebook: { label: 'Facebook', short: 'FB', badge: 'bg-indigo-600' },
  zalo_personal: { label: 'Zalo cá nhân', short: 'ZCN', badge: 'bg-teal-600' },
}

const channels = ref<ChannelInfo[]>([])
const employees = ref<Employee[]>([])
// Bản thân lên đầu: tự nhận hội thoại là thao tác hay dùng nhất
const employeeOpts = computed(() =>
  [...employees.value]
    .sort((a, b) => Number(b.id === me.value?.id) - Number(a.id === me.value?.id))
    .map((e) => ({ value: e.id, label: e.full_name + (e.id === me.value?.id ? ' (tôi)' : '') })),
)
const items = ref<Conversation[]>([])
const loading = ref(true)
const hasMore = ref(false)
const loadingMore = ref(false)
const filter = reactive<{ channel: Channel | ''; status: InboxStatus | ''; mine: boolean }>({ channel: '', status: 'open', mine: false })

const current = ref<ConversationDetail | null>(null)
const draft = ref('')
const sending = ref(false)
// Nháp của agent: đang sửa nháp nào (gửi bằng ô soạn sẽ thành "duyệt có sửa")
const editingDraftId = ref<number | null>(null)
const editing = computed(() => !!current.value?.draft && editingDraftId.value === current.value.draft.id)
const TOPIC: Record<string, string> = {
  chao_hoi: 'Chào hỏi', gio_lam_viec: 'Giờ làm việc', dia_chi: 'Địa chỉ', hoi_gia: 'Hỏi giá', ton_kho: 'Tồn kho',
  don_hang: 'Đơn hàng', bao_gia: 'Báo giá', khao_sat: 'Khảo sát', lap_dat: 'Lắp đặt', bao_hanh: 'Bảo hành',
  thanh_toan: 'Thanh toán', khieu_nai: 'Khiếu nại', hoan_tien: 'Hoàn tiền', giam_gia: 'Giảm giá', khac: 'Khác',
}
const RISK: Record<string, { label: string; cls: string }> = {
  low: { label: 'Rủi ro thấp', cls: 'bg-emerald-50 text-emerald-700' },
  medium: { label: 'Rủi ro vừa', cls: 'bg-amber-100 text-amber-800' },
  high: { label: 'Rủi ro cao', cls: 'bg-rose-100 text-rose-700' },
}
// Tin đính kèm từ bridge: dòng đầu "[Nhãn] link", chú thích/tên tệp ở các dòng sau.
// Ảnh/sticker chỉ hiện khi link thuộc máy chủ ảnh Zalo: tin khách tự gõ "[Ảnh] link-lạ" không được làm
// trình duyệt nhân viên tự tải link đó. Tệp thì chỉ là link bấm mới mở, nên nhận mọi link http(s).
type Attach =
  | { kind: 'image' | 'sticker'; src: string; caption: string }
  | { kind: 'file'; label: string; href: string; name: string; host: string; caption: string }
const ATTACH = /^\[([^\]\n]{1,20})\] (https?:\/\/\S+)(?:\n([\s\S]*))?$/
const FILE_LABELS = new Set(['Tệp', 'Video', 'Ghi âm', 'Liên kết', 'Tin đặc biệt'])
const FILE_ICON: Record<string, string> = {
  xls: 'fa-file-excel text-emerald-600', xlsx: 'fa-file-excel text-emerald-600', csv: 'fa-file-csv text-emerald-600',
  doc: 'fa-file-word text-blue-600', docx: 'fa-file-word text-blue-600', pdf: 'fa-file-pdf text-rose-600',
  ppt: 'fa-file-powerpoint text-orange-600', pptx: 'fa-file-powerpoint text-orange-600',
  zip: 'fa-file-zipper text-amber-600', rar: 'fa-file-zipper text-amber-600', mp4: 'fa-file-video text-violet-600',
}
function attachOf(body: string): Attach | null {
  const m = ATTACH.exec(body)
  if (!m) return null
  const [, label, link, rest = ''] = m
  let url: URL
  try {
    url = new URL(link)
  } catch {
    return null
  }
  const zaloImage = url.protocol === 'https:' && /(^|\.)(zdn|zadn)\.vn$/.test(url.hostname)
  if ((label === 'Ảnh' || label === 'GIF') && zaloImage) return { kind: 'image', src: link, caption: rest }
  if (label === 'Sticker' && zaloImage) return { kind: 'sticker', src: link, caption: '' }
  if (!FILE_LABELS.has(label)) return null
  const [first = '', ...more] = rest.split('\n')
  let name = first.trim()
  if (!name) {
    try {
      name = decodeURIComponent(url.pathname.split('/').pop() || '') || url.hostname
    } catch {
      name = url.hostname
    }
  }
  return { kind: 'file', label, href: link, name, host: url.hostname, caption: more.join('\n') }
}
const fileIcon = (name: string) => FILE_ICON[name.split('.').pop()?.toLowerCase() ?? ''] ?? 'fa-file text-slate-500'
// Mỗi tin tính một lần, không gọi lại attachOf nhiều lần trong template
const shown = computed(() => (current.value?.messages ?? []).map((m) => ({ m, a: attachOf(m.body) })))
// Dòng xem trước ở danh sách: bỏ link dài của ảnh/tệp, giữ nhãn và chú thích
const preview = (text: string) => text.replace(/^\[([^\]\n]{1,20})\] https?:\/\/\S+\n?/, '[$1] ')
// Ảnh tải xong làm khung chat cao thêm: đang ở cuối thì giữ ở cuối, đang cuộn đọc tin cũ thì thôi
function imageLoaded(e: Event) {
  const t = thread.value
  if (t && t.scrollHeight - t.scrollTop - t.clientHeight <= (e.target as HTMLElement).clientHeight + 80) t.scrollTop = t.scrollHeight
}
// Xem ảnh ngay trong trang: đóng bằng nút X, phím Esc hoặc bấm ra ngoài; Ctrl/Cmd-click vẫn mở tab mới
const viewing = ref<string | null>(null)
const closeViewer = () => (viewing.value = null)
// Các ảnh trong hội thoại đang mở, theo thứ tự tin nhắn: dùng để chuyển ảnh trước/sau
const images = computed(() => shown.value.flatMap(({ a }) => (a?.kind === 'image' ? [a.src] : [])))
const viewIdx = computed(() => (viewing.value ? images.value.indexOf(viewing.value) : -1))
function step(d: number) {
  const i = viewIdx.value + d
  if (i >= 0 && i < images.value.length) viewing.value = images.value[i]
}
const escCloses = (e: KeyboardEvent) => {
  if (e.key === 'Escape') closeViewer()
  else if (e.key === 'ArrowLeft') step(-1)
  else if (e.key === 'ArrowRight') step(1)
}
watch(viewing, (v) => (v ? window.addEventListener('keydown', escCloses) : window.removeEventListener('keydown', escCloses)))
const minutesLeft = (iso: string | null) => (iso ? Math.max(0, Math.ceil((new Date(iso).getTime() - Date.now()) / 60_000)) : null)
const thread = ref<HTMLElement | null>(null)
const composer = ref<HTMLTextAreaElement | null>(null)

// Ô soạn tự cao theo nội dung (tối đa max-h-36), bắt đầu bằng đúng chiều cao 2 nút bên cạnh
watch(draft, async () => {
  await nextTick()
  const el = composer.value
  if (!el) return
  el.style.height = ''
  if (el.scrollHeight > el.clientHeight) el.style.height = `${el.scrollHeight + 2}px`
})

const mockChannels = computed(() => channels.value.filter((c) => !c.connected))

const query = () => ({
  channel: filter.channel || undefined,
  status: filter.status || undefined,
  mine: filter.mine ? ('true' as const) : undefined,
  limit: PAGE,
})
const older = (a: Conversation, b: Conversation) => {
  const d = new Date(a.last_message_at).getTime() - new Date(b.last_message_at).getTime()
  return d < 0 || (d === 0 && a.id < b.id)
}

// Đổi bộ lọc: tải lại từ trang đầu
async function loadList() {
  try {
    items.value = await listConversations(query())
    hasMore.value = items.value.length === PAGE
  } catch (e) {
    toast((e as Error).message, 'error')
  } finally {
    loading.value = false
  }
}

// Trang sau: lấy các hội thoại cũ hơn hội thoại cuối đang hiện
async function loadMore() {
  const last = items.value.at(-1)
  if (!last || loadingMore.value) return
  loadingMore.value = true
  try {
    const page = await listConversations({ ...query(), before_at: last.last_message_at, before_id: last.id })
    const ids = new Set(items.value.map((c) => c.id))
    items.value.push(...page.filter((c) => !ids.has(c.id)))
    hasMore.value = page.length === PAGE
  } catch (e) {
    toast((e as Error).message, 'error')
  } finally {
    loadingMore.value = false
  }
}

// Làm mới định kỳ chỉ tải trang đầu rồi gộp: giữ các trang đã "Xem thêm", hội thoại có tin mới nhảy lên đầu
async function refreshTop() {
  try {
    const page = await listConversations(query())
    if (page.length < PAGE) {
      items.value = page
      hasMore.value = false
      return
    }
    const ids = new Set(page.map((c) => c.id))
    const last = page[page.length - 1]
    items.value = [...page, ...items.value.filter((c) => !ids.has(c.id) && older(c, last))]
  } catch (e) {
    toast((e as Error).message, 'error')
  }
}

async function scrollBottom() {
  await nextTick()
  if (thread.value) thread.value.scrollTop = thread.value.scrollHeight
}

async function open(id: number) {
  if (current.value?.id !== id && editingDraftId.value !== null) cancelEdit()
  try {
    current.value = await getConversation(id)
    const row = items.value.find((c) => c.id === id)
    if (row) row.unread = 0
    scrollBottom()
  } catch (e) {
    toast((e as Error).message, 'error')
  }
}

// Làm mới định kỳ: tin mới từ webhook hiện lên mà không cần tải lại trang
async function poll() {
  await refreshTop()
  if (!current.value) return
  const row = items.value.find((c) => c.id === current.value!.id)
  if (row && (row.last_message_at !== current.value.last_message_at || row.has_draft !== !!current.value.draft)) await open(row.id)
}

function apply(d: ConversationDetail) {
  current.value = d
  const i = items.value.findIndex((c) => c.id === d.id)
  const { messages: _m, ...row } = d
  if (i >= 0) items.value[i] = row
}

async function send() {
  const body = draft.value.trim()
  if (!body || !current.value || sending.value) return
  sending.value = true
  try {
    apply(editing.value ? await approveDraft(current.value.draft!.id, body) : await replyConversation(current.value.id, body))
    draft.value = ''
    editingDraftId.value = null
    scrollBottom()
  } catch (e) {
    toast((e as Error).message, 'error')
  } finally {
    sending.value = false
  }
}

async function decideDraft(action: 'approve' | 'reject') {
  const d = current.value?.draft
  if (!d || sending.value) return
  sending.value = true
  try {
    apply(action === 'approve' ? await approveDraft(d.id) : await rejectDraft(d.id))
    toast(action === 'approve' ? 'Đã gửi nháp của Agent' : 'Đã bỏ nháp')
    scrollBottom()
  } catch (e) {
    toast((e as Error).message, 'error')
    if (current.value) open(current.value.id) // nháp có thể đã bị thay bởi tin mới
  } finally {
    sending.value = false
  }
}
function editDraft() {
  const d = current.value?.draft
  if (!d) return
  draft.value = d.reply
  editingDraftId.value = d.id
  nextTick(() => composer.value?.focus())
}
function cancelEdit() {
  editingDraftId.value = null
  draft.value = ''
}

function onKey(e: KeyboardEvent) {
  // Enter gửi, Shift+Enter xuống dòng; bỏ qua khi đang gõ dấu tiếng Việt (IME)
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    send()
  }
}

async function patch(p: { assignee_ids?: string[]; status?: InboxStatus; agent_enabled?: boolean }) {
  if (!current.value) return
  try {
    apply(await updateConversation(current.value.id, p))
    toast(
      p.status === 'done' ? 'Đã đánh dấu xử lý xong'
      : p.status === 'open' ? 'Đã mở lại hội thoại'
      : p.agent_enabled !== undefined ? (p.agent_enabled ? 'Đã bật Agent cho hội thoại này' : 'Đã tắt Agent cho hội thoại này')
      : 'Đã cập nhật người phụ trách',
    )
    loadList()
  } catch (e) {
    toast((e as Error).message, 'error')
  }
}


// Danh sách: 2 tên đầu + số người còn lại cho gọn
const assigneeText = (c: Conversation) => {
  const n = c.assignees.map((a) => a.full_name)
  return !n.length ? 'Chưa giao' : n.slice(0, 2).join(', ') + (n.length > 2 ? ` +${n.length - 2}` : '')
}

const shortTime = (iso: string) => {
  const d = new Date(iso)
  const today = new Date()
  return d.toDateString() === today.toDateString()
    ? d.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' })
}
const initial = (name: string) => name.trim().charAt(0).toUpperCase()

// ----- Giả lập tin đến (khi kênh chưa kết nối thật) -----
const sim = ref<{ channel: Channel; customer_name: string; body: string } | null>(null)
const simBusy = ref(false)
const simError = ref('')
function openSim() {
  simError.value = ''
  sim.value = { channel: mockChannels.value[0]?.channel ?? 'zalo', customer_name: '', body: '' }
}
async function submitSim() {
  const s = sim.value!
  if (!s.customer_name.trim() || !s.body.trim()) {
    simError.value = 'Nhập tên khách và nội dung tin nhắn'
    return
  }
  simBusy.value = true
  try {
    const d = await simulateIncoming({ channel: s.channel, customer_name: s.customer_name.trim(), body: s.body.trim() })
    sim.value = null
    toast('Đã tạo tin nhắn đến')
    await loadList()
    await open(d.id)
  } catch (e) {
    simError.value = (e as Error).message
  } finally {
    simBusy.value = false
  }
}

const inp = 'w-full rounded-lg border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500'
const tab = (on: boolean) =>
  `px-3 py-1.5 rounded-full text-xs font-semibold ${on ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'}`

let timer: ReturnType<typeof setInterval> | undefined
onMounted(async () => {
  loadList()
  fetchInboxChannels().then((c) => (channels.value = c)).catch(() => {})
  fetchEmployees().then((e) => (employees.value = e)).catch(() => {})
  timer = setInterval(poll, POLL_MS)
})
onUnmounted(() => {
  clearInterval(timer)
  window.removeEventListener('keydown', escCloses)
})
watch(filter, loadList)
// Mở thẳng một hội thoại từ thông báo: /crm/inbox?c=<id>
const route = useRoute()
watch(
  () => route.query.c,
  (c) => {
    const id = Number(c)
    if (Number.isInteger(id) && id > 0) open(id)
  },
  { immediate: true },
)
</script>

<template>
  <div class="space-y-4">
    <PageHeader title="Hộp Thư Zalo & Facebook" subtitle="Gom tin nhắn Zalo OA và Fanpage Facebook về một nơi, trả lời và giao người phụ trách.">
      <span
        v-for="c in channels"
        :key="c.channel"
        :class="['hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold', c.connected ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700']"
        :title="c.connected ? 'Đã kết nối' : 'Chưa có token: đang chạy chế độ giả lập'"
      >
        <span :class="['w-1.5 h-1.5 rounded-full', c.connected ? 'bg-emerald-500' : 'bg-amber-500']"></span>
        {{ CHANNEL[c.channel].label }}: {{ c.connected ? 'Đã kết nối' : 'Giả lập' }}
      </span>
      <button v-if="mockChannels.length" type="button" class="px-3 py-2 rounded-xl bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold" @click="openSim">
        <i class="fa-solid fa-flask mr-1"></i>Giả lập tin đến
      </button>
    </PageHeader>

    <div class="grid grid-cols-[minmax(0,1fr)] lg:grid-cols-[22rem_minmax(0,1fr)] gap-4 lg:h-[calc(100vh-13rem)] lg:min-h-[32rem]">
      <!-- Danh sách hội thoại -->
      <section :class="['bg-white rounded-2xl border border-slate-200/80 shadow-sm flex-col min-h-0 min-w-0', current ? 'hidden lg:flex' : 'flex']">
        <div class="p-3 border-b border-slate-100 space-y-2">
          <div class="flex flex-wrap gap-1.5" role="group" aria-label="Kênh">
            <button type="button" :class="tab(filter.channel === '')" @click="filter.channel = ''">Tất cả</button>
            <button type="button" :class="tab(filter.channel === 'zalo')" @click="filter.channel = 'zalo'">Zalo</button>
            <button type="button" :class="tab(filter.channel === 'facebook')" @click="filter.channel = 'facebook'">Facebook</button>
            <button type="button" :class="tab(filter.channel === 'zalo_personal')" @click="filter.channel = 'zalo_personal'">Zalo cá nhân</button>
          </div>
          <div class="flex items-center gap-2">
            <select v-model="filter.status" aria-label="Trạng thái" class="flex-1 rounded-lg border border-slate-200 px-3 py-1.5 text-xs">
              <option value="open">Đang mở</option>
              <option value="done">Đã xử lý</option>
              <option value="">Tất cả trạng thái</option>
            </select>
            <label class="flex items-center gap-1.5 text-xs text-slate-600 whitespace-nowrap">
              <input v-model="filter.mine" type="checkbox" class="rounded" /> Giao cho tôi
            </label>
          </div>
        </div>
        <div class="flex-1 overflow-y-auto min-h-0 max-h-[70vh] lg:max-h-none">
          <p v-if="loading" class="p-6 text-center text-sm text-slate-400">Đang tải…</p>
          <p v-else-if="!items.length" class="p-6 text-center text-sm text-slate-400">Không có hội thoại nào</p>
          <button
            v-for="c in items"
            :key="c.id"
            type="button"
            :data-conv="c.id"
            :class="['w-full text-left flex gap-3 px-3 py-3 border-b border-slate-50 hover:bg-slate-50', current?.id === c.id ? 'bg-brand-50/60' : '']"
            @click="open(c.id)"
          >
            <div class="relative shrink-0">
              <div class="w-10 h-10 rounded-full bg-slate-200 text-slate-600 font-bold flex items-center justify-center">{{ initial(c.customer_name) }}</div>
              <span :class="['absolute -bottom-1 -right-1 px-1 rounded text-[9px] font-bold text-white', CHANNEL[c.channel].badge]">{{ CHANNEL[c.channel].short }}</span>
            </div>
            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-2">
                <span :class="['truncate text-sm', c.unread ? 'font-bold text-slate-900' : 'font-semibold text-slate-700']"
                  ><i v-if="c.is_group" class="fa-solid fa-users text-[11px] text-slate-400 mr-1" title="Nhóm"></i>{{ c.customer_name }}</span
                >
                <span class="ml-auto shrink-0 text-[11px] text-slate-400">{{ shortTime(c.last_message_at) }}</span>
              </div>
              <div class="flex items-center gap-2">
                <span :class="['truncate text-xs', c.unread ? 'text-slate-800' : 'text-slate-500']">{{ preview(c.last_message_preview) }}</span>
                <span v-if="c.unread" class="ml-auto shrink-0 min-w-[1.25rem] h-5 px-1.5 rounded-full bg-rose-500 text-white text-[11px] font-bold flex items-center justify-center">{{ c.unread }}</span>
              </div>
              <div class="text-[11px] mt-0.5 truncate" :class="c.assignees.length ? 'text-slate-500' : 'text-amber-600'">
                <i class="fa-solid fa-user-tag mr-1"></i>{{ assigneeText(c) }}
                <span v-if="c.has_draft" class="ml-2 px-1.5 rounded bg-amber-100 text-amber-800 font-semibold"><i class="fa-solid fa-robot mr-0.5"></i>Chờ duyệt</span>
                <span v-if="c.status === 'done'" class="ml-2 text-emerald-600"><i class="fa-solid fa-check mr-0.5"></i>Đã xử lý</span>
              </div>
            </div>
          </button>
          <div v-if="!loading && hasMore" class="p-3 text-center">
            <button type="button" :disabled="loadingMore" class="h-9 px-4 rounded-lg bg-slate-100 hover:bg-slate-200 disabled:opacity-50 text-slate-700 text-xs font-semibold" @click="loadMore">
              <i :class="['fa-solid mr-1', loadingMore ? 'fa-spinner fa-spin' : 'fa-angles-down']"></i>Xem thêm hội thoại
            </button>
          </div>
        </div>
      </section>

      <!-- Khung chat -->
      <section :class="['bg-white rounded-2xl border border-slate-200/80 shadow-sm flex-col min-h-0', current ? 'flex' : 'hidden lg:flex']">
        <div v-if="!current" class="flex-1 flex flex-col items-center justify-center text-slate-400 p-10">
          <i class="fa-regular fa-comments text-4xl mb-3"></i>
          <p class="text-sm">Chọn một hội thoại để xem và trả lời</p>
        </div>
        <template v-else>
          <div class="flex flex-wrap items-center gap-3 px-4 py-3 border-b border-slate-100">
            <button type="button" class="lg:hidden w-8 h-8 rounded-full hover:bg-slate-100 text-slate-500" aria-label="Quay lại danh sách" @click="current = null">
              <i class="fa-solid fa-arrow-left"></i>
            </button>
            <div class="min-w-0 flex-1">
              <div class="font-bold text-slate-800 truncate">{{ current.customer_name }}</div>
              <div class="text-xs text-slate-500">{{ current.is_group ? 'Nhóm ' : '' }}qua {{ CHANNEL[current.channel].label }}</div>
            </div>
            <div class="flex flex-wrap items-center gap-2 w-full sm:w-auto">
              <MultiPick
                :model-value="current.assignees.map((a) => a.id)"
                :options="employeeOpts"
                placeholder="Chưa giao"
                search-title="Tìm người phụ trách"
                aria-label="Người phụ trách"
                button-class="flex-1 min-w-0 sm:flex-none sm:w-48 h-8 rounded-lg border border-slate-200 px-3 text-xs hover:border-slate-300"
                @update:model-value="(v) => patch({ assignee_ids: v })"
              />
              <button
                type="button"
                :aria-pressed="current.agent_enabled"
                :title="current.agent_enabled ? 'Agent đang soạn nháp cho hội thoại này, bấm để tắt' : 'Agent đang tắt cho hội thoại này, bấm để bật'"
                :class="['h-8 px-3 shrink-0 whitespace-nowrap rounded-lg text-xs font-semibold', current.agent_enabled ? 'bg-violet-50 text-violet-700 hover:bg-violet-100' : 'bg-slate-100 text-slate-500 hover:bg-slate-200']"
                @click="patch({ agent_enabled: !current.agent_enabled })"
              >
                <i class="fa-solid fa-robot mr-1"></i>{{ current.agent_enabled ? 'Agent bật' : 'Agent tắt' }}
              </button>
              <button
                v-if="current.status === 'open'"
                type="button"
                class="h-8 px-3 shrink-0 whitespace-nowrap rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold"
                @click="patch({ status: 'done' })"
              >
                <i class="fa-solid fa-check mr-1"></i>Đã xử lý
              </button>
              <button v-else type="button" class="h-8 px-3 shrink-0 whitespace-nowrap rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold" @click="patch({ status: 'open' })">
                <i class="fa-solid fa-rotate-left mr-1"></i>Mở lại
              </button>
            </div>
          </div>

          <div ref="thread" class="flex-1 overflow-y-auto min-h-[18rem] max-h-[60vh] lg:max-h-none px-4 py-4 space-y-3 bg-slate-50/60">
            <div v-for="{ m, a } in shown" :key="m.id" :class="['flex', m.direction === 'out' ? 'justify-end' : 'justify-start']">
              <div class="max-w-[80%]">
                <img
                  v-if="a?.kind === 'sticker'"
                  :src="a.src"
                  alt="Sticker"
                  loading="lazy"
                  referrerpolicy="no-referrer"
                  class="w-28 h-28 object-contain"
                  @load="imageLoaded"
                />
                <div
                  v-else
                  :class="[
                    'px-3.5 py-2 rounded-2xl text-sm whitespace-pre-wrap break-words',
                    m.direction === 'in' ? 'bg-white border border-slate-200 text-slate-800 rounded-bl-md' : m.by_agent ? 'bg-violet-600 text-white rounded-br-md' : 'bg-brand-600 text-white rounded-br-md',
                  ]"
                >
                  <template v-if="a?.kind === 'image'">
                    <a :href="a.src" target="_blank" rel="noopener noreferrer" class="block -mx-1.5 -mt-0.5 cursor-zoom-in" title="Xem ảnh" @click.exact.prevent="viewing = a.src">
                      <img :src="a.src" alt="Ảnh trong tin nhắn" loading="lazy" referrerpolicy="no-referrer" class="max-w-full max-h-72 rounded-xl object-contain" @load="imageLoaded" />
                    </a>
                    <div v-if="a.caption" class="mt-1.5">{{ a.caption }}</div>
                  </template>
                  <template v-else-if="a?.kind === 'file'">
                    <a
                      :href="a.href"
                      target="_blank"
                      rel="noopener noreferrer"
                      data-file
                      :class="['flex items-center gap-3 -mx-1 rounded-xl p-2 min-w-[14rem] whitespace-normal', m.direction === 'in' ? 'bg-slate-50 hover:bg-slate-100' : 'bg-white/15 hover:bg-white/25']"
                      :title="`Tải về ${a.name}`"
                    >
                      <i :class="['fa-solid text-2xl shrink-0', a.label === 'Liên kết' ? 'fa-link text-sky-600' : fileIcon(a.name), m.direction === 'in' ? '' : '!text-white']"></i>
                      <span class="min-w-0 flex-1">
                        <span class="block font-semibold truncate">{{ a.name }}</span>
                        <span :class="['block text-[11px] truncate', m.direction === 'in' ? 'text-slate-500' : 'text-white/80']">{{ a.label }} · {{ a.host }}</span>
                      </span>
                      <i :class="['fa-solid shrink-0', a.label === 'Liên kết' ? 'fa-arrow-up-right-from-square' : 'fa-download']" aria-hidden="true"></i>
                    </a>
                    <div v-if="a.caption" class="mt-1.5">{{ a.caption }}</div>
                  </template>
                  <template v-else>{{ m.body }}</template>
                </div>
                <div :class="['text-[11px] text-slate-400 mt-1', m.direction === 'out' ? 'text-right' : '']">
                  <span v-if="m.by_agent" class="text-violet-600 font-semibold"><i class="fa-solid fa-robot mr-0.5"></i>Agent · </span>
                  <span v-else-if="m.sender">{{ m.sender.full_name }} · </span>
                  <span v-else-if="m.sender_name">{{ m.sender_name }}{{ m.direction === 'out' ? ' (từ điện thoại)' : '' }} · </span>{{ dateTime(m.created_at) }}
                </div>
              </div>
            </div>
          </div>

          <div v-if="current.draft && !editing" data-draft class="mx-3 mt-3 rounded-xl border border-amber-200 bg-amber-50/70 p-3">
            <div class="flex flex-wrap items-center gap-1.5 text-xs">
              <span class="font-semibold text-violet-700"><i class="fa-solid fa-robot mr-1"></i>Nháp của Agent</span>
              <span class="px-1.5 py-0.5 rounded bg-white text-slate-700 border border-slate-200">{{ TOPIC[current.draft.topic] ?? current.draft.topic }}</span>
              <span :class="['px-1.5 py-0.5 rounded font-semibold', RISK[current.draft.risk]?.cls]">{{ RISK[current.draft.risk]?.label }}</span>
              <span v-if="current.draft.expires_at" class="ml-auto text-slate-500"><i class="fa-regular fa-clock mr-0.5"></i>còn {{ minutesLeft(current.draft.expires_at) }} phút</span>
            </div>
            <p class="mt-2 text-sm text-slate-800 whitespace-pre-wrap break-words">{{ current.draft.reply }}</p>
            <p class="mt-1.5 text-xs text-amber-800"><i class="fa-solid fa-circle-info mr-1"></i>Cần duyệt: {{ current.draft.review_reason }}</p>
            <details class="mt-1 text-xs text-slate-600">
              <summary class="cursor-pointer select-none text-slate-500 hover:text-slate-700">Lý do và dữ liệu Agent đã tra</summary>
              <p class="mt-1">{{ current.draft.reason }}</p>
              <ul v-if="current.draft.facts.length" class="mt-1 list-disc pl-4 space-y-0.5">
                <li v-for="(f, i) in current.draft.facts" :key="i" class="break-words">{{ f }}</li>
              </ul>
              <p v-else class="mt-1 text-slate-400">Không tra cứu dữ liệu nào</p>
            </details>
            <div class="mt-2.5 flex flex-wrap gap-2">
              <button type="button" :disabled="sending" class="h-9 px-4 rounded-lg bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-xs font-semibold" @click="decideDraft('approve')">
                <i class="fa-solid fa-paper-plane mr-1"></i>Gửi nháp
              </button>
              <button type="button" :disabled="sending" class="h-9 px-4 rounded-lg bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 text-xs font-semibold" @click="editDraft">
                <i class="fa-solid fa-pen mr-1"></i>Sửa
              </button>
              <button type="button" :disabled="sending" class="h-9 px-4 rounded-lg text-slate-500 hover:text-rose-600 hover:bg-rose-50 text-xs font-semibold" @click="decideDraft('reject')">
                <i class="fa-solid fa-xmark mr-1"></i>Bỏ
              </button>
            </div>
          </div>
          <div v-if="editing" class="mx-3 mt-3 flex items-center gap-2 text-xs text-violet-700">
            <i class="fa-solid fa-pen"></i><span>Đang sửa nháp của Agent, bấm Gửi để duyệt bản đã sửa</span>
            <button type="button" class="ml-auto text-slate-500 hover:text-slate-700 underline" @click="cancelEdit">Huỷ sửa</button>
          </div>
          <form class="flex items-end gap-2 p-3 border-t border-slate-100" @submit.prevent="send">
            <textarea
              ref="composer"
              v-model="draft"
              rows="1"
              maxlength="2000"
              aria-label="Nội dung trả lời"
              :placeholder="`Trả lời qua ${CHANNEL[current.channel].label}… (Shift+Enter để xuống dòng)`"
              class="block w-full h-11 max-h-36 resize-none rounded-xl border border-slate-200 px-3 py-[11px] text-sm leading-5 focus:outline-none focus:ring-2 focus:ring-brand-500"
              @keydown="onKey"
            ></textarea>
            <button
              type="submit"
              :disabled="sending || !draft.trim()"
              class="h-11 px-4 shrink-0 whitespace-nowrap rounded-xl bg-brand-600 hover:bg-brand-700 disabled:opacity-50 disabled:cursor-not-allowed text-white text-sm font-semibold"
            >
              <i class="fa-solid fa-paper-plane mr-1"></i>Gửi
            </button>
          </form>
        </template>
      </section>
    </div>

    <FormModal v-if="sim" title="Giả lập tin nhắn đến" :busy="simBusy" submit-label="Tạo tin nhắn" @close="sim = null" @submit="submitSim">
      <p class="text-xs text-slate-500">Dùng để chạy thử khi kênh chưa kết nối token thật. Cùng tên khách sẽ gộp vào một hội thoại.</p>
      <div>
        <label for="sim-channel" class="block text-xs font-semibold text-slate-600 mb-1">Kênh</label>
        <select id="sim-channel" v-model="sim.channel" :class="inp">
          <option v-for="c in mockChannels" :key="c.channel" :value="c.channel">{{ CHANNEL[c.channel].label }}</option>
        </select>
      </div>
      <div>
        <label for="sim-name" class="block text-xs font-semibold text-slate-600 mb-1">Tên khách <span class="text-rose-500">*</span></label>
        <input id="sim-name" v-model="sim.customer_name" maxlength="200" :class="inp" placeholder="VD: Anh Hoàng" />
      </div>
      <div>
        <label for="sim-body" class="block text-xs font-semibold text-slate-600 mb-1">Nội dung <span class="text-rose-500">*</span></label>
        <textarea id="sim-body" v-model="sim.body" rows="3" maxlength="2000" :class="inp" placeholder="VD: Bên mình báo giá giúp anh nhé"></textarea>
      </div>
      <p v-if="simError" class="text-xs text-rose-600">{{ simError }}</p>
    </FormModal>

    <Teleport to="body">
    <div v-if="viewing" data-viewer role="dialog" aria-modal="true" aria-label="Xem ảnh" class="fixed inset-0 z-50 bg-black flex flex-col">
      <div class="relative flex-1 min-h-0 flex items-center justify-center" @click.self="closeViewer">
        <img :src="viewing" alt="Ảnh trong tin nhắn" referrerpolicy="no-referrer" class="max-w-full max-h-full object-contain" />
        <button v-if="viewIdx > 0" type="button" title="Ảnh trước (←)" aria-label="Ảnh trước" class="absolute left-4 top-1/2 -translate-y-1/2 w-12 h-12 rounded-full bg-black/60 hover:bg-black/80 ring-1 ring-white/30 text-white text-lg shadow-lg" @click="step(-1)">
          <i class="fa-solid fa-chevron-left" aria-hidden="true"></i>
        </button>
        <button v-if="viewIdx >= 0 && viewIdx < images.length - 1" type="button" title="Ảnh sau (→)" aria-label="Ảnh sau" class="absolute right-4 top-1/2 -translate-y-1/2 w-12 h-12 rounded-full bg-black/60 hover:bg-black/80 ring-1 ring-white/30 text-white text-lg shadow-lg" @click="step(1)">
          <i class="fa-solid fa-chevron-right" aria-hidden="true"></i>
        </button>
      </div>
      <div class="h-14 shrink-0 flex items-center justify-end gap-2 px-4 bg-black/90 border-t border-white/10">
        <span v-if="images.length > 1" data-counter class="mr-auto text-sm text-white/70">{{ viewIdx + 1 }} / {{ images.length }}</span>
        <a :href="viewing" target="_blank" rel="noopener noreferrer" title="Mở ảnh gốc" aria-label="Mở ảnh gốc" class="w-10 h-10 rounded-full flex items-center justify-center text-white/80 hover:bg-white/15 hover:text-white">
          <i class="fa-solid fa-arrow-up-right-from-square" aria-hidden="true"></i>
        </a>
        <button type="button" title="Đóng (Esc)" aria-label="Đóng ảnh" class="w-10 h-10 rounded-full flex items-center justify-center text-white text-xl hover:bg-white/15" @click="closeViewer">
          <i class="fa-solid fa-xmark" aria-hidden="true"></i>
        </button>
      </div>
    </div>
    </Teleport>
  </div>
</template>
