import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setToken } from '../auth'
import ZaloPersonalPanel from '../views/settings/ZaloPersonalPanel.vue'
import { calls, mockFetch, res } from './helpers'

const Q = { reviewed: 20, exact: 18, edited: 1, rejected: 1, window: 50, auto_blocked: 'Zalo cá nhân chưa bật tự gửi: mọi nháp chờ người duyệt' }
const base = { configured: true, account_name: null, qr: null, error: null, quality: Q }

beforeEach(() => setToken('t'))
afterEach(() => vi.unstubAllGlobals())

describe('ZaloPersonalPanel', () => {
  it('chưa đăng nhập: bấm Kết nối thì hiện mã QR', async () => {
    const fn = mockFetch((u, i) =>
      i.method === 'POST' && u.endsWith('/api/zalo-personal/login')
        ? res(200, { ...base, state: 'qr', qr: 'data:image/png;base64,AAA' })
        : res(200, { ...base, state: 'logged_out', error: 'Phiên đăng nhập đã hết hiệu lực' }),
    )
    const w = mount(ZaloPersonalPanel)
    await flushPromises()
    expect(w.find('[data-state]').text()).toContain('Chưa đăng nhập')
    expect(w.text()).toContain('Phiên đăng nhập đã hết hiệu lực')
    expect(w.find('[data-quality]').text()).toContain('Tỷ lệ đạt 90%')
    await w.findAll('button').find((b) => b.text().includes('Kết nối'))!.trigger('click')
    await flushPromises()
    expect(calls(fn, 'POST', '/api/zalo-personal/login')).toHaveLength(1)
    expect(w.find('img[alt="Mã QR đăng nhập Zalo"]').attributes('src')).toBe('data:image/png;base64,AAA')
    w.unmount()
  })

  it('đã kết nối: hiện tên số, có Kéo lại tin cũ và Ngắt kết nối', async () => {
    mockFetch(() => res(200, { ...base, state: 'connected', account_name: 'NgayDem Glass', quality: { ...Q, auto_blocked: '' } }))
    const w = mount(ZaloPersonalPanel)
    await flushPromises()
    expect(w.find('[data-state]').text()).toContain('Đã kết nối: NgayDem Glass')
    const labels = w.findAll('button').map((b) => b.text())
    expect(labels).toContain('Đồng bộ tin cũ từ điện thoại')
    expect(labels).toContain('Ngắt kết nối')
    expect(labels).not.toContain('Kết nối')
    expect(w.find('[data-quality]').text()).toContain('Đủ điều kiện tự gửi')
  })
})

describe('ZaloPersonalPanel đồng bộ', () => {
  it('gửi số ngày đã chọn và hiện hướng dẫn xác nhận trên điện thoại', async () => {
    const fn = mockFetch((_u, i) =>
      i.method === 'POST'
        ? res(200, { ...base, state: 'connected', sync: { status: 'waiting_confirm', days: 90, conversations: 0, messages: 0, error: null } })
        : res(200, { ...base, state: 'connected', sync: null }),
    )
    const w = mount(ZaloPersonalPanel)
    await flushPromises()
    await w.find('#zp-days').setValue('90')
    await w.findAll('button').find((b) => b.text().includes('Đồng bộ tin cũ'))!.trigger('click')
    await flushPromises()
    expect(calls(fn, 'POST', '/api/zalo-personal/sync?days=90')).toHaveLength(1)
    expect(w.find('[data-sync]').text()).toContain('bấm đồng ý đồng bộ')
    w.unmount()
  })
})
