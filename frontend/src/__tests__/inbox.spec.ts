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
  has_draft: false,
  agent_enabled: true,
  ...over,
})
const detail = (over: Partial<ConversationDetail> = {}): ConversationDetail => ({
  ...conv({ unread: 0 }),
  messages: [{ id: 1, direction: 'in', body: 'Báo giá giúp anh', sender: null, created_at: '2026-12-23T10:00:00+07:00', by_agent: false }],
  draft: null,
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
        res(201, detail({ messages: [...detail().messages, { id: 2, direction: 'out', body: 'Dạ em gửi ạ', sender: emp('u1', 'Nguyễn Văn A'), created_at: '2026-12-23T10:01:00+07:00', by_agent: false }] })),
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

  const withDraft = () =>
    detail({
      has_draft: true,
      draft: {
        id: 9, reply: 'Dạ vách kính 10mm bên em 650.000đ/m2 ạ', topic: 'hoi_gia', risk: 'medium', reason: 'Lấy từ bảng giá',
        review_reason: 'Chủ đề chưa được bật tự gửi', facts: ['search_products(query=vach kinh) → 1 kết quả'],
        created_at: '2026-12-23T10:00:00+07:00', expires_at: null,
      },
    })

  it('nháp của Agent: hiện chủ đề, lý do duyệt, dữ liệu đã tra; Gửi nháp và Bỏ', async () => {
    const fn = mockFetch((u, i) => {
      if (/\/api\/inbox\/conversations\/\d+$/.test(u) && !i.method) return res(200, withDraft())
      return handler([conv({ has_draft: true })])(u, i)
    })
    const w = await mountView()
    expect(w.find('[data-conv="1"]').text()).toContain('Chờ duyệt')
    await w.find('[data-conv="1"]').trigger('click')
    await flushPromises()
    const box = w.find('[data-draft]')
    expect(box.text()).toContain('Dạ vách kính 10mm bên em 650.000đ/m2 ạ')
    expect(box.text()).toContain('Hỏi giá')
    expect(box.text()).toContain('Rủi ro vừa')
    expect(box.text()).toContain('Cần duyệt: Chủ đề chưa được bật tự gửi')
    expect(box.text()).toContain('search_products(query=vach kinh) → 1 kết quả')
    await btn(w, 'Gửi nháp').trigger('click')
    await flushPromises()
    expect(JSON.parse(String(calls(fn, 'POST', '/api/inbox/drafts/9/approve')[0]![1]!.body))).toEqual({})
    expect(w.find('[data-draft]').exists()).toBe(false) // server trả detail không còn nháp
    w.unmount()

    const fn2 = mockFetch((u, i) => {
      if (/\/api\/inbox\/conversations\/\d+$/.test(u) && !i.method) return res(200, withDraft())
      return handler([conv()])(u, i)
    })
    const w2 = await mountView()
    await w2.find('[data-conv="1"]').trigger('click')
    await flushPromises()
    await btn(w2, 'Bỏ').trigger('click')
    await flushPromises()
    expect(calls(fn2, 'POST', '/api/inbox/drafts/9/reject')).toHaveLength(1)
    w2.unmount()
  })

  it('Sửa nháp: đưa vào ô soạn, Gửi thành duyệt có sửa; Huỷ sửa thì gửi như tin thường', async () => {
    const fn = mockFetch((u, i) => {
      if (/\/api\/inbox\/conversations\/\d+$/.test(u) && !i.method) return res(200, withDraft())
      return handler([conv()])(u, i)
    })
    const w = await mountView()
    await w.find('[data-conv="1"]').trigger('click')
    await flushPromises()
    await btn(w, 'Sửa').trigger('click')
    const ta = w.find('textarea[aria-label="Nội dung trả lời"]')
    expect((ta.element as HTMLTextAreaElement).value).toBe('Dạ vách kính 10mm bên em 650.000đ/m2 ạ')
    expect(w.find('[data-draft]').exists()).toBe(false)
    await ta.setValue('Dạ vách kính 10mm 650.000đ/m2 chưa VAT ạ')
    await w.find('form').trigger('submit')
    await flushPromises()
    expect(JSON.parse(String(calls(fn, 'POST', '/api/inbox/drafts/9/approve')[0]![1]!.body))).toEqual({ body: 'Dạ vách kính 10mm 650.000đ/m2 chưa VAT ạ' })
    expect(calls(fn, 'POST', '/api/inbox/conversations/1/messages')).toHaveLength(0)
    w.unmount()
  })

  it('tin của Agent có nhãn riêng; nút bật/tắt Agent', async () => {
    const msgs = [...detail().messages, { id: 2, direction: 'out' as const, body: 'Dạ em chào anh', sender: null, created_at: '2026-12-23T10:01:00+07:00', by_agent: true }]
    const fn = mockFetch((u, i) => {
      if (/\/api\/inbox\/conversations\/\d+$/.test(u) && !i.method) return res(200, detail({ messages: msgs }))
      return handler([conv()])(u, i)
    })
    const w = await mountView()
    await w.find('[data-conv="1"]').trigger('click')
    await flushPromises()
    expect(w.text()).toContain('Agent · ')
    await btn(w, 'Agent bật').trigger('click')
    await flushPromises()
    expect(JSON.parse(String(calls(fn, 'PATCH', '/api/inbox/conversations/1')[0]![1]!.body))).toEqual({ agent_enabled: false })
    w.unmount()
  })

  it('phân trang: Xem thêm lấy trang cũ hơn theo mốc, làm mới định kỳ không mất trang đã tải', async () => {
    const at = (i: number) => new Date(Date.UTC(2026, 11, 23, 10, 0) - i * 60_000).toISOString()
    const page1 = Array.from({ length: 50 }, (_, i) => conv({ id: 100 - i, customer_name: `Khách ${i}`, last_message_at: at(i) }))
    const page2 = [conv({ id: 10, customer_name: 'Khách cũ nhất', last_message_at: at(60) })]
    const router = await testRouter('/crm/inbox')
    vi.useFakeTimers()
    const fn = mockFetch((u, i) => (u.includes('/api/inbox/conversations?') ? res(200, u.includes('before_id') ? page2 : page1) : handler([])(u, i)))
    const w = mount(CrmInboxView, { global: { plugins: [router] } })
    await vi.advanceTimersByTimeAsync(0)
    expect(w.findAll('[data-conv]')).toHaveLength(50)
    await btn(w as never, 'Xem thêm').trigger('click')
    await vi.advanceTimersByTimeAsync(0)
    const [[url]] = calls(fn, 'GET', 'before_id=51')
    expect(String(url)).toContain('limit=50')
    expect(String(url)).toContain('before_at=' + encodeURIComponent(at(49)))
    expect(w.findAll('[data-conv]')).toHaveLength(51)
    expect(w.findAll('button').some((b) => b.text().includes('Xem thêm'))).toBe(false)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(w.findAll('[data-conv]')).toHaveLength(51)
    expect(w.findAll('[data-conv]').at(-1)!.text()).toContain('Khách cũ nhất')
    w.unmount()
  })
})

