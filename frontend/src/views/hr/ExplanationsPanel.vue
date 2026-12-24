<script setup lang="ts">
import { onUnmounted, reactive, ref, watch } from 'vue'
import {
  ApiError, approveExplanation, explanationPhotoUrl, listExplanations, rejectExplanation,
  type Explanation, type ExplanationStatus,
} from '../../api'
import FormModal from '../../components/FormModal.vue'
import ExplanationForm from './ExplanationForm.vue'
import { date as fmtDate, dateTime } from '../../format'
import { toast } from '../../toast'

// canReview=false: nhân viên thường, chỉ thấy giải trình của mình và gửi mới
const props = withDefaults(defineProps<{ canReview?: boolean }>(), { canReview: true })
const emit = defineEmits<{ changed: [] }>()
const formOpen = ref(false)

const KIND: Record<Explanation['kind'], string> = { in: 'Quên chấm vào', out: 'Quên chấm ra', both: 'Cả ngày' }
const STATUS: Record<ExplanationStatus, { label: string; text: string }> = {
  pending: { label: 'Chờ duyệt', text: 'text-amber-600' },
  approved: { label: 'Đã duyệt', text: 'text-emerald-600' },
  rejected: { label: 'Từ chối', text: 'text-rose-600' },
}

const filter = ref<ExplanationStatus | ''>('pending')
const items = ref<Explanation[]>([])
const loading = ref(true)
const busy = ref(false)

const fail = (e: unknown) => {
  if (e instanceof ApiError && e.status === 401) return
  toast(e instanceof ApiError ? e.detail : 'Không thể kết nối máy chủ', 'error')
}

async function load() {
  loading.value = true
  try {
    items.value = await listExplanations(filter.value || undefined, !props.canReview)
  } catch (e) {
    fail(e)
  } finally {
    loading.value = false
  }
}
watch([filter, () => props.canReview], load, { immediate: true })

const place = (x: Explanation) => (x.location === 'office' ? 'Tại công ty' : ['Ngoài công ty', x.site_name].filter(Boolean).join(' · '))
const hours = (x: Explanation) => [x.check_in && `Vào ${x.check_in}`, x.check_out && `Ra ${x.check_out}`].filter(Boolean).join(' · ')

async function approve(x: Explanation) {
  if (!confirm(`Duyệt giải trình ngày ${fmtDate(x.work_date)} của ${x.employee.full_name}? Giờ công sẽ được ghi vào bảng chấm công.`)) return
  busy.value = true
  try {
    await approveExplanation(x.id)
    toast('Đã duyệt giải trình')
    await load()
    emit('changed')
  } catch (e) {
    fail(e)
  } finally {
    busy.value = false
  }
}

const reject = reactive({ open: false, item: null as Explanation | null, note: '' })
async function submitReject() {
  const note = reject.note.trim()
  if (!note) return toast('Nhập lý do từ chối', 'error')
  busy.value = true
  try {
    await rejectExplanation(reject.item!.id, note)
    reject.open = false
    toast('Đã từ chối giải trình')
    await load()
  } catch (e) {
    fail(e)
  } finally {
    busy.value = false
  }
}

const viewer = ref<{ url: string; caption: string } | null>(null)
function closeViewer() {
  if (viewer.value) URL.revokeObjectURL(viewer.value.url)
  viewer.value = null
}
async function openPhoto(x: Explanation, idx: number) {
  try {
    const url = await explanationPhotoUrl(x.id, idx)
    closeViewer()
    viewer.value = { url, caption: `${x.employee.full_name} · ${fmtDate(x.work_date)} · ảnh ${idx + 1}/${x.photo_count}` }
  } catch {
    toast('Không tải được ảnh bằng chứng', 'error')
  }
}
onUnmounted(closeViewer)
defineExpose({ load })
</script>

