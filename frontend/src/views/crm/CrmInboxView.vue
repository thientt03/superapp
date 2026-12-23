<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import {
  fetchAssistant,
  fetchEmployees,
  fetchInboxChannels,
  getConversation,
  listConversations,
  replyConversation,
  simulateIncoming,
  suggestReply,
  updateConversation,
  type Channel,
  type ChannelInfo,
  type Conversation,
  type ConversationDetail,
  type Employee,
  type InboxStatus,
  type Suggestion,
} from '../../api'
import FormModal from '../../components/FormModal.vue'
import PageHeader from '../../components/PageHeader.vue'
import MultiPick from '../../components/MultiPick.vue'
import { dateTime } from '../../format'
import { me } from '../../session'
import { toast } from '../../toast'

const POLL_MS = 10_000
const CHANNEL: Record<Channel, { label: string; badge: string }> = {
  zalo: { label: 'Zalo', badge: 'bg-sky-500' },
  facebook: { label: 'Facebook', badge: 'bg-indigo-600' },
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
const filter = reactive<{ channel: Channel | ''; status: InboxStatus | ''; mine: boolean }>({ channel: '', status: 'open', mine: false })

const current = ref<ConversationDetail | null>(null)
const draft = ref('')
// Gợi ý AI (CSKH Agent): chỉ hiện nút khi backend đã cấu hình agent
const aiEnabled = ref(false)
const suggestion = ref<Suggestion | null>(null)
const suggesting = ref(false)
const lastIsCustomer = computed(() => current.value?.messages.at(-1)?.direction === 'in')
const CONF: Record<Suggestion['confidence'], { label: string; cls: string }> = {
  high: { label: 'AI chắc chắn', cls: 'bg-emerald-50 text-emerald-700' },
  medium: { label: 'AI tương đối chắc', cls: 'bg-amber-50 text-amber-700' },
  low: { label: 'AI không chắc', cls: 'bg-rose-50 text-rose-700' },
}
const sending = ref(false)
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

async function loadList() {
  try {
    items.value = await listConversations({
      channel: filter.channel || undefined,
      status: filter.status || undefined,
      mine: filter.mine ? 'true' : undefined,
    })
  } catch (e) {
    toast((e as Error).message, 'error')
  } finally {
    loading.value = false
  }
}

async function scrollBottom() {
  await nextTick()
  if (thread.value) thread.value.scrollTop = thread.value.scrollHeight
}

async function open(id: number) {
  if (current.value?.id !== id) suggestion.value = null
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
  await loadList()
  if (!current.value) return
  const row = items.value.find((c) => c.id === current.value!.id)
  if (row && row.last_message_at !== current.value.last_message_at) await open(row.id)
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
    apply(await replyConversation(current.value.id, body, suggestion.value?.id))
    draft.value = ''
    suggestion.value = null
    scrollBottom()
  } catch (e) {
    toast((e as Error).message, 'error')
  } finally {
    sending.value = false
  }
}

async function suggest() {
  if (!current.value || suggesting.value) return
  if (draft.value.trim() && !confirm('Thay nội dung đang soạn bằng gợi ý của AI?')) return
  const convId = current.value.id
  suggesting.value = true
  try {
    const s = await suggestReply(convId)
    if (current.value?.id !== convId) return // đã chuyển sang hội thoại khác trong lúc chờ
    suggestion.value = s
    draft.value = s.reply
  } catch (e) {
    toast((e as Error).message, 'error')
  } finally {
    suggesting.value = false
  }
}

function onKey(e: KeyboardEvent) {
  // Enter gửi, Shift+Enter xuống dòng; bỏ qua khi đang gõ dấu tiếng Việt (IME)
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    send()
  }
}

