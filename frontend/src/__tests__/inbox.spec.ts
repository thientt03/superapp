import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Conversation, ConversationDetail } from '../api'
import { setToken } from '../auth'
import { toasts } from '../toast'
import CrmInboxView from '../views/crm/CrmInboxView.vue'
import { calls, emp, mockFetch, res, testRouter } from './helpers'

const conv = (over: Partial<Conversation> = {}): Conversation => ({
  id: 1,
  channel: 'zalo',
  customer_name: 'Anh Hoàng',
  customer_avatar: null,
  assignees: [],
  status: 'open',
  unread: 2,
  last_message_at: '2026-12-23T10:00:00+07:00',
  last_message_preview: 'Báo giá giúp anh',
  ...over,
})
const detail = (over: Partial<ConversationDetail> = {}): ConversationDetail => ({
  ...conv({ unread: 0 }),
  messages: [{ id: 1, direction: 'in', body: 'Báo giá giúp anh', sender: null, created_at: '2026-12-23T10:00:00+07:00' }],
  ...over,
})

function handler(list: Conversation[], onWrite?: (u: string, i: RequestInit) => unknown) {
  return (u: string, i: RequestInit) => {
    if (i.method && i.method !== 'GET') return onWrite?.(u, i) ?? res(200, detail())
    if (u.includes('/api/inbox/channels')) return res(200, [{ channel: 'zalo', connected: false }, { channel: 'facebook', connected: true }])
    if (u.includes('/api/employees')) return res(200, [emp('u1'), emp('u2')])
    if (/\/api\/inbox\/conversations\/\d+$/.test(u)) return res(200, detail())
    return res(200, list)
  }
}

beforeEach(() => {
  setToken('t')
  toasts.value = []
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
  document.body.innerHTML = ''
})

const mountView = async (start = '/crm/inbox') => {
  const w = mount(CrmInboxView, { attachTo: document.body, global: { plugins: [await testRouter(start)] } })
  await flushPromises()
  return w
}
const btn = (w: Awaited<ReturnType<typeof mountView>>, text: string) => w.findAll('button').find((b) => b.text().includes(text))!