describe('CrmInboxView ảnh', () => {
  it('hiện ảnh, sticker từ máy chủ Zalo, tệp thành thẻ tải về; link lạ vẫn là chữ', async () => {
    const img = 'https://photo-stal-17.zdn.vn/gr/jpg/a/b.jpg'
    const msgs = [
      { id: 1, direction: 'in' as const, body: `[Ảnh] ${img}\nanh xem giúp`, sender: null, created_at: '2026-12-23T10:00:00+07:00', by_agent: false },
      { id: 2, direction: 'in' as const, body: '[Ảnh] https://evil.test/x.jpg', sender: null, created_at: '2026-12-23T10:01:00+07:00', by_agent: false },
      { id: 3, direction: 'in' as const, body: '[Ảnh] https://zdn.vn.evil.test/x.jpg', sender: null, created_at: '2026-12-23T10:02:00+07:00', by_agent: false },
      { id: 4, direction: 'in' as const, body: '[Sticker] https://zalo-api.zadn.vn/api/emoticon/sticker/webpc?eid=1&size=130', sender: null, created_at: '2026-12-23T10:03:00+07:00', by_agent: false },
      { id: 5, direction: 'in' as const, body: '[Tệp] https://file-stal-7.dlfl.vn/gr/abc\nBáo giá Q4.xlsx', sender: null, created_at: '2026-12-23T10:04:00+07:00', by_agent: false },
      { id: 6, direction: 'in' as const, body: '[Sticker] https://evil.test/s.png', sender: null, created_at: '2026-12-23T10:05:00+07:00', by_agent: false },
    ]
    mockFetch((u, i) => (/\/api\/inbox\/conversations\/\d+$/.test(u) ? res(200, detail({ messages: msgs })) : handler([conv()])(u, i)))
    const w = await mountView('/crm/inbox?c=1')
    await w.find('[data-conv="1"]').trigger('click')
    await flushPromises()
    const imgs = w.findAll('img[alt="Ảnh trong tin nhắn"]')
    expect(imgs).toHaveLength(1)
    expect(imgs[0].attributes('src')).toBe(img)
    expect(imgs[0].element.closest('a')!.getAttribute('rel')).toBe('noopener noreferrer')
    expect(w.text()).toContain('anh xem giúp')
    expect(w.text()).toContain('[Ảnh] https://evil.test/x.jpg')
    expect(w.findAll('img[alt="Sticker"]').map((x) => x.attributes('src'))).toEqual(['https://zalo-api.zadn.vn/api/emoticon/sticker/webpc?eid=1&size=130'])
    expect(w.text()).toContain('[Sticker] https://evil.test/s.png')
    const file = w.find('a[data-file]')
    expect(file.attributes('href')).toBe('https://file-stal-7.dlfl.vn/gr/abc')
    expect(file.attributes('rel')).toBe('noopener noreferrer')
    expect(file.text()).toContain('Báo giá Q4.xlsx')
    expect(file.text()).toContain('Tệp · file-stal-7.dlfl.vn')
    expect(file.find('i.fa-file-excel').exists()).toBe(true)

    // Bấm ảnh mở khung xem trong trang; đóng được bằng nút và phím Esc
    await imgs[0].element.closest('a')!.click()
    await flushPromises()
    expect(document.querySelector('[data-viewer] img')!.getAttribute('src')).toBe(img)
    ;(document.querySelector('button[aria-label="Đóng ảnh"]') as HTMLButtonElement).click()
    await flushPromises()
    expect(document.querySelector('[data-viewer]')).toBeNull()
    await imgs[0].element.closest('a')!.click()
    await flushPromises()
    // Chỉ 1 ảnh: không có nút chuyển ảnh
    expect(document.querySelector('button[aria-label="Ảnh sau"]')).toBeNull()
    expect(document.querySelector('[data-counter]')).toBeNull()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(document.querySelector('[data-viewer]')).toBeNull()
    w.unmount()
  })

  it('xem ảnh: chuyển ảnh trước/sau bằng nút và phím mũi tên', async () => {
    const src = (n: number) => `https://photo-stal-17.zdn.vn/gr/jpg/${n}.jpg`
    const msgs = [1, 2, 3].map((n) => ({ id: n, direction: 'in' as const, body: `[Ảnh] ${src(n)}`, sender: null, created_at: `2026-12-23T10:0${n}:00+07:00`, by_agent: false }))
    mockFetch((u, i) => (/\/api\/inbox\/conversations\/\d+$/.test(u) ? res(200, detail({ messages: msgs })) : handler([conv()])(u, i)))
    const w = await mountView('/crm/inbox?c=1')
    await w.find('[data-conv="1"]').trigger('click')
    await flushPromises()
    const shown = () => document.querySelector('[data-viewer] img')!.getAttribute('src')
    const btn = (l: string) => document.querySelector(`button[aria-label="${l}"]`) as HTMLButtonElement | null
    w.findAll('img[alt="Ảnh trong tin nhắn"]')[1].element.closest('a')!.click()
    await flushPromises()
    expect(shown()).toBe(src(2))
    expect(document.querySelector('[data-counter]')!.textContent!.trim()).toBe('2 / 3')
    btn('Ảnh sau')!.click()
    await flushPromises()
    expect(shown()).toBe(src(3))
    expect(btn('Ảnh sau')).toBeNull()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft' }))
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft' }))
    await flushPromises()
    expect(shown()).toBe(src(1))
    expect(btn('Ảnh trước')).toBeNull()
    btn('Đóng ảnh')!.click()
    await flushPromises()
    w.unmount()
  })
})
