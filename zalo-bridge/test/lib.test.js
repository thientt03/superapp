import assert from 'node:assert/strict'
import { mkdtemp, stat } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { Pacer, loadSession, olderId, saveSession, textOf, toEvent, typingMs } from '../src/lib.js'

test('textOf: chữ giữ nguyên, tệp/ảnh thành nhãn', () => {
  assert.equal(textOf({ content: '  Chào shop ' }), 'Chào shop')
  assert.equal(textOf({ msgType: 'chat.photo', content: { title: '', href: 'https://f/a.jpg' } }), '[Ảnh] https://f/a.jpg')
  assert.equal(textOf({ msgType: 'chat.lạ', content: {} }), '[Tin đặc biệt]')
  assert.equal(textOf({ content: null }), '')
})

test('toEvent: 1-1, nhóm, tin của chính số công ty, bỏ tin hỏng', () => {
  const names = new Map([['u:123', 'Anh Hoàng'], ['g:456', 'Nhóm A']])
  const opt = { history: false, names, selfName: 'NgayDem' }
  const u = toEvent({ type: 0, threadId: '123', isSelf: false, data: { content: 'Hi', msgId: '9', ts: '1700000000000', dName: 'Hoàng' } }, opt)
  assert.deepEqual(u, { thread_id: '123', is_group: false, thread_name: 'Anh Hoàng', sender_name: null, is_self: false, history: false, text: 'Hi', msg_id: '9', ts: 1700000000000 })
  const g = toEvent({ type: 1, threadId: '456', isSelf: false, data: { content: 'Ok', msgId: '10', ts: '1', dName: 'Chú Tư' } }, opt)
  assert.equal(g.sender_name, 'Chú Tư')
  assert.equal(g.is_group, true)
  const self = toEvent({ type: 0, threadId: '777', isSelf: true, data: { content: 'Dạ', msgId: '11', ts: '1' } }, { ...opt, history: true })
  assert.equal(self.sender_name, 'NgayDem')
  assert.equal(self.thread_name, 'Khách Zalo …777')
  assert.equal(self.history, true)
  assert.equal(toEvent({ type: 0, threadId: '1', data: { content: '', msgId: '1', ts: '1' } }, opt), null)
  assert.equal(toEvent({ type: 0, threadId: '../x', data: { content: 'a', msgId: '1', ts: '1' } }, opt), null)
})

test('typingMs có trần 4,6 giây', () => {
  assert.equal(typingMs('abc', () => 0), 1305)
  assert.equal(typingMs('x'.repeat(500), () => 0.999), 4599)
})

test('Pacer: gửi lần lượt, giãn cách, giới hạn theo giờ và độ dài hàng chờ', async () => {
  let t = 0
  const slept = []
  const p = new Pacer({ minGapMs: 4000, perHour: 3, maxWaiting: 3, now: () => t, sleep: async (ms) => { slept.push(ms); t += ms }, rand: () => 0 })
  const order = []
  const jobs = [1, 2, 3].map((i) => p.run(async () => order.push(i)))
  await assert.rejects(p.run(async () => 0), /nhiều tin/)
  await Promise.all(jobs)
  assert.deepEqual(order, [1, 2, 3])
  assert.deepEqual(slept, [4000, 4000])
  await assert.rejects(p.run(async () => 0), /3 tin trong 1 giờ/)
  t += 3_600_000
  assert.equal(await p.run(async () => 'ok'), 'ok')
})

test('lưu và đọc lại đúng phiên, file chỉ chủ đọc được', async () => {
  const f = join(await mkdtemp(join(tmpdir(), 'zb-')), 'zalo', 'session.json')
  assert.equal(await loadSession(f), null)
  await saveSession(f, { imei: 'i', userAgent: 'ua', cookie: [{ key: 'a' }] })
  const s = await loadSession(f)
  assert.deepEqual([s.imei, s.userAgent, s.cookie], ['i', 'ua', [{ key: 'a' }]])
  assert.equal((await stat(f)).mode & 0o777, 0o600)
})

