// zalo-bridge: giữ phiên Zalo cá nhân (số chung công ty) bằng zca-js, đẩy tin về ERP, gửi tin ERP nhờ.
//
// Quy tắc fingerprint (để Zalo thấy đây là MỘT trình duyệt Zalo Web bình thường, không phải bot):
// - imei + userAgent lấy đúng từ lần quét QR, lưu lại và dùng mãi; chỉ cookie được cập nhật khi Zalo làm mới.
// - Không tự sinh/xoay vòng thiết bị. Phiên hỏng hoặc bị đá (mở Zalo Web/PC chỗ khác) thì dừng hẳn, chờ người quét QR lại.
// - Một số chỉ một kết nối. Gửi lần lượt, có "đang soạn tin", giãn cách và trần số tin mỗi giờ (Pacer).
// - Tên khách/nhóm lấy theo lô và có cache, không gọi API dồn dập.
import { timingSafeEqual } from 'node:crypto'
import http from 'node:http'
import { unlink } from 'node:fs/promises'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { LoginQRCallbackEventType as QR, SyncDeviceStatus, ThreadType, Zalo } from 'zca-js'
import { Pacer, deviceNameOf, loadSession, olderId, saveSession, stickerIdOf, syncedToEvents, threadKey, toEvent, typingMs } from './lib.js'

const env = process.env
const cfg = {
  host: env.BRIDGE_HOST || '127.0.0.1',
  port: Number(env.BRIDGE_PORT || 8790),
  secret: env.ZALO_BRIDGE_SECRET || '',
  backend: (env.BACKEND_URL || 'http://127.0.0.1:8000').replace(/\/$/, ''),
  sessionFile: env.ZALO_SESSION_FILE || join(homedir(), '.superapp', 'zalo', 'session.json'),
  historyPages: Number(env.ZALO_HISTORY_PAGES || 20),
}
if (cfg.secret.length < 16) {
  console.error('Cần ZALO_BRIDGE_SECRET dài ít nhất 16 ký tự (giống giá trị trong backend/.env)')
  process.exit(1)
}

const OPTS = { selfListen: true, checkUpdate: false, logging: false }
// sync: lần đồng bộ tin cũ từ điện thoại gần nhất
const st = { state: 'logged_out', account_name: null, qr: null, error: null, sync: null }
const names = new Map()
const stickers = new Map() // mã sticker -> link ảnh
const sentIds = new Set()
const pacer = new Pacer({ minGapMs: Number(env.ZALO_MIN_GAP_MS || 4000), perHour: Number(env.ZALO_MAX_PER_HOUR || 60) })
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const log = (...a) => console.log(new Date().toISOString(), ...a)
let api = null
let session = null // { imei, userAgent }: cố định từ lần quét QR
let qrRunning = false
// "My Documents" (Cloud của tôi): chat với chính mình, hay chứa mật khẩu/khoá; không bao giờ đưa về ERP
let selfThreads = new Set()

function setState(state, error = null) {
  Object.assign(st, { state, error })
  if (state !== 'qr') st.qr = null
  log('trạng thái:', state, error ?? '')
}

// ---------- Phiên đăng nhập ----------

async function persistCookies() {
  if (!api || !session) return
  try {
    await saveSession(cfg.sessionFile, { ...session, cookie: api.getCookie().toJSON().cookies })
  } catch (e) {
    log('không lưu được cookie:', e.message)
  }
}

function stop() {
  try {
    api?.listener.stop()
  } catch {}
  api = null
}

async function connectSaved() {
  const s = await loadSession(cfg.sessionFile)
  if (!s) return setState('logged_out')
  setState('connecting')
  try {
    api = await new Zalo(OPTS).login({ imei: s.imei, userAgent: s.userAgent, cookie: s.cookie })
  } catch (e) {
    // Không thử lại liên tục: đăng nhập hỏng lặp lại là dấu hiệu bot rõ nhất
    return setState('logged_out', 'Phiên đăng nhập đã hết hiệu lực, cần quét QR lại: ' + e.message)
  }
  session = { imei: s.imei, userAgent: s.userAgent }
  await afterLogin()
}

function loginQR() {
  if (qrRunning) return
  stop()
  qrRunning = true
  setState('qr')
  let creds = null
  new Zalo(OPTS)
    .loginQR({ userAgent: env.ZALO_USER_AGENT || undefined }, (ev) => {
      if (ev.type === QR.QRCodeGenerated) st.qr = 'data:image/png;base64,' + ev.data.image
      else if (ev.type === QR.QRCodeScanned) st.account_name = ev.data.display_name
      else if (ev.type === QR.QRCodeExpired) {
        setState('logged_out', 'Mã QR đã hết hạn, bấm Kết nối để lấy mã mới')
        ev.actions.abort()
      } else if (ev.type === QR.QRCodeDeclined) {
        setState('logged_out', 'Đăng nhập bị từ chối trên điện thoại')
        ev.actions.abort()
      } else if (ev.type === QR.GotLoginInfo) creds = ev.data
    })
    .then(async (a) => {
      if (!a || !creds) throw new Error('Không nhận được thông tin đăng nhập')
      api = a
      session = { imei: creds.imei, userAgent: creds.userAgent }
      await persistCookies()
      await afterLogin()
    })
    .catch((e) => st.state === 'qr' && setState('logged_out', 'Đăng nhập QR không thành công: ' + e.message))
    .finally(() => (qrRunning = false))
}

