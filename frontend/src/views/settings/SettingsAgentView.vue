<script setup lang="ts">
// Agent CSKH: nạp hội thoại cũ để agent học văn phong nhân viên, và bản mô tả văn phong dùng mỗi lần soạn.
import { onMounted, ref } from 'vue'
import { ApiError, clearStyleExamples, draftStyleGuide, fetchStyle, importStyle, saveStyleGuide, type StyleImportResult, type StyleInfo } from '../../api'
import PageHeader from '../../components/PageHeader.vue'
import ZaloPersonalPanel from './ZaloPersonalPanel.vue'
import { toast } from '../../toast'

const info = ref<StyleInfo | null>(null)
const denied = ref('')
const guide = ref('')

const staff = ref('')
const mode = ref<'text' | 'facebook'>('text')
const paste = ref('')
const files = ref<File[]>([])
const result = ref<(StyleImportResult & { dry: boolean }) | null>(null)
const busy = ref<'' | 'preview' | 'import' | 'clear' | 'draft' | 'save'>('')

const EXAMPLE = `[09:12] Anh Tuấn: Vách kính 10mm giá sao em
[09:15] Lan CSKH: Dạ em chào anh ạ, bên em 650k/m2 chưa VAT anh nhé
[09:16] Anh Tuấn: Ok em
---
Chị Hà: Bao giờ lắp được em
Lan CSKH: Dạ 3-5 ngày sau khi chốt kích thước chị nha`

const inp = 'w-full rounded-lg border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500'
const tab = (on: boolean) => `px-3 py-1.5 rounded-full text-xs font-semibold ${on ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'}`

async function load() {
  try {
    info.value = await fetchStyle()
    guide.value = info.value.style_guide
  } catch (e) {
    if (e instanceof ApiError && e.status === 403) denied.value = e.detail
    else toast((e as Error).message, 'error')
  }
}
onMounted(load)

function pickFiles(e: Event) {
  files.value = [...((e.target as HTMLInputElement).files ?? [])]
  result.value = null
}

async function run(dry: boolean) {
  const names = staff.value.split(',').map((s) => s.trim()).filter(Boolean)
  if (!names.length) return toast('Nhập tên nhân viên CSKH như hiển thị trong hội thoại', 'error')
  const contents = mode.value === 'text' ? [paste.value] : await Promise.all(files.value.map((f) => f.text()))
  if (!contents.some((c) => c.trim())) return toast(mode.value === 'text' ? 'Dán nội dung hội thoại vào ô bên dưới' : 'Chọn file JSON của Facebook', 'error')
  busy.value = dry ? 'preview' : 'import'
  try {
    // Facebook: mỗi file là 1 hội thoại, gửi lần lượt rồi cộng dồn
    const sum: StyleImportResult = { conversations: 0, pairs: 0, added: 0, duplicates: 0, samples: [] }
    for (const content of contents.filter((c) => c.trim())) {
      const r = await importStyle({ format: mode.value, content, staff_names: names, dry_run: dry })
      sum.conversations += r.conversations
      sum.pairs += r.pairs
      sum.added += r.added
      sum.duplicates += r.duplicates
      sum.samples.push(...r.samples.slice(0, 3 - sum.samples.length))
    }
    result.value = { ...sum, dry }
    if (!dry) {
      toast(`Đã nhập ${sum.added} cặp hội thoại${sum.duplicates ? `, bỏ qua ${sum.duplicates} cặp trùng` : ''}`)
      await load()
    }
  } catch (e) {
    toast((e as Error).message, 'error')
  } finally {
    busy.value = ''
  }
}

async function clearAll() {
  if (!confirm('Xoá toàn bộ hội thoại đã nhập? Các cặp học từ nháp đã duyệt vẫn được giữ.')) return
  busy.value = 'clear'
  try {
    info.value = await clearStyleExamples()
    result.value = null
    toast('Đã xoá dữ liệu đã nhập')
  } catch (e) {
    toast((e as Error).message, 'error')
  } finally {
    busy.value = ''
  }
}