<template>
  <section class="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-hidden">
    <div class="px-4 pt-4 flex flex-wrap items-center justify-between gap-2">
      <div>
        <h2 class="font-bold text-slate-800 text-sm">Giải trình công</h2>
        <p class="text-[11px] text-slate-500 mt-0.5">Nhân viên quên chấm công, quên hoặc hỏng điện thoại gửi giải trình từ app. Làm việc ngoài công ty bắt buộc có ảnh bằng chứng. Duyệt thì giờ công được ghi vào bảng chấm công.</p>
      </div>
      <div class="flex flex-wrap gap-1 text-xs">
        <button type="button" class="px-3 py-1.5 rounded-lg font-semibold bg-emerald-600 hover:bg-emerald-700 text-white" @click="formOpen = true"><i class="fa-solid fa-plus mr-1"></i>Gửi giải trình</button>
      <div class="flex gap-1" role="tablist">
        <button v-for="f in ([['pending', 'Chờ duyệt'], ['', 'Tất cả']] as const)" :key="f[0]" type="button" role="tab" :aria-selected="filter === f[0]"
          class="px-3 py-1.5 rounded-lg font-semibold" :class="filter === f[0] ? 'bg-indigo-600 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'" @click="filter = f[0]">{{ f[1] }}</button>
      </div>
      </div>
    </div>
    <p v-if="loading" class="p-4 text-sm text-slate-500">Đang tải...</p>
    <p v-else-if="!items.length" class="p-4 text-sm text-slate-500">{{ filter === 'pending' ? 'Không có giải trình nào chờ duyệt' : 'Chưa có giải trình nào' }}</p>
    <table v-else class="rtable w-full text-xs mt-2">
      <thead class="whitespace-nowrap bg-slate-50 text-slate-500 text-left">
        <tr>
          <th class="px-3 py-2">Ngày</th><th class="px-3 py-2">Nhân viên</th><th class="px-3 py-2">Loại</th><th class="px-3 py-2">Giờ khai</th>
          <th class="px-3 py-2">Nơi làm việc</th><th class="px-3 py-2">Lý do</th><th class="px-3 py-2">Bằng chứng</th><th class="px-3 py-2">Trạng thái</th><th class="px-3 py-2"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="x in items" :key="x.id" class="border-t border-slate-100 align-top">
          <td data-label="Ngày" class="px-3 py-2 whitespace-nowrap">{{ fmtDate(x.work_date) }}</td>
          <td data-label="Nhân viên" class="px-3 py-2 font-medium text-slate-800">{{ x.employee.full_name }}</td>
          <td data-label="Loại" class="px-3 py-2 text-slate-600 whitespace-nowrap">{{ KIND[x.kind] }}</td>
          <td data-label="Giờ khai" class="px-3 py-2 whitespace-nowrap">{{ hours(x) }}</td>
          <td data-label="Nơi làm việc" class="px-3 py-2 text-slate-600">{{ place(x) }}</td>
          <td data-label="Lý do" class="px-3 py-2 text-slate-700 max-w-xs">{{ x.reason }}</td>
          <td data-label="Bằng chứng" class="px-3 py-2">
            <span v-if="!x.photo_count" class="text-slate-400">--</span>
            <div v-else class="flex flex-wrap justify-end md:justify-start gap-1">
              <button v-for="i in x.photo_count" :key="i" type="button" class="px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700 hover:bg-indigo-100 whitespace-nowrap" :aria-label="`Xem ảnh bằng chứng ${i}`" @click="openPhoto(x, i - 1)">
                <i class="fa-solid fa-image mr-1"></i>{{ i }}
              </button>
            </div>
          </td>
          <td data-label="Trạng thái" class="px-3 py-2">
            <div class="font-semibold whitespace-nowrap" :class="STATUS[x.status].text">{{ STATUS[x.status].label }}</div>
            <div v-if="x.reviewer_name" class="text-[11px] text-slate-500">{{ x.reviewer_name }} · {{ dateTime(x.reviewed_at!) }}</div>
            <div v-if="x.review_note" class="text-[11px] text-slate-500">"{{ x.review_note }}"</div>
          </td>
          <td data-label="" class="px-3 py-2">
            <div v-if="canReview && x.status === 'pending'" class="flex justify-end gap-2">
              <button type="button" :disabled="busy" class="act bg-emerald-600 hover:bg-emerald-700 text-white disabled:opacity-60" title="Duyệt" @click="approve(x)"><i class="fa-solid fa-check" aria-hidden="true"></i><span class="sr-only">Duyệt</span></button>
              <button type="button" :disabled="busy" class="act bg-slate-200 hover:bg-slate-300 text-slate-700 disabled:opacity-60" title="Từ chối" @click="Object.assign(reject, { open: true, item: x, note: '' })"><i class="fa-solid fa-xmark" aria-hidden="true"></i><span class="sr-only">Từ chối</span></button>
            </div>
          </td>
        </tr>
      </tbody>
    </table>

    <ExplanationForm v-if="formOpen" @close="formOpen = false" @saved="formOpen = false; load()" />

    <FormModal v-if="reject.open" title="Từ chối giải trình" submit-label="Xác nhận từ chối" :busy="busy" @close="reject.open = false" @submit="submitReject">
      <p class="text-xs text-slate-600">{{ reject.item?.employee.full_name }} · {{ fmtDate(reject.item!.work_date) }}</p>
      <label class="block text-xs font-semibold text-slate-600">Lý do từ chối *
        <textarea v-model="reject.note" name="note" rows="3" maxlength="500" class="border border-slate-200 rounded-lg px-3 py-2 text-sm w-full" placeholder="KTV sẽ thấy lý do này trên app"></textarea>
      </label>
    </FormModal>

    <div v-if="viewer" class="fixed inset-0 z-50 bg-slate-900/70 flex items-center justify-center p-4" @click.self="closeViewer" @keydown.esc="closeViewer">
      <div role="dialog" aria-modal="true" aria-label="Ảnh bằng chứng" class="bg-white rounded-2xl overflow-hidden max-w-md w-full">
        <img :src="viewer.url" alt="Ảnh bằng chứng" class="w-full max-h-[70vh] object-contain bg-slate-900" />
        <div class="p-3 text-xs flex items-center justify-between gap-2">
          <span>{{ viewer.caption }}</span>
          <button type="button" class="px-3 py-1 rounded-lg bg-slate-100" @click="closeViewer">Đóng</button>
        </div>
      </div>
    </div>
  </section>
</template>