async function afterLogin() {
  const ctx = api.getContext()
  selfThreads = new Set([api.getOwnId(), ctx.loginInfo?.send2me_id].filter(Boolean).map(String))
  log('bỏ qua hội thoại với chính mình:', [...selfThreads].join(', '))
  try {
    const me = await api.fetchAccountInfo()
    st.account_name = me?.profile?.displayName || me?.profile?.zaloName || st.account_name
  } catch {}
  const l = api.listener
  let firstConnect = true
  l.on('connected', () => {
    setState('connected')
    if (firstConnect) {
      firstConnect = false
      syncHistory().catch((e) => log('kéo tin cũ lỗi:', e.message))
    }
  })
  l.on('message', (m) => onMessage(m).catch((e) => log('xử lý tin lỗi:', e.message)))
  l.on('error', (e) => log('listener lỗi:', e?.message ?? e))
  l.on('closed', (code) => {
    api = null
    if (code === 3000 || code === 3003) setState('kicked', 'Số Zalo vừa đăng nhập Zalo Web/PC ở nơi khác nên phiên này bị ngắt. Bấm Kết nối để quét QR lại.')
    else setState('logged_out', `Mất kết nối với Zalo (mã ${code}). Bấm Kết nối để đăng nhập lại.`)
  })
  l.start({ retryOnClose: true }) // tự nối lại khi rớt mạng như Zalo Web; bị đá thì không
}

// ---------- Tin đến ----------

/** Tra tên người dùng (khoá "u:" và "s:") và tên nhóm ("g:") còn thiếu, theo lô 50, nghỉ giữa các lô. */
async function lookupNames(users, groups) {
  users = [...users].filter((id) => !names.has('s:' + id))
  groups = [...groups].filter((id) => !names.has(threadKey(id, true)))
  for (let i = 0; i < users.length && api; i += 50) {
    const ids = users.slice(i, i + 50)
    try {
      const r = await api.getUserInfo(ids)
      for (const id of ids) {
        const p = r.changed_profiles?.[id] ?? r.changed_profiles?.[id + '_0']
        const n = p?.displayName || p?.zaloName
        if (n) names.set(threadKey(id, false), n).set('s:' + id, n)
      }
    } catch (e) {
      log('không lấy được tên khách:', e.message)
    }
    if (i + 50 < users.length) await sleep(1000)
  }
  for (let i = 0; i < groups.length && api; i += 50) {
    const ids = groups.slice(i, i + 50)
    try {
      const r = await api.getGroupInfo(ids)
      for (const id of ids) if (r.gridInfoMap?.[id]?.name) names.set(threadKey(id, true), r.gridInfoMap[id].name)
    } catch (e) {
      log('không lấy được tên nhóm:', e.message)
    }
    if (i + 50 < groups.length) await sleep(1000)
  }
}

async function resolveNames(msgs) {
  const users = new Set()
  const groups = new Set()
  for (const m of msgs) {
    const isGroup = m.type === ThreadType.Group
    const k = threadKey(m.threadId, isGroup)
    if (!isGroup && !m.isSelf && m.data.dName && !names.has(k)) names.set(k, m.data.dName)
    if (!names.has(k)) (isGroup ? groups : users).add(String(m.threadId))
  }
  await lookupNames(users, groups)
}

/** Link ảnh sticker còn thiếu: zca-js gửi 1 yêu cầu/sticker nên tra từng lô 5, nghỉ giữa các lô, nhớ lại kết quả. */
async function resolveStickers(ids) {
  const todo = [...new Set(ids.filter(Boolean))].filter((id) => !stickers.has(id))
  for (let i = 0; i < todo.length && api; i += 5) {
    const batch = todo.slice(i, i + 5)
    try {
      for (const d of await api.getStickersDetail(batch.map(Number))) {
        const url = d?.stickerWebpUrl || d?.stickerUrl
        if (url) stickers.set(String(d.id), url)
      }
    } catch (e) {
      log('không lấy được sticker:', e.message)
    }
    batch.forEach((id) => stickers.has(id) || stickers.set(id, '')) // không tra lại mãi sticker lỗi
    if (i + 5 < todo.length) await sleep(800 + Math.random() * 700)
  }
}

