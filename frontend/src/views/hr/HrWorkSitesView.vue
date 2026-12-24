<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ApiError, createAssignment, createWorkSite, deleteAssignment, deleteWorkSite, fetchEmployees, listAssignments, listDevices, listWorkSites, resolveMapsLink, unbindDevice, updateWorkSite,
  type Employee, type EmployeeDevice, type SiteAssignment, type WorkSite,
} from '../../api'
import FormModal from '../../components/FormModal.vue'
import PageHeader from '../../components/PageHeader.vue'
import { dateTime, date as fmtDate } from '../../format'
import { toast } from '../../toast'
import { isShortMapsLink, parseCoords, placeName } from '../../geo'

const sites = ref<WorkSite[]>([])
const assignments = ref<SiteAssignment[]>([])
const employees = ref<Employee[]>([])
const loading = ref(true)
const busy = ref(false)
const onlyActive = ref(true)
const devices = ref<EmployeeDevice[]>([])

const fail = (e: unknown) => {
  if (e instanceof ApiError && e.status === 401) return
  toast(e instanceof ApiError ? e.detail : 'Không thể kết nối máy chủ', 'error')
}

async function load() {
  loading.value = true
  try {
    const [s, a, e, d] = await Promise.all([listWorkSites(), listAssignments(), fetchEmployees(), listDevices()])
    sites.value = s
    assignments.value = a
    employees.value = e
    devices.value = d
  } catch (e) {
    fail(e)
  } finally {
    loading.value = false
  }
}
onMounted(load)