test('olderId so sánh id lớn', () => {
  assert.equal(olderId('9007199254740993', '9007199254740995'), '9007199254740993')
})

test('syncedToEvents: tin đồng bộ từ điện thoại thành tin cũ, nhận ra tin của số công ty', async () => {
  const { syncedToEvents } = await import('../src/lib.js')
  const names = new Map([['g:55', 'Nhóm A'], ['s:7', 'Chú Tư']])
  const conv = {
    threadId: '55',
    type: 1,
    messages: [
      { msgId: '100', cliMsgId: '1', uidFrom: '7', ts: 1000, content: 'Mai giao nhé' },
      { msgId: '0', cliMsgId: '2', uidFrom: 'me', ts: 2000, content: '{"title":"bao-gia.pdf","href":"https://f"}' },
    ],
  }
  const [a, b] = syncedToEvents(conv, { ownId: 'me', names, selfName: 'NgayDem' })
  assert.deepEqual([a.thread_name, a.sender_name, a.is_self, a.history, a.text], ['Nhóm A', 'Chú Tư', false, true, 'Mai giao nhé'])
  assert.deepEqual([b.msg_id, b.is_self, b.sender_name, b.text], ['c2', true, 'NgayDem', '[Tin đặc biệt] https://f\nbao-gia.pdf'])
  assert.deepEqual(syncedToEvents({ threadId: null, type: 0, messages: [conv.messages[0]] }, { ownId: 'me', names, selfName: '' }), [])
})

test('deviceNameOf khớp userAgent', async () => {
  const { deviceNameOf } = await import('../src/lib.js')
  assert.equal(deviceNameOf('Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0'), 'Firefox - Windows')
  assert.equal(deviceNameOf('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0 Safari/537.36'), 'Chrome - Mac OS')
})

test('ảnh giữ link kể cả khi có chú thích; ảnh đồng bộ lấy link trong đính kèm; mã sticker thành [Sticker]', async () => {
  const { textOf, syncedText } = await import('../src/lib.js')
  const img = 'https://photo-stal-17.zdn.vn/gr/jpg/a/b.jpg'
  assert.equal(textOf({ msgType: 'chat.photo', content: { title: 'anh xem giúp em', href: img, thumb: 'x' } }), `[Ảnh] ${img}\nanh xem giúp em`)
  assert.equal(textOf({ content: '[^12740,99859^]' }), '[Sticker]')
  assert.equal(syncedText({ content: '', meta: { attachs: [{ href: img }] } }), `[Ảnh] ${img}`)
  assert.equal(syncedText({ content: 'duyệt giúp e', meta: { attachs: [{ type: 'photo', thumb: 'https://x.test/t' }] } }), '[Ảnh] https://x.test/t\nduyệt giúp e')
  assert.equal(syncedText({ content: '', meta: { attachs: [{ title: 'hd.pdf', href: 'https://f.test/hd.pdf' }] } }), '[Tệp] https://f.test/hd.pdf\nhd.pdf')
  assert.equal(syncedText({ content: '[^10302,21455^]' }), '[Sticker]')
  assert.equal(syncedText({ content: 'chào' }), 'chào')
})

test('sticker: tin trực tiếp và tin đồng bộ thành "[Sticker] link ảnh" khi đã tra được', async () => {
  const { textOf, syncedText, stickerIdOf } = await import('../src/lib.js')
  const map = new Map([['99859', 'https://zalo-api.zadn.vn/api/emoticon/sticker/webpc?eid=99859']])
  assert.equal(stickerIdOf('chat.sticker', { id: 99859, catId: 12740 }), '99859')
  assert.equal(stickerIdOf('', '[^12740,99859^]'), '99859')
  assert.equal(stickerIdOf('webchat', 'chào'), null)
  assert.equal(textOf({ msgType: 'chat.sticker', content: { id: 99859, catId: 12740 } }, map), '[Sticker] ' + map.get('99859'))
  assert.equal(syncedText({ content: '[^12740,99859^]' }, map), '[Sticker] ' + map.get('99859'))
  assert.equal(syncedText({ content: '[^1,2^]' }, map), '[Sticker]')
})
