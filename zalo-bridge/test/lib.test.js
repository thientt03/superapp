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