const p2 = (n: number) => String(n).padStart(2, '0')
const todayStr = (() => { const d = new Date(); return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}` })()
const shownAssignments = computed(() =>
  onlyActive.value ? assignments.value.filter((a) => !a.date_to || a.date_to >= todayStr) : assignments.value,
)

// ----- Điểm chấm công -----
const siteForm = reactive({ open: false, id: 0, name: '', address: '', lat: '', lng: '', radius_m: '200', active: true })
function openSite(s?: WorkSite) {
  mapLink.value = s?.map_url ?? ''
  Object.assign(siteForm, s
    ? { open: true, id: s.id, name: s.name, address: s.address ?? '', lat: String(s.lat), lng: String(s.lng), radius_m: String(s.radius_m), active: s.active }
    : { open: true, id: 0, name: '', address: '', lat: '', lng: '', radius_m: '200', active: true })
}
/** Dán "10.7769, 106.7009" (copy từ Google Maps) vào ô vĩ độ thì tự tách kinh độ. */
const mapLink = ref('')
const resolving = ref(false)
// Dán link Google Maps (kể cả link rút gọn từ điện thoại) → tự điền toạ độ và tên điểm.
async function applyMapLink(text: string) {
  text = text.trim()
  if (!text) return
  let url = text
  if (isShortMapsLink(text)) {
    resolving.value = true
    try {
      url = (await resolveMapsLink(text)).url
    } catch (e) {
      return fail(e)
    } finally {
      resolving.value = false
    }
  }
  const c = parseCoords(url)
  if (!c) return toast('Không tìm thấy toạ độ trong link, hãy mở đúng địa điểm trên Google Maps rồi copy lại', 'error')
  siteForm.lat = c.lat
  siteForm.lng = c.lng
  if (!siteForm.name) siteForm.name = placeName(url).slice(0, 200)
}
function pasteMapLink(e: ClipboardEvent) {
  const text = e.clipboardData?.getData('text') ?? ''
  if (!text) return
  e.preventDefault()
  mapLink.value = text
  applyMapLink(text)
}
async function saveSite() {
  const body = {
    name: siteForm.name.trim(), address: siteForm.address.trim() || null,
    map_url: /^https:\/\//.test(mapLink.value.trim()) ? mapLink.value.trim() : null,
    lat: Number(siteForm.lat), lng: Number(siteForm.lng), radius_m: Number(siteForm.radius_m), active: siteForm.active,
  }
  if (!body.name) return toast('Nhập tên điểm chấm công', 'error')
  if (!siteForm.lat || !siteForm.lng || !Number.isFinite(body.lat) || !Number.isFinite(body.lng) || Math.abs(body.lat) > 90 || Math.abs(body.lng) > 180)
    return toast('Toạ độ không hợp lệ', 'error')
  if (!Number.isInteger(body.radius_m) || body.radius_m < 20 || body.radius_m > 5000) return toast('Bán kính phải từ 20 đến 5000 m', 'error')
  busy.value = true
  try {
    if (siteForm.id) await updateWorkSite(siteForm.id, body)
    else await createWorkSite(body)
    siteForm.open = false
    toast('Đã lưu điểm chấm công')
    await load()
  } catch (e) {
    fail(e)
  } finally {
    busy.value = false
  }
}

// ----- Phân công -----
const asgForm = reactive({ open: false, employee_id: '', site_id: '', date_from: todayStr, date_to: '', start_time: '', end_time: '' })
function openAssign() {
  Object.assign(asgForm, { open: true, employee_id: '', site_id: '', date_from: todayStr, date_to: '', start_time: '', end_time: '' })
}
async function saveAssign() {
  if (!asgForm.employee_id || !asgForm.site_id || !asgForm.date_from) return toast('Chọn nhân viên, điểm và ngày bắt đầu', 'error')
  if (asgForm.date_to && asgForm.date_to < asgForm.date_from) return toast('Ngày kết thúc phải sau ngày bắt đầu', 'error')
  if (!asgForm.start_time !== !asgForm.end_time) return toast('Nhập cả giờ vào và giờ ra, hoặc để trống cả hai', 'error')
  if (asgForm.start_time && asgForm.end_time <= asgForm.start_time) return toast('Giờ ra phải sau giờ vào', 'error')
  busy.value = true
  try {
    await createAssignment({ employee_id: asgForm.employee_id, site_id: Number(asgForm.site_id), date_from: asgForm.date_from, date_to: asgForm.date_to || null, start_time: asgForm.start_time || null, end_time: asgForm.end_time || null })
    asgForm.open = false
    toast('Đã phân công')
    await load()
  } catch (e) {
    fail(e)
  } finally {
    busy.value = false
  }
}
async function removeSite(s: WorkSite) {
  if (!confirm(`Xoá điểm chấm công "${s.name}"? Các phân công KTV tại điểm này cũng bị xoá.`)) return
  try {
    await deleteWorkSite(s.id)
    toast('Đã xoá điểm chấm công')
    await load()
  } catch (e) {
    fail(e)
  }
}
async function unbind(d: EmployeeDevice) {
  if (!confirm(`Gỡ gắn điện thoại của ${d.employee.full_name}? Lần chấm công tiếp theo sẽ gắn với máy đang dùng.`)) return
  try {
    await unbindDevice(d.employee.id)
    toast('Đã gỡ gắn điện thoại')
    await load()
  } catch (e) {
    fail(e)
  }
}
async function removeAssign(a: SiteAssignment) {
  if (!confirm(`Xoá phân công ${a.employee.full_name} tại ${a.site_name}?`)) return
  try {
    await deleteAssignment(a.id)
    toast('Đã xoá phân công')
    await load()
  } catch (e) {
    fail(e)
  }
}
const mapUrl = (s: WorkSite) => `https://www.google.com/maps?q=${s.lat},${s.lng}`
const input = 'border border-slate-200 rounded-lg px-3 py-2 text-sm w-full'
</script>

<template>
  <div class="space-y-4">
    <PageHeader title="Điểm Chấm Công & Phân Công KTV" subtitle="KTV chỉ chấm được trong bán kính của điểm đang được phân công">
      <button type="button" class="px-3 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-xs font-semibold" @click="openSite()">
        <i class="fa-solid fa-plus mr-1"></i>Thêm Điểm
      </button>
      <button type="button" class="px-3 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold" @click="openAssign">
        <i class="fa-solid fa-user-plus mr-1"></i>Phân Công KTV
      </button>
    </PageHeader>

    <p v-if="loading" class="p-6 text-center text-sm text-slate-500">Đang tải...</p>
    <template v-else>
      <section class="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-x-auto">
        <h2 class="px-4 pt-4 font-bold text-slate-800 text-sm">Điểm chấm công (khu vực khách hàng)</h2>
        <p v-if="!sites.length" class="p-4 text-sm text-slate-500">Chưa có điểm nào</p>
        <table v-else class="rtable w-full text-xs mt-2">
          <thead class="whitespace-nowrap bg-slate-50 text-slate-500 text-left">
            <tr><th class="px-4 py-2">Tên</th><th class="px-4 py-2">Địa chỉ</th><th class="px-4 py-2">Toạ độ</th><th class="px-4 py-2">Bán kính</th><th class="px-4 py-2">Trạng thái</th><th class="px-4 py-2"></th></tr>
          </thead>
          <tbody>
            <tr v-for="s in sites" :key="s.id" class="border-t border-slate-100">
              <td data-label="Tên" class="px-4 py-2 font-medium text-slate-800">{{ s.name }}</td>
              <td data-label="Địa chỉ" class="px-4 py-2 text-slate-600">{{ s.address || '--' }}</td>
              <td data-label="Toạ độ" class="px-4 py-2"><a :href="mapUrl(s)" target="_blank" rel="noopener noreferrer" class="text-indigo-700 hover:underline">{{ s.lat }}, {{ s.lng }}</a></td>
              <td data-label="Bán kính" class="px-4 py-2">{{ s.radius_m }} m</td>
              <td data-label="Trạng thái" class="px-4 py-2">
                <span :class="s.active ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-200 text-slate-600'" class="px-2 py-0.5 rounded-full">{{ s.active ? 'Đang dùng' : 'Ngừng' }}</span>
              </td>
              <td data-label="" class="px-4 py-2 text-right whitespace-nowrap"><button type="button" class="text-indigo-700 hover:underline" @click="openSite(s)">Sửa</button><button type="button" class="ml-3 text-rose-600 hover:underline" @click="removeSite(s)">Xoá</button></td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-x-auto">
        <div class="px-4 pt-4 flex items-center justify-between">
          <h2 class="font-bold text-slate-800 text-sm">Phân công KTV</h2>
          <label class="text-xs flex items-center gap-1"><input v-model="onlyActive" type="checkbox" /> Chỉ còn hiệu lực</label>
        </div>
        <p v-if="!shownAssignments.length" class="p-4 text-sm text-slate-500">Chưa có phân công nào</p>
        <table v-else class="rtable w-full text-xs mt-2">
          <thead class="whitespace-nowrap bg-slate-50 text-slate-500 text-left">
            <tr><th class="px-4 py-2">KTV</th><th class="px-4 py-2">Điểm</th><th class="px-4 py-2">Từ ngày</th><th class="px-4 py-2">Đến ngày</th><th class="px-4 py-2">Giờ làm</th><th class="px-4 py-2"></th></tr>
          </thead>
          <tbody>
            <tr v-for="a in shownAssignments" :key="a.id" class="border-t border-slate-100">
              <td data-label="Ktv" class="px-4 py-2 font-medium text-slate-800">{{ a.employee.full_name }}</td>
              <td data-label="Điểm" class="px-4 py-2">{{ a.site_name }}</td>
              <td data-label="Từ ngày" class="px-4 py-2">{{ fmtDate(a.date_from) }}</td>
              <td data-label="Đến ngày" class="px-4 py-2">{{ a.date_to ? fmtDate(a.date_to) : 'Không thời hạn' }}</td>
              <td data-label="Giờ làm" class="px-4 py-2 whitespace-nowrap">{{ a.start_time ? `${a.start_time} – ${a.end_time}` : 'Giờ hành chính' }}</td>
              <td data-label="" class="px-4 py-2 text-right"><button type="button" class="text-rose-600 hover:underline" @click="removeAssign(a)">Xoá</button></td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-x-auto">
        <div class="px-4 pt-4">
          <h2 class="font-bold text-slate-800 text-sm">Điện thoại chấm công</h2>
          <p class="text-[11px] text-slate-500 mt-0.5">Mỗi KTV chỉ chấm được trên điện thoại của lần chấm đầu tiên. Khi KTV đổi máy, bấm Gỡ gắn.</p>
        </div>
        <p v-if="!devices.length" class="p-4 text-sm text-slate-500">Chưa có điện thoại nào được gắn</p>
        <table v-else class="rtable w-full text-xs mt-2">
          <thead class="whitespace-nowrap bg-slate-50 text-slate-500 text-left">
            <tr><th class="px-4 py-2">KTV</th><th class="px-4 py-2">Điện thoại</th><th class="px-4 py-2">Gắn lúc</th><th class="px-4 py-2"></th></tr>
          </thead>
          <tbody>
            <tr v-for="d in devices" :key="d.employee.id" class="border-t border-slate-100">
              <td data-label="KTV" class="px-4 py-2 font-medium text-slate-800">{{ d.employee.full_name }}</td>
              <td data-label="Điện thoại" class="px-4 py-2 text-slate-600">{{ d.device_name || '--' }}</td>
              <td data-label="Gắn lúc" class="px-4 py-2 whitespace-nowrap">{{ dateTime(d.bound_at) }}</td>
              <td data-label="" class="px-4 py-2 text-right"><button type="button" class="text-rose-600 hover:underline whitespace-nowrap" @click="unbind(d)">Gỡ gắn</button></td>
            </tr>
          </tbody>
        </table>
      </section>
    </template>

    <FormModal v-if="siteForm.open" :title="siteForm.id ? 'Sửa điểm chấm công' : 'Thêm điểm chấm công'" :busy="busy" @close="siteForm.open = false" @submit="saveSite">
      <label class="block text-xs font-semibold text-slate-600">Link Google Maps
        <input v-model="mapLink" name="map_link" :class="input" placeholder="Dán link Google Maps vào đây" :disabled="resolving" @paste="pasteMapLink" @change="applyMapLink(mapLink)" />
      </label>
      <p class="text-[11px] text-slate-500">
        <span v-if="resolving"><i class="fa-solid fa-spinner fa-spin mr-1"></i>Đang đọc link...</span>
        <template v-else>Mở <a href="https://www.google.com/maps" target="_blank" rel="noopener noreferrer" class="text-indigo-700 font-semibold hover:underline">Google Maps</a>, chọn địa điểm rồi copy link (hoặc bấm Chia sẻ → Sao chép liên kết trên điện thoại) và dán vào đây. Toạ độ và tên điểm sẽ tự điền.</template>
      </p>
      <label class="block text-xs font-semibold text-slate-600">Tên điểm *<input v-model="siteForm.name" name="name" :class="input" maxlength="200" /></label>
      <label class="block text-xs font-semibold text-slate-600">Địa chỉ<input v-model="siteForm.address" name="address" :class="input" maxlength="500" placeholder="Số nhà, đường, phường/xã, quận/huyện..." /></label>
      <div class="grid grid-cols-2 gap-3">
        <label class="block text-xs font-semibold text-slate-600">Vĩ độ *<input v-model="siteForm.lat" name="lat" inputmode="decimal" :class="input" placeholder="Tự điền từ link" /></label>
        <label class="block text-xs font-semibold text-slate-600">Kinh độ *<input v-model="siteForm.lng" name="lng" inputmode="decimal" :class="input" placeholder="Tự điền từ link" /></label>
      </div>
      <label class="block text-xs font-semibold text-slate-600">Bán kính cho phép (m) *<input v-model="siteForm.radius_m" name="radius_m" type="number" min="20" max="5000" :class="input" /></label>
      <label class="text-xs flex items-center gap-2"><input v-model="siteForm.active" type="checkbox" name="active" /> Đang sử dụng</label>
    </FormModal>

    <FormModal v-if="asgForm.open" title="Phân công KTV vào điểm" :busy="busy" @close="asgForm.open = false" @submit="saveAssign">
      <label class="block text-xs font-semibold text-slate-600">KTV *
        <select v-model="asgForm.employee_id" name="employee_id" :class="input">
          <option value="" disabled>Chọn nhân viên</option>
          <option v-for="e in employees" :key="e.id" :value="e.id">{{ e.full_name }}</option>
        </select>
      </label>
      <label class="block text-xs font-semibold text-slate-600">Điểm chấm công *
        <select v-model="asgForm.site_id" name="site_id" :class="input">
          <option value="" disabled>Chọn điểm</option>
          <option v-for="s in sites.filter((x) => x.active)" :key="s.id" :value="String(s.id)">{{ s.name }}</option>
        </select>
      </label>
      <div class="grid grid-cols-2 gap-3">
        <label class="block text-xs font-semibold text-slate-600">Từ ngày *<input v-model="asgForm.date_from" name="date_from" type="date" :class="input" /></label>
        <label class="block text-xs font-semibold text-slate-600">Đến ngày<input v-model="asgForm.date_to" name="date_to" type="date" :class="input" /></label>
      </div>
      <div class="grid grid-cols-2 gap-3">
        <label class="block text-xs font-semibold text-slate-600">Giờ vào điểm<input v-model="asgForm.start_time" name="start_time" type="time" :class="input" /></label>
        <label class="block text-xs font-semibold text-slate-600">Giờ ra khỏi điểm<input v-model="asgForm.end_time" name="end_time" type="time" :class="input" /></label>
      </div>
      <p class="text-[11px] text-slate-500">Để trống "Đến ngày" nếu phân công không thời hạn. Để trống giờ thì tính theo giờ hành chính 08:00–17:00. Chấm vào sau giờ vào là đi muộn, chấm ra sau giờ ra là tăng ca.</p>
    </FormModal>
  </div>
</template>