// ---------- Đồng bộ tin cũ từ điện thoại (như nút "Đồng bộ tin nhắn" của Zalo Web) ----------
// Tin 1-1 không lưu trên máy chủ Zalo: chỉ điện thoại có. Điện thoại phải đang online và người dùng bấm đồng ý.

const DEVICE = { [SyncDeviceStatus.WaitingConfirm]: 'waiting_confirm', [SyncDeviceStatus.Confirmed]: 'running', [SyncDeviceStatus.BypassConfirmed]: 'running' }

async function syncFromPhone(days) {
  st.sync = { status: 'requesting', days, conversations: 0, messages: 0, error: null }
  try {
    const res = await api.syncMessages({
      from: Date.now() - days * 86_400_000,
      deviceName: deviceNameOf(session?.userAgent),
      onProgress: (p) => {
        if (p.type === 'device_status' && DEVICE[p.status]) st.sync.status = DEVICE[p.status]
        if (p.type === 'conversations') Object.assign(st.sync, { status: 'running', conversations: p.total })
        if (p.type === 'messages') st.sync.messages = p.messages
      },
    })
    const ownId = api.getOwnId()
    const users = new Set()
    const groups = new Set()
    for (const c of res.conversations) {
      if (!c.threadId) continue
      if (c.type === ThreadType.Group) {
        groups.add(c.threadId)
        c.messages.forEach((m) => m.uidFrom && m.uidFrom !== ownId && users.add(m.uidFrom))
      } else users.add(c.threadId)
    }
    await lookupNames(users, groups)
    await resolveStickers(res.conversations.flatMap((c) => c.messages.map((m) => stickerIdOf('', m.content))))
    let n = 0
    for (const c of res.conversations)
      for (const ev of syncedToEvents(c, { ownId, names, selfName: st.account_name, stickers })) {
        push(ev)
        n++
      }
    const unknown = res.conversations.filter((c) => !c.threadId).length
    const notes = [res.errors.length && `${res.errors.length} hội thoại điện thoại không gửi được`, unknown && `${unknown} hội thoại Zalo không trả được mã người/nhóm nên bỏ qua`]
    st.sync = { status: 'done', days, conversations: res.conversations.length - unknown, messages: n, error: notes.filter(Boolean).join('; ') || null }
    log('đồng bộ từ điện thoại xong:', res.conversations.length, 'hội thoại,', n, 'tin')
  } catch (e) {
    st.sync = { ...st.sync, status: 'error', error: 'Đồng bộ không thành công: ' + e.message }
    log(st.sync.error)
  }
}

async function onMessage(m) {
  await resolveNames([m])
  await resolveStickers([stickerIdOf(m.data?.msgType, m.data?.content)])
  const ev = toEvent(m, { history: false, names, selfName: st.account_name, stickers })
  if (!ev) return
  if (!ev.is_self) return push(ev)
  // Tin của chính số công ty: có thể là tin ERP vừa gửi vọng lại. Chờ sendMessage trả id rồi mới xét.
  setTimeout(() => sentIds.has(ev.msg_id) || push(ev), 5000)
}

function requestOld(type, lastId) {
  return new Promise((resolve) => {
    const done = (msgs, t) => {
      if (t !== type) return
      clearTimeout(timer)
      api?.listener.off('old_messages', done)
      resolve(msgs)
    }
    const timer = setTimeout(() => done([], type), 15000)
    api.listener.on('old_messages', done)
    api.listener.requestOldMessages(type, lastId)
  })
}

async function syncHistory() {
  for (const type of [ThreadType.User, ThreadType.Group]) {
    let lastId = null
    const seen = new Set()
    for (let page = 0; page < cfg.historyPages && api; page++) {
      const msgs = (await requestOld(type, lastId)).filter((m) => !seen.has(String(m.data.msgId)))
      if (!msgs.length) break
      msgs.forEach((m) => seen.add(String(m.data.msgId)))
      await resolveNames(msgs)
      await resolveStickers(msgs.map((m) => stickerIdOf(m.data?.msgType, m.data?.content)))
      for (const m of msgs) {
        const ev = toEvent(m, { history: true, names, selfName: st.account_name, stickers })
        if (ev) push(ev)
      }
      lastId = msgs.map((m) => String(m.data.msgId)).reduce(olderId)
      await sleep(2000 + Math.random() * 2000) // như người cuộn lên xem tin cũ
    }
  }
  log('lấy tin còn chờ trên máy chủ xong')
}

// ---------- Đẩy tin về ERP (có hàng chờ, ERP tắt thì giữ lại gửi sau) ----------

const outbox = []
let flushing = false

function push(ev) {
  if (!ev.is_group && selfThreads.has(ev.thread_id)) return
  outbox.push(ev)
  if (outbox.length > 20000) outbox.splice(0, outbox.length - 20000)
  flush()
}

