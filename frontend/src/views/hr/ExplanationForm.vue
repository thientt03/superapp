<script setup lang="ts">
import { computed, onUnmounted, reactive, ref, watch } from 'vue'
import { ApiError, createExplanation, listAssignments, type ExplanationKind, type SiteAssignment } from '../../api'
import FormModal from '../../components/FormModal.vue'
import { toast } from '../../toast'

const emit = defineEmits<{ close: []; saved: [] }>()

const WINDOW_DAYS = 7 // khớp EXPLAIN_WINDOW_DAYS ở backend
const MAX_PHOTOS = 3
const p2 = (n: number) => String(n).padStart(2, '0')
const ymd = (d: Date) => `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`
const today = ymd(new Date())
const minDate = ymd(new Date(Date.now() - WINDOW_DAYS * 86400000))

const f = reactive({
  work_date: today, kind: 'both' as ExplanationKind, check_in: '08:00', check_out: '17:00',
  location: 'office' as 'office' | 'field', site_id: '' as number | '', reason: '',
})
const photos = ref<{ url: string; b64: string }[]>([])
const assignments = ref<SiteAssignment[]>([])
const busy = ref(false)

const sites = computed(() => {
  const seen = new Set<number>()
  return assignments.value.filter((a) => a.date_from <= f.work_date && (!a.date_to || a.date_to >= f.work_date) && !seen.has(a.site_id) && seen.add(a.site_id))
})
watch(sites, (s) => {
  if (!s.some((x) => x.site_id === f.site_id)) f.site_id = s.length === 1 ? s[0].site_id : ''
})

listAssignments(undefined, true)
  .then((a) => {
    assignments.value = a
    if (sites.value.length) f.location = 'field' // có điểm được giao (KTV) thì mặc định ngoài công ty
  })
  .catch(() => {})

// Ảnh từ máy có thể là PNG/HEIC/rất lớn: vẽ lại qua canvas thành JPEG ≤1600px để server nhận (chỉ JPEG, ≤3 MB).
async function toJpeg(file: File): Promise<{ url: string; b64: string }> {
  const bmp = await createImageBitmap(file)
  const scale = Math.min(1, 1600 / Math.max(bmp.width, bmp.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(bmp.width * scale)
  canvas.height = Math.round(bmp.height * scale)
  canvas.getContext('2d')!.drawImage(bmp, 0, 0, canvas.width, canvas.height)
  const blob = await new Promise<Blob>((ok, no) => canvas.toBlob((b) => (b ? ok(b) : no(new Error('jpeg'))), 'image/jpeg', 0.8))
  const b64 = await new Promise<string>((ok) => {
    const r = new FileReader()
    r.onload = () => ok(String(r.result).split(',')[1])
    r.readAsDataURL(blob)
  })
  return { url: URL.createObjectURL(blob), b64 }
}

async function addFiles(e: Event) {
  const input = e.target as HTMLInputElement
  const files = [...(input.files ?? [])].slice(0, MAX_PHOTOS - photos.value.length)
  input.value = ''
  for (const file of files) {
    try {
      photos.value.push(await toJpeg(file))
    } catch {
      toast(`Không đọc được ảnh ${file.name}`, 'error')
    }
  }
}
function removePhoto(i: number) {
  URL.revokeObjectURL(photos.value[i].url)
  photos.value.splice(i, 1)
}
onUnmounted(() => photos.value.forEach((p) => URL.revokeObjectURL(p.url)))

function validate(): string | null {
  if (f.work_date > today || f.work_date < minDate) return `Chỉ giải trình trong vòng ${WINDOW_DAYS} ngày`
  const usesIn = f.kind !== 'out', usesOut = f.kind !== 'in'
  if (usesIn && !f.check_in) return 'Nhập giờ vào'
  if (usesOut && !f.check_out) return 'Nhập giờ ra'
  if (usesIn && usesOut && f.check_out <= f.check_in) return 'Giờ ra phải sau giờ vào'
  const now = `${p2(new Date().getHours())}:${p2(new Date().getMinutes())}`
  if (f.work_date === today && ((usesIn && f.check_in > now) || (usesOut && f.check_out > now))) return 'Giờ khai không được ở tương lai'
  if (f.reason.trim().length < 5) return 'Nhập lý do (ít nhất 5 ký tự)'
  if (f.location === 'field' && !photos.value.length) return 'Làm việc ngoài công ty phải có ít nhất 1 ảnh bằng chứng'
  return null
}

async function submit() {
  const err = validate()
  if (err) return toast(err, 'error')
  busy.value = true
  try {
    await createExplanation({
      work_date: f.work_date, kind: f.kind, location: f.location, reason: f.reason.trim(),
      ...(f.kind !== 'out' && { check_in: f.check_in }),
      ...(f.kind !== 'in' && { check_out: f.check_out }),
      ...(f.location === 'field' && f.site_id !== '' && { site_id: f.site_id }),
      photos: f.location === 'field' ? photos.value.map((p) => p.b64) : [], // tại công ty: không gửi ảnh
    })
    toast('Đã gửi giải trình, chờ quản lý duyệt')
    emit('saved')
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 401)) toast(e instanceof ApiError ? e.detail : 'Không thể kết nối máy chủ', 'error')
  } finally {
    busy.value = false
  }
}
const input = 'border border-slate-200 rounded-lg px-3 py-2 text-sm w-full'
</script>