async function patch(p: { assignee_ids?: string[]; status?: InboxStatus }) {
  if (!current.value) return
  try {
    apply(await updateConversation(current.value.id, p))
    toast(p.status === 'done' ? 'Đã đánh dấu xử lý xong' : p.status === 'open' ? 'Đã mở lại hội thoại' : 'Đã cập nhật người phụ trách')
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
  fetchAssistant().then((a) => (aiEnabled.value = a.enabled)).catch(() => {})
  fetchEmployees().then((e) => (employees.value = e)).catch(() => {})
  timer = setInterval(poll, POLL_MS)
})
onUnmounted(() => clearInterval(timer))
watch(filter, loadList)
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

    <div class="grid lg:grid-cols-[22rem_1fr] gap-4 lg:h-[calc(100vh-13rem)] lg:min-h-[32rem]">
      <!-- Danh sách hội thoại -->
      <section :class="['bg-white rounded-2xl border border-slate-200/80 shadow-sm flex-col min-h-0', current ? 'hidden lg:flex' : 'flex']">
        <div class="p-3 border-b border-slate-100 space-y-2">
          <div class="flex flex-wrap gap-1.5" role="group" aria-label="Kênh">
            <button type="button" :class="tab(filter.channel === '')" @click="filter.channel = ''">Tất cả</button>
            <button type="button" :class="tab(filter.channel === 'zalo')" @click="filter.channel = 'zalo'">Zalo</button>
            <button type="button" :class="tab(filter.channel === 'facebook')" @click="filter.channel = 'facebook'">Facebook</button>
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
              <span :class="['absolute -bottom-1 -right-1 px-1 rounded text-[9px] font-bold text-white', CHANNEL[c.channel].badge]">{{ c.channel === 'zalo' ? 'Zalo' : 'FB' }}</span>
            </div>
            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-2">
                <span :class="['truncate text-sm', c.unread ? 'font-bold text-slate-900' : 'font-semibold text-slate-700']">{{ c.customer_name }}</span>
                <span class="ml-auto shrink-0 text-[11px] text-slate-400">{{ shortTime(c.last_message_at) }}</span>
              </div>
              <div class="flex items-center gap-2">
                <span :class="['truncate text-xs', c.unread ? 'text-slate-800' : 'text-slate-500']">{{ c.last_message_preview }}</span>
                <span v-if="c.unread" class="ml-auto shrink-0 min-w-[1.25rem] h-5 px-1.5 rounded-full bg-rose-500 text-white text-[11px] font-bold flex items-center justify-center">{{ c.unread }}</span>
              </div>
              <div class="text-[11px] mt-0.5 truncate" :class="c.assignees.length ? 'text-slate-500' : 'text-amber-600'">
                <i class="fa-solid fa-user-tag mr-1"></i>{{ assigneeText(c) }}
                <span v-if="c.status === 'done'" class="ml-2 text-emerald-600"><i class="fa-solid fa-check mr-0.5"></i>Đã xử lý</span>
              </div>
            </div>
          </button>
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
              <div class="text-xs text-slate-500">qua {{ CHANNEL[current.channel].label }}</div>
            </div>
            <div class="flex items-center gap-2 w-full sm:w-auto">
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
            <div v-for="m in current.messages" :key="m.id" :class="['flex', m.direction === 'out' ? 'justify-end' : 'justify-start']">
              <div class="max-w-[80%]">
                <div
                  :class="[
                    'px-3.5 py-2 rounded-2xl text-sm whitespace-pre-wrap break-words',
                    m.direction === 'out' ? 'bg-brand-600 text-white rounded-br-md' : 'bg-white border border-slate-200 text-slate-800 rounded-bl-md',
                  ]"
                >
                  {{ m.body }}
                </div>
                <div :class="['text-[11px] text-slate-400 mt-1', m.direction === 'out' ? 'text-right' : '']">
                  <span v-if="m.sender">{{ m.sender.full_name }} · </span>{{ dateTime(m.created_at) }}
                </div>
              </div>
            </div>
          </div>

          <div v-if="suggestion" class="flex flex-wrap items-center gap-2 px-3 pt-2 text-xs" data-suggestion>
            <span :class="['px-2 py-0.5 rounded-full font-semibold', CONF[suggestion.confidence].cls]"><i class="fa-solid fa-wand-magic-sparkles mr-1"></i>{{ CONF[suggestion.confidence].label }}</span>
            <span v-if="suggestion.needs_human" class="px-2 py-0.5 rounded-full font-semibold bg-rose-600 text-white">Nên kiểm tra kỹ trước khi gửi</span>
            <span class="text-slate-500 min-w-0 flex-1 truncate" :title="suggestion.reason">{{ suggestion.reason }}</span>
            <button type="button" class="w-6 h-6 rounded-full hover:bg-slate-100 text-slate-400" aria-label="Bỏ gợi ý" @click="suggestion = null; draft = ''">
              <i class="fa-solid fa-xmark"></i>
            </button>
          </div>
          <form class="flex items-end gap-2 p-3 border-t border-slate-100" @submit.prevent="send">
            <button
              v-if="aiEnabled"
              type="button"
              :disabled="suggesting || !lastIsCustomer"
              :title="lastIsCustomer ? 'AI soạn câu trả lời theo văn phong CSKH' : 'Tin cuối không phải của khách'"
              class="h-11 px-3 shrink-0 whitespace-nowrap rounded-xl bg-violet-50 hover:bg-violet-100 text-violet-700 disabled:opacity-50 disabled:cursor-not-allowed text-sm font-semibold"
              @click="suggest"
            >
              <i :class="['fa-solid mr-1', suggesting ? 'fa-spinner fa-spin' : 'fa-wand-magic-sparkles']"></i>{{ suggesting ? 'Đang soạn…' : 'AI gợi ý' }}
            </button>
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
  </div>
</template>
