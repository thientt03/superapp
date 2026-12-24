// Hàm thuần của zalo-bridge: đổi tin zca-js sang sự kiện gửi backend, giãn nhịp gửi, lưu phiên.
import { chmod, mkdir, readFile, rename, writeFile } from 'node:fs/promises'
import { dirname } from 'node:path'

const LABELS = {
  'chat.photo': 'Ảnh',
  'chat.sticker': 'Sticker',
  'chat.gif': 'GIF',
  'chat.video.msg': 'Video',
  'chat.voice': 'Ghi âm',
  'share.file': 'Tệp',
  'chat.recommended': 'Liên kết',
  'chat.link': 'Liên kết',
  'chat.location.new': 'Vị trí',
}
const ID = /^[0-9A-Za-z_-]{1,64}$/

const IMAGE_URL = /^https:\/\/[^\s]+\.(?:zdn|zadn)\.vn\/|\.(?:jpe?g|png|gif|webp)(?:\?|$)/i
const STICKER = /^\[\^\d+,(\d+)\^\]$/
const str = (x) => (typeof x === 'string' ? x.trim() : '')

/**
 * Tin đính kèm thành 1 dòng "[Nhãn] link", chú thích (nếu có) ở các dòng sau.
 * Web nhận dạng dòng đầu "[Ảnh] https://…zdn.vn/…" để hiện ảnh.
 */
export function attachText(label, url, caption) {
  const head = `[${label}]${url ? ' ' + url : ''}`
  return caption && caption !== url ? `${head}\n${caption}` : head
}

/** Mã sticker của tin trực tiếp ({id, catId}) hoặc tin đồng bộ ("[^bộ,mã^]"); null nếu không phải sticker. */
export function stickerIdOf(msgType, content) {
  if (typeof content === 'string') return STICKER.exec(content.trim())?.[1] ?? null
  return msgType === 'chat.sticker' && content?.id ? String(content.id) : null
}

const stickerText = (id, stickers) => attachText('Sticker', stickers.get(id) ?? '', '')

/** Chữ hiển thị của một tin: văn bản giữ nguyên, ảnh/tệp thành "[Ảnh] link" + chú thích, sticker thành "[Sticker] link ảnh". */
export function textOf(data, stickers = new Map()) {
  const c = data?.content
  const sid = stickerIdOf(data?.msgType, c)
  if (sid) return stickerText(sid, stickers)
  if (typeof c === 'string') return c.trim()
  if (!c || typeof c !== 'object') return ''
  const url = str(c.href) || str(c.thumb)
  const caption = [str(c.title), str(c.description)].filter((x) => x && x !== url).join('\n')
  return attachText(LABELS[data.msgType] ?? 'Tin đặc biệt', url, caption)
}

/** Tin đồng bộ từ điện thoại: chữ ở content (có thể rỗng), ảnh/tệp nằm trong meta.attachs. */
export function syncedText(m, stickers = new Map()) {
  const content = str(m.content)
  const sid = stickerIdOf('', content)
  if (sid) return stickerText(sid, stickers)
  const att = (m.meta?.attachs ?? []).find((a) => str(a.href) || str(a.thumb))
  if (!att) {
    const parsed = parseContent(m.content)
    return typeof parsed === 'object' ? textOf({ msgType: '', content: parsed }) : content
  }
  const url = str(att.href) || str(att.thumb)
  const isImage = /photo|image/i.test(att.type ?? '') || IMAGE_URL.test(url)
  const caption = [content.startsWith('{') ? '' : content, str(att.title)].filter((x) => x && x !== url).join('\n')
  return attachText(isImage ? 'Ảnh' : 'Tệp', url, caption)
}

export const threadKey = (threadId, isGroup) => (isGroup ? 'g:' : 'u:') + threadId

/** Tin zca-js (UserMessage/GroupMessage) → sự kiện cho /api/bridge/zalo-personal/events; null nếu bỏ qua. */
export function toEvent(m, { history, names, selfName, stickers }) {
  const isGroup = m.type === 1
  const text = textOf(m.data, stickers).slice(0, 2000)
  const msgId = String(m.data?.msgId ?? '')
  const ts = Number(m.data?.ts)
  if (!text || !ID.test(String(m.threadId)) || !ID.test(msgId) || !(ts > 0)) return null
  const tail = String(m.threadId).slice(-4)
  const name = names.get(threadKey(m.threadId, isGroup)) || (isGroup ? `Nhóm Zalo …${tail}` : `Khách Zalo …${tail}`)
  const sender = m.isSelf ? selfName : isGroup ? m.data.dName : null
  return {
    thread_id: String(m.threadId),
    is_group: isGroup,
    thread_name: name.trim().slice(0, 200) || `Zalo …${tail}`,
    sender_name: sender ? String(sender).slice(0, 200) : null,
    is_self: Boolean(m.isSelf),
    history,
    text,
    msg_id: msgId,
    ts,
  }
}

