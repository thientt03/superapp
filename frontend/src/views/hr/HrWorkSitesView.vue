<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ApiError, createAssignment, createWorkSite, deleteAssignment, fetchEmployees, listAssignments, listWorkSites, updateWorkSite,
  type Employee, type SiteAssignment, type WorkSite,
} from '../../api'
import FormModal from '../../components/FormModal.vue'
import PageHeader from '../../components/PageHeader.vue'
import { date as fmtDate } from '../../format'
import { toast } from '../../toast'

const sites = ref<WorkSite[]>([])
const assignments = ref<SiteAssignment[]>([])
const employees = ref<Employee[]>([])
const loading = ref(true)
const busy = ref(false)
const onlyActive = ref(true)

const fail = (e: unknown) => {
  if (e instanceof ApiError && e.status === 401) return
  toast(e instanceof ApiError ? e.detail : 'Không thể kết nối máy chủ', 'error')
}

async function load() {
  loading.value = true
  try {
    const [s, a, e] = await Promise.all([listWorkSites(), listAssignments(), fetchEmployees()])
    sites.value = s
    assignments.value = a
    employees.value = e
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
  Object.assign(siteForm, s
    ? { open: true, id: s.id, name: s.name, address: s.address ?? '', lat: String(s.lat), lng: String(s.lng), radius_m: String(s.radius_m), active: s.active }
    : { open: true, id: 0, name: '', address: '', lat: '', lng: '', radius_m: '200', active: true })
}
/** Dán "10.7769, 106.7009" (copy từ Google Maps) vào ô vĩ độ thì tự tách kinh độ. */
function pasteCoords(e: ClipboardEvent) {
  const m = /(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)/.exec(e.clipboardData?.getData('text') ?? '')
  if (!m) return
  e.preventDefault()
  siteForm.lat = m[1]
  siteForm.lng = m[2]
}
async function saveSite() {
  const body = {
    name: siteForm.name.trim(), address: siteForm.address.trim() || null,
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
const asgForm = reactive({ open: false, employee_id: '', site_id: '', date_from: todayStr, date_to: '' })
function openAssign() {
  Object.assign(asgForm, { open: true, employee_id: '', site_id: '', date_from: todayStr, date_to: '' })
}
async function saveAssign() {
  if (!asgForm.employee_id || !asgForm.site_id || !asgForm.date_from) return toast('Chọn nhân viên, điểm và ngày bắt đầu', 'error')
  if (asgForm.date_to && asgForm.date_to < asgForm.date_from) return toast('Ngày kết thúc phải sau ngày bắt đầu', 'error')
  busy.value = true
  try {
    await createAssignment({ employee_id: asgForm.employee_id, site_id: Number(asgForm.site_id), date_from: asgForm.date_from, date_to: asgForm.date_to || null })
    asgForm.open = false
    toast('Đã phân công')
    await load()
  } catch (e) {
    fail(e)
  } finally {
    busy.value = false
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
        <table v-else class="w-full text-xs mt-2">
          <thead class="bg-slate-50 text-slate-500 text-left">
            <tr><th class="px-4 py-2">Tên</th><th class="px-4 py-2">Địa chỉ</th><th class="px-4 py-2">Toạ độ</th><th class="px-4 py-2">Bán kính</th><th class="px-4 py-2">Trạng thái</th><th class="px-4 py-2"></th></tr>
          </thead>
          <tbody>
            <tr v-for="s in sites" :key="s.id" class="border-t border-slate-100">
              <td class="px-4 py-2 font-medium text-slate-800">{{ s.name }}</td>
              <td class="px-4 py-2 text-slate-600">{{ s.address || '--' }}</td>
              <td class="px-4 py-2"><a :href="mapUrl(s)" target="_blank" rel="noopener noreferrer" class="text-indigo-700 hover:underline">{{ s.lat }}, {{ s.lng }}</a></td>
              <td class="px-4 py-2">{{ s.radius_m }} m</td>
              <td class="px-4 py-2">
                <span :class="s.active ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-200 text-slate-600'" class="px-2 py-0.5 rounded-full">{{ s.active ? 'Đang dùng' : 'Ngừng' }}</span>
              </td>
              <td class="px-4 py-2 text-right"><button type="button" class="text-indigo-700 hover:underline" @click="openSite(s)">Sửa</button></td>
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
        <table v-else class="w-full text-xs mt-2">
          <thead class="bg-slate-50 text-slate-500 text-left">
            <tr><th class="px-4 py-2">KTV</th><th class="px-4 py-2">Điểm</th><th class="px-4 py-2">Từ ngày</th><th class="px-4 py-2">Đến ngày</th><th class="px-4 py-2"></th></tr>
          </thead>
          <tbody>
            <tr v-for="a in shownAssignments" :key="a.id" class="border-t border-slate-100">
              <td class="px-4 py-2 font-medium text-slate-800">{{ a.employee.full_name }}</td>
              <td class="px-4 py-2">{{ a.site_name }}</td>
              <td class="px-4 py-2">{{ fmtDate(a.date_from) }}</td>
              <td class="px-4 py-2">{{ a.date_to ? fmtDate(a.date_to) : 'Không thời hạn' }}</td>
              <td class="px-4 py-2 text-right"><button type="button" class="text-rose-600 hover:underline" @click="removeAssign(a)">Xoá</button></td>
            </tr>
          </tbody>
        </table>
      </section>
    </template>

    <FormModal v-if="siteForm.open" :title="siteForm.id ? 'Sửa điểm chấm công' : 'Thêm điểm chấm công'" :busy="busy" @close="siteForm.open = false" @submit="saveSite">
      <label class="block text-xs font-semibold text-slate-600">Tên điểm *<input v-model="siteForm.name" name="name" :class="input" maxlength="200" /></label>
      <label class="block text-xs font-semibold text-slate-600">Địa chỉ<input v-model="siteForm.address" name="address" :class="input" maxlength="500" /></label>
      <div class="grid grid-cols-2 gap-3">
        <label class="block text-xs font-semibold text-slate-600">Vĩ độ *<input v-model="siteForm.lat" name="lat" inputmode="decimal" :class="input" placeholder="10.7769" @paste="pasteCoords" /></label>
        <label class="block text-xs font-semibold text-slate-600">Kinh độ *<input v-model="siteForm.lng" name="lng" inputmode="decimal" :class="input" placeholder="106.7009" /></label>
      </div>
      <p class="text-[11px] text-slate-500">Mẹo: chuột phải vào vị trí trên Google Maps để copy toạ độ, rồi dán vào ô Vĩ độ.</p>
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
      <p class="text-[11px] text-slate-500">Để trống "Đến ngày" nếu phân công không thời hạn.</p>
    </FormModal>
  </div>
</template>
