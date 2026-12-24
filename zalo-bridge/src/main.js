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
import { LoginQRCallbackEventType as QR, ThreadType, Zalo } from 'zca-js'
import { Pacer, loadSession, olderId, saveSession, threadKey, toEvent, typingMs } from './lib.js'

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
const st = { state: 'logged_out', account_name: null, qr: null, error: null }
const names = new Map()
const sentIds = new Set()
const pacer = new Pacer({ minGapMs: Number(env.ZALO_MIN_GAP_MS || 4000), perHour: Number(env.ZALO_MAX_PER_HOUR || 60) })
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const log = (...a) => console.log(new Date().toISOString(), ...a)
let api = null
let session = null // { imei, userAgent }: cố định từ lần quét QR
let qrRunning = false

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

async function resolveNames(msgs) {
  const users = new Set()
  const groups = new Set()
  for (const m of msgs) {
    const isGroup = m.type === ThreadType.Group
    const k = threadKey(m.threadId, isGroup)
    if (!isGroup && !m.isSelf && m.data.dName && !names.has(k)) names.set(k, m.data.dName)
    if (!names.has(k)) (isGroup ? groups : users).add(String(m.threadId))
  }
  if (users.size) {
    try {
      const r = await api.getUserInfo([...users])
      for (const id of users) {
        const p = r.changed_profiles?.[id] ?? r.changed_profiles?.[id + '_0']
        if (p) names.set(threadKey(id, false), p.displayName || p.zaloName)
      }
    } catch (e) {
      log('không lấy được tên khách:', e.message)
    }
  }
  if (groups.size) {
    try {
      const r = await api.getGroupInfo([...groups])
      for (const id of groups) if (r.gridInfoMap?.[id]?.name) names.set(threadKey(id, true), r.gridInfoMap[id].name)
    } catch (e) {
      log('không lấy được tên nhóm:', e.message)
    }
  }
}

async function onMessage(m) {
  await resolveNames([m])
  const ev = toEvent(m, { history: false, names, selfName: st.account_name })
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
      for (const m of msgs) {
        const ev = toEvent(m, { history: true, names, selfName: st.account_name })
        if (ev) push(ev)
      }
      lastId = msgs.map((m) => String(m.data.msgId)).reduce(olderId)
      await sleep(2000 + Math.random() * 2000) // như người cuộn lên xem tin cũ
    }
  }
  log('kéo tin cũ xong')
}

// ---------- Đẩy tin về ERP (có hàng chờ, ERP tắt thì giữ lại gửi sau) ----------

const outbox = []
let flushing = false

function push(ev) {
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
  'POST /sync-history': async () => {
    if (!api) throw Object.assign(new Error('Zalo cá nhân chưa kết nối'), { code: 409 })
    syncHistory().catch((e) => log('kéo tin cũ lỗi:', e.message))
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