/** Thời gian "đang soạn tin" trước khi gửi, như người gõ thật: theo độ dài, tối đa 4 giây. */
export const typingMs = (text, rand = Math.random) => Math.min(4000, 1200 + 35 * text.length) + Math.floor(rand() * 600)

/**
 * Gửi lần lượt từng tin (không gửi song song), cách nhau ít nhất minGapMs, tối đa perHour tin mỗi giờ.
 * Hàng chờ dài quá maxWaiting thì từ chối luôn để backend không phải chờ quá lâu.
 */
export class Pacer {
  constructor({ minGapMs = 4000, perHour = 60, maxWaiting = 5, now = Date.now, sleep = (ms) => new Promise((r) => setTimeout(r, ms)), rand = Math.random } = {}) {
    Object.assign(this, { minGapMs, perHour, maxWaiting, now, sleep, rand })
    this.tail = Promise.resolve()
    this.waiting = 0
    this.last = -Infinity
    this.sent = []
  }

  run(fn) {
    if (this.waiting >= this.maxWaiting) return Promise.reject(new Error('Đang gửi nhiều tin liên tiếp, thử lại sau ít phút'))
    this.waiting++
    const job = this.tail.then(async () => {
      try {
        const t = this.now()
        this.sent = this.sent.filter((x) => t - x < 3_600_000)
        if (this.sent.length >= this.perHour) throw new Error(`Đã gửi ${this.perHour} tin trong 1 giờ qua, tạm dừng để giữ an toàn cho số Zalo`)
        const gap = this.last + this.minGapMs - t
        if (gap > 0) await this.sleep(gap + Math.floor(this.rand() * 1000))
        this.sent.push(this.now())
        return await fn()
      } finally {
        this.last = this.now()
        this.waiting--
      }
    })
    this.tail = job.catch(() => {})
    return job
  }
}

/** Phiên đăng nhập chỉ nằm trên máy chạy bridge, quyền 600. Ghi qua file tạm để mất điện không làm hỏng file. */
export async function loadSession(file) {
  try {
    const s = JSON.parse(await readFile(file, 'utf8'))
    return s?.imei && s?.userAgent && Array.isArray(s?.cookie) ? s : null
  } catch {
    return null
  }
}

export async function saveSession(file, { imei, userAgent, cookie }) {
  await mkdir(dirname(file), { recursive: true, mode: 0o700 })
  const tmp = file + '.tmp'
  await writeFile(tmp, JSON.stringify({ imei, userAgent, cookie, savedAt: new Date().toISOString() }), { mode: 0o600 })
  await chmod(tmp, 0o600)
  await rename(tmp, file)
}

/** So sánh id tin Zalo (chuỗi số lớn hơn Number an toàn). */
export const olderId = (a, b) => (BigInt(a) < BigInt(b) ? a : b)

function parseContent(s) {
  try {
    const v = JSON.parse(s)
    return v && typeof v === 'object' ? v : s
  } catch {
    return s
  }
}

/** Hội thoại đồng bộ từ điện thoại (api.syncMessages) → sự kiện tin cũ. Tên người gửi tra trong names với khoá "s:<uid>". */
export function syncedToEvents(conv, { ownId, names, selfName, stickers = new Map() }) {
  if (!conv.threadId) return []
  return conv.messages
    .map((m) =>
      toEvent(
        {
          type: conv.type,
          threadId: conv.threadId,
          isSelf: m.uidFrom === ownId,
          data: { msgId: m.msgId !== '0' ? m.msgId : 'c' + m.cliMsgId, ts: m.ts, content: syncedText(m, stickers), msgType: '', dName: names.get('s:' + m.uidFrom) },
        },
        { history: true, names, selfName },
      ),
    )
    .filter(Boolean)
}

/** Tên thiết bị hiện trên điện thoại khi xin đồng bộ: khớp với userAgent đã đăng nhập, như Zalo Web thật. */
export function deviceNameOf(ua = '') {
  const browser = /Edg\//.test(ua) ? 'Edge' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome' : /Safari\//.test(ua) ? 'Safari' : 'Chrome'
  const os = /Windows/.test(ua) ? 'Windows' : /Mac OS X|Macintosh/.test(ua) ? 'Mac OS' : /Linux/.test(ua) ? 'Linux' : 'Windows'
  return `${browser} - ${os}`
}