describe('CrmInboxView', () => {
  it('hiện danh sách, badge kênh, số chưa đọc và trạng thái kết nối', async () => {
    const fn = mockFetch(handler([conv(), conv({ id: 2, channel: 'facebook', customer_name: 'Chị Lan', unread: 0, assignees: [emp('u2', 'Trần Thị B')] })]))
    const w = await mountView()
    expect(calls(fn, 'GET', '/api/inbox/conversations?status=open')).toHaveLength(1)
    const text = document.body.textContent!
    expect(text).toContain('Anh Hoàng')
    expect(text).toContain('Chị Lan')
    expect(text).toContain('Trần Thị B')
    expect(text).toContain('Chưa giao')
    expect(text).toContain('Zalo: Giả lập')
    expect(text).toContain('Facebook: Đã kết nối')
    expect(w.find('[data-conv="1"]').text()).toContain('2')
    w.unmount()
  })

  it('lọc theo kênh, trạng thái và giao cho tôi', async () => {
    const fn = mockFetch(handler([]))
    const w = await mountView()
    await btn(w, 'Facebook').trigger('click')
    await flushPromises()
    expect(calls(fn, 'GET', 'channel=facebook&status=open')).toHaveLength(1)
    await w.find('select[aria-label="Trạng thái"]').setValue('')
    await w.find('input[type=checkbox]').setValue(true)
    await flushPromises()
    expect(calls(fn, 'GET', '/api/inbox/conversations?channel=facebook&mine=true')).toHaveLength(1)
    expect(document.body.textContent).toContain('Không có hội thoại nào')
    w.unmount()
  })

  it('mở hội thoại, gửi trả lời bằng Enter, Shift+Enter không gửi', async () => {
    const fn = mockFetch(
      handler([conv()], () =>
        res(201, detail({ messages: [...detail().messages, { id: 2, direction: 'out', body: 'Dạ em gửi ạ', sender: emp('u1', 'Nguyễn Văn A'), created_at: '2026-12-23T10:01:00+07:00' }] })),
      ),
    )
    const w = await mountView()
    await w.find('[data-conv="1"]').trigger('click')
    await flushPromises()
    expect(w.find('[data-conv="1"]').text()).not.toMatch(/Báo giá giúp anh\s*2/)
    const ta = w.find('textarea[aria-label="Nội dung trả lời"]')
    await ta.setValue('  Dạ em gửi ạ ')
    await ta.trigger('keydown', { key: 'Enter', shiftKey: true })
    await flushPromises()
    expect(calls(fn, 'POST', '/messages')).toHaveLength(0)
    await ta.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    const [post] = calls(fn, 'POST', '/api/inbox/conversations/1/messages')
    expect(JSON.parse(String(post![1]!.body))).toEqual({ body: 'Dạ em gửi ạ' })
    expect((ta.element as HTMLTextAreaElement).value).toBe('')
    expect(document.body.textContent).toContain('Nguyễn Văn A')
    w.unmount()
  })

  it('gửi lỗi (kênh từ chối) thì giữ nội dung và báo lỗi', async () => {
    mockFetch(handler([conv()], () => res(502, { detail: 'Zalo từ chối tin nhắn: token invalid' })))
    const w = await mountView()
    await w.find('[data-conv="1"]').trigger('click')
    await flushPromises()
    const ta = w.find('textarea[aria-label="Nội dung trả lời"]')
    await ta.setValue('Xin chào')
    await w.find('form').trigger('submit')
    await flushPromises()
    expect((ta.element as HTMLTextAreaElement).value).toBe('Xin chào')
    expect(toasts.value.at(-1)).toMatchObject({ msg: 'Zalo từ chối tin nhắn: token invalid', kind: 'error' })
    w.unmount()
  })

  it('giao người phụ trách, bỏ giao và đánh dấu đã xử lý', async () => {
    const fn = mockFetch(handler([conv()]))
    const w = await mountView()
    await w.find('[data-conv="1"]').trigger('click')
    await flushPromises()
    const pickBtn = () => w.find('button[aria-label="Người phụ trách"]')
    const boxes = () => [...document.querySelectorAll('[role="dialog"] input[type="checkbox"]')] as HTMLInputElement[]
    const save = async () => {
      ;[...document.querySelectorAll('[role="dialog"] button')].find((b) => b.textContent?.includes('Lưu'))!.dispatchEvent(new Event('click'))
      await flushPromises()
    }
    expect(pickBtn().text()).toContain('Chưa giao')
    // tick 2 người rồi Lưu: gửi 1 lần với cả 2
    await pickBtn().trigger('click')
    boxes().forEach((b) => b.click())
    await save()
    // mở lại, Lưu mà không đổi gì thì không gửi
    await pickBtn().trigger('click')
    await save()
    await btn(w, 'Đã xử lý').trigger('click')
    await flushPromises()
    const bodies = calls(fn, 'PATCH', '/api/inbox/conversations/1').map(([, i]) => JSON.parse(String(i!.body)))
    expect(bodies).toEqual([{ assignee_ids: ['u1', 'u2'] }, { status: 'done' }])
    w.unmount()
  })

  it('giả lập tin đến: chỉ liệt kê kênh chưa kết nối, bắt buộc nhập đủ', async () => {
    const fn = mockFetch(handler([conv()], () => res(201, detail())))
    const w = await mountView()
    await btn(w, 'Giả lập tin đến').trigger('click')
    await flushPromises()
    const opts = [...document.querySelectorAll<HTMLOptionElement>('#sim-channel option')].map((o) => o.value)
    expect(opts).toEqual(['zalo'])
    const form = [...document.querySelectorAll('form')].find((f) => f.querySelector('#sim-name'))!
    form.dispatchEvent(new Event('submit'))
    await flushPromises()
    expect(calls(fn, 'POST', '/api/inbox/simulate')).toHaveLength(0)
    expect(document.body.textContent).toContain('Nhập tên khách và nội dung tin nhắn')
    await w.find('#sim-name').setValue(' Chị Mai ')
    await w.find('#sim-body').setValue('Còn hàng không shop?')
    form.dispatchEvent(new Event('submit'))
    await flushPromises()
    const [post] = calls(fn, 'POST', '/api/inbox/simulate')
    expect(JSON.parse(String(post![1]!.body))).toEqual({ channel: 'zalo', customer_name: 'Chị Mai', body: 'Còn hàng không shop?' })
    expect(document.querySelector('#sim-name')).toBeNull()
    w.unmount()
  })

  it('tự làm mới danh sách mỗi 10 giây', async () => {
    const router = await testRouter('/crm/inbox')
    vi.useFakeTimers()
    const fn = mockFetch(handler([]))
    const w = mount(CrmInboxView, { global: { plugins: [router] } })
    await vi.advanceTimersByTimeAsync(0)
    const before = calls(fn, 'GET', '/api/inbox/conversations?').length
    await vi.advanceTimersByTimeAsync(10_000)
    expect(calls(fn, 'GET', '/api/inbox/conversations?').length).toBe(before + 1)
    w.unmount()
    await vi.advanceTimersByTimeAsync(20_000)
    expect(calls(fn, 'GET', '/api/inbox/conversations?').length).toBe(before + 1)
  })

  it('mở thẳng hội thoại từ link thông báo ?c=', async () => {
    const fn = mockFetch(handler([conv()]))
    const w = await mountView('/crm/inbox?c=1')
    expect(calls(fn, 'GET', '/api/inbox/conversations/1')).toHaveLength(1)
    expect(w.find('textarea[aria-label="Nội dung trả lời"]').exists()).toBe(true)
    w.unmount()
  })
})
