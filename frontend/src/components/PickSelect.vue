<script setup lang="ts">
// Ô chọn cho danh sách dài (nhân viên...): chỉ hiện vài mục đầu, mục "Xem thêm…" mở hộp tìm kiếm.
// Vẫn là <select> gốc nên giữ nguyên giao diện chung, bàn phím và v-model.
import { computed, nextTick, ref } from 'vue'
import { normalize } from '../format'

type Option = { value: string; label: string }
const MORE = '__more__'

const props = withDefaults(
  defineProps<{
    modelValue: string
    options: Option[]
    placeholder?: string | null // nhãn mục trống; null = không có mục trống
    limit?: number
    searchTitle?: string
    id?: string
    disabled?: boolean
    selectClass?: string
    ariaLabel?: string
  }>(),
  { placeholder: '-- Chọn --', limit: 5, searchTitle: 'Tìm nhân viên', id: undefined, selectClass: '', ariaLabel: undefined },
)
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const visible = computed(() => {
  const head = props.options.slice(0, props.limit)
  const cur = props.options.find((o) => o.value === props.modelValue)
  // mục đang chọn nằm ngoài nhóm đầu thì vẫn phải hiện để ô không trống
  return cur && !head.includes(cur) ? [cur, ...head] : head
})
const hidden = computed(() => props.options.length - visible.value.length)

function onChange(e: Event) {
  const el = e.target as HTMLSelectElement
  if (el.value !== MORE) return emit('update:modelValue', el.value)
  el.value = props.modelValue // không giữ "Xem thêm" làm giá trị
  openSearch()
}

const open = ref(false)
const q = ref('')
const input = ref<HTMLInputElement | null>(null)
const matches = computed(() => {
  const k = normalize(q.value.trim())
  return k ? props.options.filter((o) => normalize(o.label).includes(k)) : props.options
})

async function openSearch() {
  q.value = ''
  open.value = true
  await nextTick()
  input.value?.focus()
}
function pick(v: string) {
  emit('update:modelValue', v)
  open.value = false
}
function onEnter() {
  if (matches.value.length) pick(matches.value[0]!.value)
}
</script>

<template>
  <select :id="id" :value="modelValue" :disabled="disabled" :class="selectClass" :aria-label="ariaLabel" @change="onChange">
    <option v-if="placeholder !== null" value="">{{ placeholder }}</option>
    <option v-for="o in visible" :key="o.value" :value="o.value">{{ o.label }}</option>
    <option v-if="hidden > 0" :value="MORE">Xem thêm… (còn {{ hidden }})</option>
  </select>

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
        <ul class="max-h-80 overflow-y-auto p-1" role="listbox">
          <li v-if="!matches.length" class="px-3 py-6 text-center text-sm text-slate-400">Không tìm thấy</li>
          <li v-for="o in matches" :key="o.value">
            <button
              type="button"
              role="option"
              :aria-selected="o.value === modelValue"
              :class="['w-full flex items-center gap-2 text-left px-3 py-2 rounded-lg text-sm hover:bg-slate-50', o.value === modelValue ? 'font-semibold text-brand-700' : 'text-slate-700']"
              @click="pick(o.value)"
            >
              <span class="flex-1 truncate">{{ o.label }}</span>
              <i v-if="o.value === modelValue" class="fa-solid fa-check text-xs text-brand-600"></i>
            </button>
          </li>
        </ul>
        <div class="px-4 py-2 border-t border-slate-100 text-xs text-slate-400">{{ matches.length }} / {{ options.length }} kết quả</div>
      </div>
    </div>
  </Teleport>
</template>