async function aiDraft() {
  if (guide.value.trim() && !confirm('Thay bản mô tả hiện tại bằng bản AI soạn? (chưa lưu cho tới khi bấm Lưu)')) return
  busy.value = 'draft'
  try {
    guide.value = (await draftStyleGuide()).style_guide
    toast('AI đã soạn xong, xem lại rồi bấm Lưu')
  } catch (e) {
    toast((e as Error).message, 'error')
  } finally {
    busy.value = ''
  }
}

async function save() {
  busy.value = 'save'
  try {
    info.value = await saveStyleGuide(guide.value)
    toast('Đã lưu văn phong, agent dùng từ tin nhắn tiếp theo')
  } catch (e) {
    toast((e as Error).message, 'error')
  } finally {
    busy.value = ''
  }
}
</script>

<template>
  <div class="space-y-4">
    <PageHeader title="Agent CSKH" subtitle="Cho agent học văn phong nhân viên chăm sóc khách hàng từ hội thoại cũ trên Zalo và Messenger." />

    <p v-if="denied" class="bg-white rounded-2xl border border-slate-200 p-6 text-sm text-slate-500"><i class="fa-solid fa-lock mr-2"></i>{{ denied }}</p>

    <template v-else-if="info">
      <div class="grid grid-cols-2 sm:grid-cols-3 gap-3">
        <div class="bg-white rounded-2xl border border-slate-200 p-4">
          <div class="text-xs text-slate-500">Cặp hỏi–đáp đã nhập</div>
          <div class="text-2xl font-bold text-slate-800" data-stat="imported">{{ info.imported }}</div>
        </div>
        <div class="bg-white rounded-2xl border border-slate-200 p-4">
          <div class="text-xs text-slate-500">Học từ nháp đã duyệt</div>
          <div class="text-2xl font-bold text-slate-900" data-stat="approved">{{ info.approved }}</div>
        </div>
        <div class="col-span-2 sm:col-span-1 bg-white rounded-2xl border border-slate-200 p-4">
          <div class="text-xs text-slate-500">Bản mô tả văn phong</div>
          <div :class="['text-sm font-semibold mt-1.5', info.style_guide ? 'text-emerald-700' : 'text-amber-600']">
            <i :class="['fa-solid mr-1', info.style_guide ? 'fa-circle-check' : 'fa-circle-exclamation']"></i>{{ info.style_guide ? 'Đã có' : 'Chưa có' }}
          </div>
        </div>
      </div>

      <ZaloPersonalPanel />

      <div class="grid lg:grid-cols-2 gap-4 items-start">
        <section class="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
          <div>
            <h2 class="font-bold text-slate-800">1. Nạp hội thoại cũ</h2>
            <p class="text-xs text-slate-500 mt-0.5">Mỗi lượt khách hỏi và câu nhân viên trả lời ngay sau thành một ví dụ. Số điện thoại, email được che trước khi lưu.</p>
          </div>
          <div>
            <label for="ag-staff" class="block text-xs font-semibold text-slate-600 mb-1">Tên nhân viên CSKH trong hội thoại <span class="text-rose-500">*</span></label>
            <input id="ag-staff" v-model="staff" :class="inp" placeholder="VD: Lan CSKH, Kính Việt (tên Page)" />
            <p class="text-[11px] text-slate-400 mt-1">Đúng như tên hiển thị khi xuất/copy, nhiều tên cách nhau dấu phẩy. Người còn lại được coi là khách.</p>
          </div>
          <div class="flex gap-2">
            <button type="button" :class="tab(mode === 'text')" @click="(mode = 'text'), (result = null)">Dán văn bản (Zalo, Messenger)</button>
            <button type="button" :class="tab(mode === 'facebook')" @click="(mode = 'facebook'), (result = null)">File JSON Facebook</button>
          </div>
          <div v-if="mode === 'text'">
            <label for="ag-paste" class="block text-xs font-semibold text-slate-600 mb-1">Nội dung hội thoại</label>
            <textarea id="ag-paste" v-model="paste" rows="10" :class="[inp, 'font-mono text-xs']" :placeholder="EXAMPLE"></textarea>
            <p class="text-[11px] text-slate-400 mt-1">Mỗi tin một dòng dạng <b>Tên: nội dung</b> (có giờ phía trước cũng được). Dòng không có tên là nối tiếp tin trước. Ngăn cách các hội thoại bằng dòng <b>---</b>.</p>
          </div>
          <div v-else>
            <label for="ag-files" class="block text-xs font-semibold text-slate-600 mb-1">Các file message_1.json</label>
            <input id="ag-files" type="file" accept=".json,application/json" multiple class="block w-full text-sm" @change="pickFiles" />
            <p class="text-[11px] text-slate-400 mt-1">Từ "Tải thông tin của bạn" của Facebook/Page, định dạng JSON, mục tin nhắn. Mỗi thư mục hội thoại có một file message_1.json. Chọn được nhiều file.</p>
          </div>
          <div class="flex flex-wrap gap-2">
            <button type="button" :disabled="!!busy" class="h-10 px-4 rounded-lg bg-slate-100 hover:bg-slate-200 disabled:opacity-50 text-slate-700 text-sm font-semibold" @click="run(true)">
              <i :class="['fa-solid mr-1', busy === 'preview' ? 'fa-spinner fa-spin' : 'fa-eye']"></i>Xem trước
            </button>
            <button type="button" :disabled="!!busy" class="h-10 px-4 rounded-lg bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm font-semibold" @click="run(false)">
              <i :class="['fa-solid mr-1', busy === 'import' ? 'fa-spinner fa-spin' : 'fa-file-import']"></i>Nhập vào kho học
            </button>
            <button v-if="info.imported" type="button" :disabled="!!busy" class="h-10 px-3 ml-auto rounded-lg text-slate-500 hover:text-rose-600 hover:bg-rose-50 text-sm" @click="clearAll">
              <i class="fa-solid fa-trash-can mr-1"></i>Xoá dữ liệu đã nhập
            </button>
          </div>
          <div v-if="result" data-result class="rounded-xl bg-slate-50 border border-slate-200 p-3 text-sm">
            <p class="font-semibold text-slate-700">
              {{ result.dry ? 'Xem trước:' : 'Đã nhập:' }} {{ result.conversations }} hội thoại, {{ result.pairs }} cặp hỏi–đáp
              <span v-if="!result.dry" class="font-normal text-slate-500">({{ result.added }} mới, {{ result.duplicates }} trùng)</span>
            </p>
            <div v-for="(s, i) in result.samples" :key="i" class="mt-2 text-xs border-t border-slate-200 pt-2">
              <p class="text-slate-500 whitespace-pre-wrap break-words"><b>Khách:</b> {{ s.customer_text }}</p>
              <p class="text-violet-700 whitespace-pre-wrap break-words mt-0.5"><b>NV:</b> {{ s.reply }}</p>
            </div>
          </div>
        </section>

        <section class="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
          <div>
            <h2 class="font-bold text-slate-800">2. Văn phong</h2>
            <p class="text-xs text-slate-500 mt-0.5">Đưa vào mọi lần agent soạn, cùng vài ví dụ giống tin khách nhất. Để AI soạn từ dữ liệu đã nhập rồi sửa lại cho đúng ý.</p>
          </div>
          <label for="ag-guide" class="sr-only">Bản mô tả văn phong</label>
          <textarea
            id="ag-guide"
            v-model="guide"
            rows="14"
            maxlength="4000"
            :class="inp"
            placeholder="- Xưng em, gọi khách là anh/chị&#10;- Câu ngắn, luôn mở đầu bằng Dạ, kết bằng ạ/nhé&#10;- Chưa có giá thì hẹn kiểm tra và xin số điện thoại"
          ></textarea>
          <div class="flex flex-wrap gap-2">
            <button type="button" :disabled="!!busy" class="h-10 px-4 rounded-lg bg-violet-50 hover:bg-violet-100 disabled:opacity-50 text-violet-700 text-sm font-semibold" @click="aiDraft">
              <i :class="['fa-solid mr-1', busy === 'draft' ? 'fa-spinner fa-spin' : 'fa-wand-magic-sparkles']"></i>AI soạn từ dữ liệu
            </button>
            <button type="button" :disabled="!!busy || guide === info.style_guide" class="h-10 px-4 ml-auto rounded-lg bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm font-semibold" @click="save">
              <i class="fa-solid fa-floppy-disk mr-1"></i>Lưu
            </button>
          </div>
        </section>
      </div>
    </template>
  </div>
</template>