async function post(events) {
  const r = await fetch(cfg.backend + '/api/bridge/zalo-personal/events', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Bridge-Secret': cfg.secret },
    body: JSON.stringify({ events }),
  })
  return r.status
}

async function flush() {
  if (flushing) return
  flushing = true
  try {
    while (outbox.length) {
      const batch = outbox.slice(0, 200)
      let code
      try {
        code = await post(batch)
      } catch (e) {
        code = 0
      }
      if (code === 422) {
        // Có tin ERP không nhận: gửi lẻ từng tin, bỏ tin hỏng thay vì kẹt cả hàng chờ
        for (const ev of batch) if ((await post([ev]).catch(() => 0)) === 422) log('ERP từ chối tin', ev.msg_id)
      } else if (code !== 200) {
        log('chưa đẩy được tin về ERP (mã', code, '), thử lại sau 10 giây')
        setTimeout(flush, 10000)
        return
      }
      outbox.splice(0, batch.length)
    }
  } finally {
    flushing = false
  }
}

// ---------- Gửi tin ERP nhờ ----------

async function send({ thread_id, is_group, text }) {
  if (!api || st.state !== 'connected') throw Object.assign(new Error('Zalo cá nhân chưa kết nối'), { code: 409 })
  const type = is_group ? ThreadType.Group : ThreadType.User
  return pacer.run(async () => {
    try {
      await api.sendTypingEvent(thread_id, type)
    } catch {}
    await sleep(typingMs(text))
    const r = await api.sendMessage(text, thread_id, type)
    const id = String(r?.message?.msgId ?? '')
    if (id) {
      sentIds.add(id)
      if (sentIds.size > 5000) sentIds.delete(sentIds.values().next().value)
    }
    return id
  })
}

// ---------- HTTP cho ERP (chỉ nghe 127.0.0.1, có mã bí mật) ----------

function authed(req) {
  const a = Buffer.from(String(req.headers['x-bridge-secret'] ?? ''))
  const b = Buffer.from(cfg.secret)
  return a.length === b.length && timingSafeEqual(a, b)
}

async function body(req) {
  let raw = ''
  for await (const chunk of req) {
    raw += chunk
    if (raw.length > 65536) throw Object.assign(new Error('Dữ liệu quá lớn'), { code: 413 })
  }
  return JSON.parse(raw || '{}')
}

const routes = {
  'GET /status': async () => st,
  'POST /login': async () => (loginQR(), {}),
  'POST /logout': async () => {
    stop()
    session = null
    await unlink(cfg.sessionFile).catch(() => {})
    st.account_name = null
    setState('logged_out')
    return {}
  },
  'POST /sync-history': async (req) => {
    if (!api || st.state !== 'connected') throw Object.assign(new Error('Zalo cá nhân chưa kết nối'), { code: 409 })
    if (['requesting', 'waiting_confirm', 'running'].includes(st.sync?.status)) throw Object.assign(new Error('Đang đồng bộ, chờ lần này xong'), { code: 409 })
    const days = Number((await body(req)).days)
    if (!Number.isInteger(days) || days < 1 || days > 365) throw Object.assign(new Error('Số ngày đồng bộ phải từ 1 đến 365'), { code: 422 })
    syncFromPhone(days)
    return {}
  },
  'POST /send': async (req) => {
    const b = await body(req)
    if (!/^[0-9A-Za-z_-]{1,64}$/.test(String(b.thread_id)) || typeof b.text !== 'string' || !b.text.trim() || b.text.length > 2000)
      throw Object.assign(new Error('Yêu cầu gửi không hợp lệ'), { code: 422 })
    return { msg_id: await send({ thread_id: String(b.thread_id), is_group: Boolean(b.is_group), text: b.text }) }
  },
}

http
  .createServer(async (req, res) => {
    const reply = (code, data) => {
      res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8' })
      res.end(JSON.stringify(data))
    }
    if (!authed(req)) return reply(401, { error: 'Sai mã bí mật' })
    const route = routes[`${req.method} ${req.url}`]
    if (!route) return reply(404, { error: 'Không có đường dẫn này' })
    try {
      reply(200, await route(req))
    } catch (e) {
      reply(e.code >= 400 && e.code < 600 ? e.code : 502, { error: e instanceof SyntaxError ? 'JSON không hợp lệ' : e.message })
    }
  })
  .listen(cfg.port, cfg.host, () => log(`zalo-bridge nghe tại http://${cfg.host}:${cfg.port}`))

setInterval(persistCookies, 30 * 60 * 1000) // Zalo làm mới cookie: lưu lại, giữ nguyên imei/userAgent
for (const sig of ['SIGINT', 'SIGTERM'])
  process.on(sig, async () => {
    await persistCookies()
    process.exit(0)
  })

connectSaved()
