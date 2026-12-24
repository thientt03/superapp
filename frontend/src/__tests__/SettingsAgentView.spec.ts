import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setToken } from '../auth'
import { toasts } from '../toast'
import SettingsAgentView from '../views/settings/SettingsAgentView.vue'
import { calls, mockFetch, res } from './helpers'

const INFO = { style_guide: '', imported: 0, approved: 2 }
const ZALO = { configured: false, state: 'off', account_name: null, qr: null, error: null, quality: { reviewed: 0, exact: 0, edited: 0, rejected: 0, window: 50, auto_blocked: 'x' } }
const RESULT = { conversations: 2, pairs: 3, added: 0, duplicates: 0, samples: [{ customer_text: 'Giá sao em', reply: 'Dạ 650k ạ' }] }

beforeEach(() => {
  setToken('t')
  toasts.value = []
})
afterEach(() => vi.unstubAllGlobals())

const btn = (w: ReturnType<typeof mount>, t: string) => w.findAll('button').find((b) => b.text().includes(t))!

describe('SettingsAgentView', () => {
  it('xem trước rồi nhập hội thoại dán vào', async () => {
    const fn = mockFetch((u, i) => {
      if (u.endsWith('/api/agent/style/import')) {
        const b = JSON.parse(String(i.body))
        return res(200, b.dry_run ? RESULT : { ...RESULT, added: 3 })
      }
      return res(200, u.endsWith('/api/zalo-personal') ? ZALO : INFO)
    })
    const w = mount(SettingsAgentView)
    await flushPromises()
    expect(w.find('[data-stat="approved"]').text()).toBe('2')
    await btn(w, 'Xem trước').trigger('click')
    expect(toasts.value.at(-1)?.msg).toContain('tên nhân viên')
    await w.find('#ag-staff').setValue('Lan CSKH, Kính Việt')
    await w.find('#ag-paste').setValue('Anh A: Giá sao em\nLan CSKH: Dạ 650k ạ')
    await btn(w, 'Xem trước').trigger('click')
    await flushPromises()
    expect(w.find('[data-result]').text()).toContain('Xem trước: 2 hội thoại, 3 cặp')
    expect(w.find('[data-result]').text()).toContain('Dạ 650k ạ')
    await btn(w, 'Nhập vào kho học').trigger('click')
    await flushPromises()
    const bodies = calls(fn, 'POST', '/api/agent/style/import').map(([, i]) => JSON.parse(String(i!.body)))
    expect(bodies[1]).toEqual({ format: 'text', content: 'Anh A: Giá sao em\nLan CSKH: Dạ 650k ạ', staff_names: ['Lan CSKH', 'Kính Việt'], dry_run: false })
    expect(toasts.value.at(-1)?.msg).toBe('Đã nhập 3 cặp hội thoại')
  })

  it('AI soạn văn phong rồi Lưu', async () => {
    const fn = mockFetch((u, i) => {
      if (u.endsWith('/guide/draft')) return res(200, { style_guide: '- Xưng em' })
      if (u.endsWith('/guide')) return res(200, { ...INFO, style_guide: JSON.parse(String(i.body)).style_guide })
      return res(200, u.endsWith('/api/zalo-personal') ? ZALO : INFO)
    })
    const w = mount(SettingsAgentView)
    await flushPromises()
    await btn(w, 'AI soạn từ dữ liệu').trigger('click')
    await flushPromises()
    expect((w.find('#ag-guide').element as HTMLTextAreaElement).value).toBe('- Xưng em')
    await btn(w, 'Lưu').trigger('click')
    await flushPromises()
    expect(JSON.parse(String(calls(fn, 'PUT', '/api/agent/style/guide')[0]![1]!.body))).toEqual({ style_guide: '- Xưng em' })
    expect(btn(w, 'Lưu').attributes('disabled')).toBeDefined()
  })

  it('không phải admin thì hiện thông báo khoá', async () => {
    mockFetch(() => res(403, { detail: 'Chỉ quản trị viên được cấu hình agent' }))
    const w = mount(SettingsAgentView)
    await flushPromises()
    expect(w.text()).toContain('Chỉ quản trị viên được cấu hình agent')
    expect(w.find('#ag-staff').exists()).toBe(false)
  })
})
