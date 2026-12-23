import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import PickSelect from '../components/PickSelect.vue'

const names = ['An', 'Bình', 'Chi', 'Dũng', 'Hà', 'Khánh', 'Lan Phương', 'Minh']
const options = names.map((n, i) => ({ value: `e${i}`, label: n }))

function make(modelValue = '') {
  return mount(PickSelect, { props: { modelValue, options }, attachTo: document.body })
}

describe('PickSelect', () => {
  it('chỉ hiện 5 mục đầu kèm "Xem thêm"', () => {
    const w = make()
    const labels = w.findAll('option').map((o) => o.text())
    expect(labels).toEqual(['-- Chọn --', 'An', 'Bình', 'Chi', 'Dũng', 'Hà', 'Xem thêm… (còn 3)'])
    w.unmount()
  })

  it('mục đang chọn nằm ngoài 5 mục đầu vẫn hiện', () => {
    const w = make('e7')
    expect(w.findAll('option').map((o) => o.text())).toContain('Minh')
    expect((w.find('select').element as HTMLSelectElement).value).toBe('e7')
    w.unmount()
  })

  it('chọn "Xem thêm" mở hộp tìm, tìm không dấu, bấm để chọn', async () => {
    const w = make('e0')
    const sel = w.find('select')
    await sel.setValue('__more__')
    expect(w.emitted('update:modelValue')).toBeUndefined()
    expect((sel.element as HTMLSelectElement).value).toBe('e0')

    const dialog = document.body.querySelector('[role="dialog"]')!
    expect(dialog).toBeTruthy()
    const input = dialog.querySelector('input')!
    input.value = 'phuong'
    input.dispatchEvent(new Event('input'))
    await w.vm.$nextTick()
    const opts = [...dialog.querySelectorAll('[role="option"]')] as HTMLButtonElement[]
    expect(opts.map((b) => b.textContent?.trim())).toEqual(['Lan Phương'])
    opts[0]!.click()
    await w.vm.$nextTick()
    expect(w.emitted('update:modelValue')).toEqual([['e6']])
    expect(document.body.querySelector('[role="dialog"]')).toBeNull()
    w.unmount()
  })

  it('chọn trực tiếp trong 5 mục đầu thì emit ngay', async () => {
    const w = make()
    await w.find('select').setValue('e2')
    expect(w.emitted('update:modelValue')).toEqual([['e2']])
    w.unmount()
  })

  it('danh sách ngắn không có "Xem thêm"', () => {
    const w = mount(PickSelect, { props: { modelValue: '', options: options.slice(0, 3) } })
    expect(w.findAll('option').map((o) => o.text())).not.toContain(expect.stringContaining('Xem thêm'))
    expect(w.findAll('option')).toHaveLength(4)
  })
})
