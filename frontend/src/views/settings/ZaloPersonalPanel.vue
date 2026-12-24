<script setup lang="ts">
// Kết nối số Zalo chung của công ty (qua zalo-bridge) và đánh giá chất lượng nháp agent trên kênh này.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { fetchZaloPersonal, zaloPersonalCommand, type ZaloPersonalStatus } from '../../api'
import { can } from '../../session'
import { toast } from '../../toast'

const s = ref<ZaloPersonalStatus | null>(null)
const busy = ref('')
let timer: ReturnType<typeof setTimeout> | undefined

const STATE: Record<ZaloPersonalStatus['state'], { text: string; cls: string; icon: string }> = {
  off: { text: 'Chưa cấu hình', cls: 'text-slate-500', icon: 'fa-plug-circle-xmark' },
  bridge_down: { text: 'Không kết nối được zalo-bridge', cls: 'text-rose-600', icon: 'fa-triangle-exclamation' },
  logged_out: { text: 'Chưa đăng nhập', cls: 'text-amber-600', icon: 'fa-right-to-bracket' },
  qr: { text: 'Chờ quét mã QR', cls: 'text-sky-600', icon: 'fa-qrcode' },
  connecting: { text: 'Đang kết nối…', cls: 'text-sky-600', icon: 'fa-spinner fa-spin' },
  connected: { text: 'Đã kết nối', cls: 'text-emerald-700', icon: 'fa-circle-check' },
  kicked: { text: 'Bị ngắt do đăng nhập nơi khác', cls: 'text-rose-600', icon: 'fa-user-slash' },
  error: { text: 'Lỗi', cls: 'text-rose-600', icon: 'fa-triangle-exclamation' },
}
const st = computed(() => (s.value ? STATE[s.value.state] ?? STATE.error : null))
const pct = computed(() => (s.value?.quality.reviewed ? Math.round((100 * s.value.quality.exact) / s.value.quality.reviewed) : 0))
const editable = can('/settings/agent', 'edit')
const days = ref(30)
const syncing = computed(() => ['requesting', 'waiting_confirm', 'running'].includes(s.value?.sync?.status ?? ''))
const SYNC: Record<string, string> = {
  requesting: 'Đang gửi yêu cầu tới điện thoại…',
  waiting_confirm: 'Mở Zalo trên điện thoại của số công ty và bấm đồng ý đồng bộ tin nhắn.',
  running: 'Điện thoại đang gửi tin cũ…',
}

async function load() {
  clearTimeout(timer)
  try {
    s.value = await fetchZaloPersonal()
  } catch (e) {
    toast((e as Error).message, 'error')
    return
  }
  // Đang chờ quét QR / đang nối thì hỏi lại thường xuyên để thấy mã mới và trạng thái
  if (s.value.state === 'qr' || s.value.state === 'connecting' || syncing.value) timer = setTimeout(load, 2500)
}
onMounted(load)
onBeforeUnmount(() => clearTimeout(timer))

async function cmd(c: 'login' | 'logout' | 'sync') {
  if (c === 'logout' && !confirm('Ngắt kết nối số Zalo công ty khỏi ERP? Lần sau phải quét QR lại.')) return
  busy.value = c
  try {
    s.value = await zaloPersonalCommand(c, c === 'sync' ? days.value : undefined)
    if (c !== 'logout') timer = setTimeout(load, 1500)
  } catch (e) {
    toast((e as Error).message, 'error')
  } finally {
    busy.value = ''
  }
}
</script>

