<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { ApiError, attendancePhotoUrl, listAttendance, type AttendanceDay, type AttendanceLog } from '../../api'
import PageHeader from '../../components/PageHeader.vue'
import ExplanationsPanel from './ExplanationsPanel.vue'
import { date as fmtDate, normalize } from '../../format'
import { toast } from '../../toast'

const p2 = (n: number) => String(n).padStart(2, '0')
const ymd = (d: Date) => `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`
const from = ref(ymd(new Date()))
const to = ref(ymd(new Date()))
const search = ref('')
const rows = ref<AttendanceDay[]>([])
const loading = ref(true)
const error = ref('')
// không phải admin (API trả 403): chỉ hiện phần giải trình của chính mình
const employeeMode = ref(false)

let gen = 0
async function load() {
  const my = ++gen
  loading.value = true
  error.value = ''
  try {
    const r = await listAttendance({ date_from: from.value, date_to: to.value })
    if (my === gen) rows.value = r
  } catch (e) {
    if (my !== gen || (e instanceof ApiError && e.status === 401)) return
    if (e instanceof ApiError && e.status === 403) {
      employeeMode.value = true
      return
    }
    error.value = e instanceof ApiError ? e.detail : 'Không thể kết nối máy chủ'
  } finally {
    if (my === gen) loading.value = false
  }
}
watch([from, to], load, { immediate: true })

const shown = computed(() => {
  const s = normalize(search.value.trim())
  return s ? rows.value.filter((r) => normalize(`${r.employee.full_name} ${r.employee.id}`).includes(s)) : rows.value
})
const lateCount = computed(() => shown.value.filter((r) => r.late_minutes > 0).length)
const otHours = computed(() => (shown.value.reduce((a, r) => a + r.overtime_minutes, 0) / 60).toFixed(1))

const photo = ref<{ url: string; log: AttendanceLog; who: string } | null>(null)
function closePhoto() {
  if (photo.value) URL.revokeObjectURL(photo.value.url)
  photo.value = null
}
async function openPhoto(log: AttendanceLog, who: string) {
  try {
    const url = await attendancePhotoUrl(log.id)
    closePhoto()
    photo.value = { url, log, who }
  } catch {
    toast('Không tải được ảnh chấm công', 'error')
  }
}
onUnmounted(closePhoto)
</script>

<template>
  <div class="space-y-4">
    <PageHeader title="Chấm Công GPS (App Mobile)" subtitle="KTV chấm vào/ra bằng app: chụp ảnh tại chỗ + GPS trong bán kính điểm được phân công">
      <RouterLink to="/hr/work-sites" class="px-3 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold">
        <i class="fa-solid fa-location-dot mr-1"></i>Điểm Chấm Công & Phân Công
      </RouterLink>
    </PageHeader>

    <div v-if="!employeeMode" class="bg-white p-4 rounded-2xl border border-slate-200/80 shadow-sm flex flex-wrap items-end gap-3 text-xs">
      <label class="flex flex-col gap-1">Từ ngày<input v-model="from" type="date" class="border border-slate-200 rounded-lg px-2 py-1.5" /></label>
      <label class="flex flex-col gap-1">Đến ngày<input v-model="to" type="date" class="border border-slate-200 rounded-lg px-2 py-1.5" /></label>
      <label class="flex flex-col gap-1 flex-1 min-w-40">Tìm nhân viên<input v-model="search" type="search" placeholder="Tên hoặc mã" class="border border-slate-200 rounded-lg px-2 py-1.5" /></label>
      <div class="text-slate-600">
        <b>{{ shown.length }}</b> lượt · <b class="text-amber-700">{{ lateCount }}</b> đi muộn · <b class="text-teal-700">{{ otHours }}</b> giờ tăng ca
      </div>
    </div>

    <ExplanationsPanel :can-review="!employeeMode" @changed="load" />

    <div v-if="!employeeMode" class="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-x-auto">
      <p v-if="loading" class="p-6 text-center text-sm text-slate-500">Đang tải...</p>
      <p v-else-if="error" class="p-6 text-center text-sm text-rose-600">{{ error }} <button type="button" class="underline" @click="load">Thử lại</button></p>
      <p v-else-if="!shown.length" class="p-6 text-center text-sm text-slate-500">Không có lượt chấm công nào</p>
      <table v-else class="rtable w-full text-xs">
        <thead class="whitespace-nowrap bg-slate-50 text-slate-500 text-left">
          <tr>
            <th class="px-4 py-2">Ngày</th>
            <th class="px-4 py-2">Nhân viên</th>
            <th class="px-4 py-2">Giờ vào</th>
            <th class="px-4 py-2">Giờ ra</th>
            <th class="px-4 py-2">Trạng thái</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in shown" :key="r.date + r.employee.id" class="border-t border-slate-100 align-top">
            <td data-label="Ngày" class="px-4 py-2 whitespace-nowrap">{{ fmtDate(r.date) }}</td>
            <td data-label="Nhân viên" class="px-4 py-2 font-medium text-slate-800">{{ r.employee.full_name }}</td>
            <td :data-label="i ? 'Giờ ra' : 'Giờ vào'" v-for="(log, i) in [r.check_in, r.check_out]" :key="i" class="px-4 py-2">
              <template v-if="log?.explained">
                <span class="font-semibold text-slate-800">{{ log.at }}</span>
                <span class="ml-1 px-1.5 py-0.5 rounded bg-violet-100 text-violet-700 text-[10px] font-semibold">Giải trình</span>
                <div class="text-slate-500">{{ log.site_name }}</div>
              </template>
              <template v-else-if="log">
                <button type="button" class="font-semibold text-indigo-700 hover:underline" :aria-label="`Xem ảnh lúc ${log.at}`" @click="openPhoto(log, r.employee.full_name)">
                  {{ log.at }} <i class="fa-solid fa-image"></i>
                </button>
                <div class="text-slate-500">{{ log.site_name }} · cách {{ log.distance_m }} m</div>
              </template>
              <span v-else class="text-slate-400">{{ i === 0 ? '--' : 'Chưa chấm ra' }}</span>
            </td>
            <td data-label="Trạng thái" class="px-4 py-2 space-x-1 whitespace-nowrap">
              <span v-if="r.late_minutes > 0" class="px-2 py-0.5 rounded-full bg-amber-100 text-amber-800">Đi muộn {{ r.late_minutes }}p</span>
              <span v-else class="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">Đúng giờ</span>
              <span v-if="r.overtime_minutes > 0" class="px-2 py-0.5 rounded-full bg-teal-100 text-teal-800">Tăng ca {{ (r.overtime_minutes / 60).toFixed(1) }}h</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="photo" class="fixed inset-0 z-50 bg-slate-900/70 flex items-center justify-center p-4" @click.self="closePhoto" @keydown.esc="closePhoto">
      <div role="dialog" aria-modal="true" aria-label="Ảnh chấm công" class="bg-white rounded-2xl overflow-hidden max-w-md w-full">
        <img :src="photo.url" alt="Ảnh chấm công" class="w-full max-h-[70vh] object-contain bg-slate-900" />
        <div class="p-3 text-xs flex items-center justify-between">
          <span>{{ photo.who }} · {{ photo.log.at }} · {{ photo.log.site_name }} (cách {{ photo.log.distance_m }} m)</span>
          <button type="button" class="px-3 py-1 rounded-lg bg-slate-100" @click="closePhoto">Đóng</button>
        </div>
      </div>
    </div>
  </div>
</template>