<template>
  <FormModal title="Gửi giải trình công" submit-label="Gửi giải trình" :busy="busy" @close="emit('close')" @submit="submit">
    <div class="grid grid-cols-2 gap-3">
      <label class="block text-xs font-semibold text-slate-600">Ngày *<input v-model="f.work_date" name="work_date" type="date" :min="minDate" :max="today" :class="input" /></label>
      <label class="block text-xs font-semibold text-slate-600">Loại *
        <select v-model="f.kind" name="kind" :class="input">
          <option value="in">Quên chấm vào</option><option value="out">Quên chấm ra</option><option value="both">Cả ngày</option>
        </select>
      </label>
    </div>
    <div class="grid grid-cols-2 gap-3">
      <label v-if="f.kind !== 'out'" class="block text-xs font-semibold text-slate-600">Giờ vào *<input v-model="f.check_in" name="check_in" type="time" :class="input" /></label>
      <label v-if="f.kind !== 'in'" class="block text-xs font-semibold text-slate-600">Giờ ra *<input v-model="f.check_out" name="check_out" type="time" :class="input" /></label>
    </div>
    <label class="block text-xs font-semibold text-slate-600">Nơi làm việc *
      <select v-model="f.location" name="location" :class="input">
        <option value="office">Tại công ty</option><option value="field">Ngoài công ty</option>
      </select>
    </label>
    <label v-if="f.location === 'field' && sites.length" class="block text-xs font-semibold text-slate-600">Điểm làm việc được giao
      <select v-model="f.site_id" name="site_id" :class="input">
        <option value="">-- Không chọn --</option>
        <option v-for="s in sites" :key="s.site_id" :value="s.site_id">{{ s.site_name }}</option>
      </select>
    </label>
    <label class="block text-xs font-semibold text-slate-600">Lý do *
      <textarea v-model="f.reason" name="reason" rows="3" maxlength="1000" :class="input" placeholder="VD: Quên chấm công buổi sáng, điện thoại hỏng..."></textarea>
    </label>
    <div v-if="f.location === 'field'">
      <div class="text-xs font-semibold text-slate-600">
        Ảnh bằng chứng <span class="text-rose-500">*</span> · {{ photos.length }}/{{ MAX_PHOTOS }}
      </div>
      <div class="mt-1 flex flex-wrap gap-2">
        <div v-for="(p, i) in photos" :key="p.url" class="relative">
          <img :src="p.url" :alt="`Ảnh bằng chứng ${i + 1}`" class="w-20 h-20 object-cover rounded-lg border border-slate-200" />
          <button type="button" :aria-label="`Bỏ ảnh ${i + 1}`" class="absolute -top-1.5 -right-1.5 w-5 h-5 rounded-full bg-slate-800 text-white text-[10px]" @click="removePhoto(i)"><i class="fa-solid fa-xmark"></i></button>
        </div>
        <label v-if="photos.length < MAX_PHOTOS" class="w-20 h-20 rounded-lg border-2 border-dashed border-slate-300 hover:border-indigo-400 flex flex-col items-center justify-center text-slate-500 text-[11px] cursor-pointer">
          <i class="fa-solid fa-camera text-base mb-1"></i>Thêm ảnh
          <input type="file" name="photos" accept="image/*" multiple class="sr-only" @change="addFiles" />
        </label>
      </div>
      <p class="text-[11px] text-slate-500 mt-1">Ảnh tại công trình/nơi làm việc hôm đó, ảnh đồng nghiệp chụp, biên bản...</p>
    </div>
  </FormModal>
</template>