<template>
  <section v-if="s && st" class="bg-white rounded-2xl border border-slate-200 p-5 space-y-4" data-zalo-personal>
    <div class="flex flex-wrap items-start gap-3">
      <div class="min-w-[16rem] flex-1">
        <h2 class="font-bold text-slate-800">Zalo cá nhân (số chung công ty)</h2>
        <p class="text-xs text-slate-500 mt-0.5">Tin nhắn 1-1 và nhóm về Hộp thư. Tin cũ được kéo về làm ngữ cảnh và để agent học cách nhân viên trả lời.</p>
      </div>
      <div :class="['text-sm font-semibold', st.cls]" data-state>
        <i :class="['fa-solid mr-1', st.icon]"></i>{{ st.text }}<span v-if="s.state === 'connected' && s.account_name" class="text-slate-600 font-normal">: {{ s.account_name }}</span>
      </div>
    </div>

    <p v-if="s.state === 'off'" class="text-xs text-slate-500 bg-slate-50 rounded-xl p-3">
      Chạy <b>zalo-bridge</b> rồi đặt <code>ZALO_BRIDGE_URL</code> và <code>ZALO_BRIDGE_SECRET</code> trong backend/.env (xem zalo-bridge/README.md).
    </p>
    <p v-if="s.error" class="text-xs text-rose-700 bg-rose-50 rounded-xl p-3 break-words">{{ s.error }}</p>

    <div v-if="s.state === 'qr'" class="flex flex-wrap items-center gap-4">
      <img v-if="s.qr" :src="s.qr" alt="Mã QR đăng nhập Zalo" class="w-44 h-44 rounded-xl border border-slate-200" />
      <div v-else class="w-44 h-44 rounded-xl border border-slate-200 grid place-items-center text-slate-400"><i class="fa-solid fa-spinner fa-spin text-xl"></i></div>
      <ol class="text-xs text-slate-600 space-y-1 list-decimal pl-4 max-w-xs">
        <li>Mở Zalo trên điện thoại của <b>số công ty</b>.</li>
        <li>Bấm biểu tượng quét QR, quét mã bên cạnh rồi xác nhận đăng nhập.</li>
        <li>Không mở Zalo Web/PC của số này ở máy khác, nếu không ERP sẽ bị ngắt.</li>
      </ol>
    </div>

    <div v-if="editable && s.configured" class="flex flex-wrap gap-2">
      <button
        v-if="s.state !== 'connected' && s.state !== 'connecting' && s.state !== 'bridge_down'"
        type="button"
        :disabled="!!busy"
        class="h-10 px-4 rounded-lg bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm font-semibold"
        @click="cmd('login')"
      >
        <i :class="['fa-solid mr-1', busy === 'login' ? 'fa-spinner fa-spin' : 'fa-qrcode']"></i>{{ s.state === 'qr' ? 'Lấy mã QR mới' : 'Kết nối' }}
      </button>
      <template v-if="s.state === 'connected'">
        <label for="zp-days" class="sr-only">Số ngày tin cũ</label>
        <select id="zp-days" v-model.number="days" :disabled="syncing" class="h-10 rounded-lg border border-slate-200 px-2 text-sm">
          <option :value="7">7 ngày</option>
          <option :value="30">30 ngày</option>
          <option :value="90">90 ngày</option>
          <option :value="180">180 ngày</option>
          <option :value="365">1 năm</option>
        </select>
        <button type="button" :disabled="!!busy || syncing" class="h-10 px-4 rounded-lg bg-slate-100 hover:bg-slate-200 disabled:opacity-50 text-slate-700 text-sm font-semibold" @click="cmd('sync')">
          <i :class="['fa-solid mr-1', busy === 'sync' || syncing ? 'fa-spinner fa-spin' : 'fa-mobile-screen']"></i>Đồng bộ tin cũ từ điện thoại
        </button>
      </template>
      <button type="button" :disabled="!!busy" class="h-10 px-3 rounded-lg text-slate-500 hover:bg-slate-100 text-sm" title="Làm mới trạng thái" aria-label="Làm mới trạng thái" @click="load">
        <i class="fa-solid fa-rotate"></i>
      </button>
      <button v-if="s.state === 'connected' || s.state === 'kicked'" type="button" :disabled="!!busy" class="h-10 px-3 ml-auto rounded-lg text-slate-500 hover:text-rose-600 hover:bg-rose-50 text-sm" @click="cmd('logout')">
        <i class="fa-solid fa-link-slash mr-1"></i>Ngắt kết nối
      </button>
    </div>

    <p v-if="s.sync" data-sync :class="['text-xs rounded-xl p-3 break-words', s.sync.status === 'error' ? 'bg-rose-50 text-rose-700' : s.sync.status === 'done' ? 'bg-emerald-50 text-emerald-800' : 'bg-sky-50 text-sky-800']">
      <template v-if="s.sync.status === 'done'">
        <i class="fa-solid fa-circle-check mr-1"></i>Đã đồng bộ {{ s.sync.days }} ngày: {{ s.sync.conversations }} hội thoại, {{ s.sync.messages }} tin. Hội thoại hiện trong Hộp thư, tab Zalo cá nhân. Thiếu hội thoại cũ hơn thì chọn khoảng thời gian dài hơn rồi đồng bộ lại (tin đã có không bị nhân đôi).
        <span v-if="s.sync.error" class="block mt-1 text-amber-700">{{ s.sync.error }}</span>
      </template>
      <template v-else-if="s.sync.status === 'error'"><i class="fa-solid fa-triangle-exclamation mr-1"></i>{{ s.sync.error }}</template>
      <template v-else>
        <i class="fa-solid fa-spinner fa-spin mr-1"></i>{{ SYNC[s.sync.status] }}
        <span v-if="s.sync.messages">Đã nhận {{ s.sync.messages }} tin.</span>
      </template>
    </p>
    <p v-else-if="s.state === 'connected'" class="text-xs text-slate-500">
      Tin chat 1-1 của Zalo cá nhân chỉ lưu trên điện thoại. Bấm <b>Đồng bộ tin cũ từ điện thoại</b> rồi đồng ý trên điện thoại (điện thoại cần mở mạng) để kéo về.
    </p>

    <div class="rounded-xl bg-slate-50 border border-slate-200 p-3 text-sm space-y-1" data-quality>
      <p class="font-semibold text-slate-700">Đánh giá nháp agent trên kênh này ({{ s.quality.reviewed }}/{{ s.quality.window }} nháp gần nhất đã xử lý)</p>
      <p class="text-xs text-slate-600">
        Duyệt nguyên văn <b class="text-emerald-700">{{ s.quality.exact }}</b> · Phải sửa <b class="text-amber-700">{{ s.quality.edited }}</b> · Từ chối
        <b class="text-rose-700">{{ s.quality.rejected }}</b> · Tỷ lệ đạt <b>{{ pct }}%</b>
      </p>
      <p class="text-xs" :class="s.quality.auto_blocked ? 'text-slate-500' : 'text-emerald-700'">
        <i :class="['fa-solid mr-1', s.quality.auto_blocked ? 'fa-hand' : 'fa-circle-check']"></i>{{ s.quality.auto_blocked || 'Đủ điều kiện tự gửi theo chủ đề đã bật' }}
      </p>
    </div>
  </section>
</template>
