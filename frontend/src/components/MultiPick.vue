<script setup lang="ts">
// Chọn nhiều người (vd. cùng phụ trách hội thoại): nút hiện tên đã chọn, bấm mở hộp tìm + tick, bấm "Lưu" mới gửi.
import { computed, nextTick, ref } from 'vue'
import { normalize } from '../format'

type Option = { value: string; label: string }

const props = withDefaults(
  defineProps<{
    modelValue: string[]
    options: Option[]
    placeholder?: string
    searchTitle?: string
    ariaLabel?: string
    buttonClass?: string
  }>(),
  { placeholder: '-- Chọn --', searchTitle: 'Tìm nhân viên', ariaLabel: undefined, buttonClass: '' },
)
const emit = defineEmits<{ 'update:modelValue': [value: string[]] }>()

const chosen = computed(() => props.options.filter((o) => props.modelValue.includes(o.value)))

const open = ref(false)
const q = ref('')
const draft = ref<string[]>([])
const order = ref<Option[]>([])
const input = ref<HTMLInputElement | null>(null)
const matches = computed(() => {
  const k = normalize(q.value.trim())
  return k ? order.value.filter((o) => normalize(o.label).includes(k)) : order.value
})

async function openDialog() {
  q.value = ''
  draft.value = [...props.modelValue]
  // người đang được giao lên đầu; giữ thứ tự này khi tick để danh sách không nhảy
  order.value = [...chosen.value, ...props.options.filter((o) => !props.modelValue.includes(o.value))]
  open.value = true
  await nextTick()
  input.value?.focus()
}
function toggle(v: string) {
  draft.value = draft.value.includes(v) ? draft.value.filter((x) => x !== v) : [...draft.value, v]
}
function save() {
  const same = draft.value.length === props.modelValue.length && draft.value.every((v) => props.modelValue.includes(v))
  if (!same) emit('update:modelValue', draft.value)
  open.value = false
}
function onEnter() {
  if (matches.value.length) toggle(matches.value[0]!.value)
}
</script>

<template>
  <button
    type="button"
    :aria-label="ariaLabel"
    :title="chosen.map((o) => o.label).join(', ')"
    :class="['flex items-center gap-2 text-left bg-white', buttonClass]"
    @click="openDialog"
  >
    <i class="fa-solid fa-user-group text-slate-400"></i>
    <span :class="['flex-1 truncate', chosen.length ? 'text-slate-700' : 'text-slate-400']">{{ chosen[0]?.label ?? placeholder }}</span>
    <!-- số người còn lại tách riêng để tên dài bị cắt vẫn thấy -->
    <span v-if="chosen.length > 1" class="shrink-0 px-1.5 rounded-full bg-brand-50 text-brand-700 text-[11px] font-semibold">+{{ chosen.length - 1 }}</span>
    <i class="fa-solid fa-chevron-down text-[10px] text-slate-400"></i>
  </button>

  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-[60] bg-slate-900/50 flex items-start justify-center p-4 pt-[12vh]" @click.self="open = false">
      <div role="dialog" aria-modal="true" :aria-label="searchTitle" class="w-full max-w-md bg-white rounded-2xl shadow-2xl overflow-hidden" @keydown.esc.stop="open = false">
        <div class="flex items-center gap-2 px-4 py-3 border-b border-slate-100">
          <i class="fa-solid fa-magnifying-glass text-slate-400"></i>
          <input
            ref="input"
            v-model="q"
            type="search"
            :placeholder="`${searchTitle}… (gõ không dấu cũng được)`"
            :aria-label="searchTitle"
            class="flex-1 text-sm focus:outline-none"
            @keydown.enter.prevent="onEnter"
          />
          <button type="button" aria-label="Đóng" class="w-8 h-8 rounded-full hover:bg-slate-100 text-slate-500" @click="open = false">
            <i class="fa-solid fa-xmark"></i>
          </button>
        </div>
        <ul class="max-h-80 overflow-y-auto p-1">
          <li v-if="!matches.length" class="px-3 py-6 text-center text-sm text-slate-400">Không tìm thấy</li>
          <li v-for="o in matches" :key="o.value">
            <label class="w-full flex items-center gap-3 px-3 py-2 rounded-lg text-sm hover:bg-slate-50 cursor-pointer">
              <input type="checkbox" class="w-4 h-4 accent-brand-600" :checked="draft.includes(o.value)" @change="toggle(o.value)" />
              <span :class="['flex-1 truncate', draft.includes(o.value) ? 'font-semibold text-brand-700' : 'text-slate-700']">{{ o.label }}</span>
            </label>
          </li>
        </ul>
        <div class="flex items-center gap-2 px-4 py-2.5 border-t border-slate-100">
          <span class="text-xs text-slate-500">Đã chọn {{ draft.length }}</span>
          <button v-if="draft.length" type="button" class="text-xs text-slate-500 hover:text-rose-600 underline" @click="draft = []">Bỏ chọn hết</button>
          <button type="button" class="ml-auto h-8 px-4 rounded-lg bg-brand-600 hover:bg-brand-700 text-white text-xs font-semibold" @click="save">Lưu</button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
