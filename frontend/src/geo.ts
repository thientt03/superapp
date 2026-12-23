// Lấy toạ độ từ "21.02, 105.76" hoặc link Google Maps dạng dài.
// Ưu tiên !3d..!4d (vị trí ghim) rồi q=/ll= rồi @ (tâm khung nhìn), cuối cùng là cặp số thường.
// shortcut: link rút gọn maps.app.goo.gl không đọc được ở trình duyệt (cần theo redirect); làm qua backend nếu người dùng hay dán loại này.
const N = '(-?\\d{1,3}(?:\\.\\d+)?)'
const PATTERNS = [
  new RegExp(`!3d${N}!4d${N}`),
  new RegExp(`[?&](?:q|query|ll|center)=${N},\\s*${N}`),
  new RegExp(`@${N},${N}`),
  new RegExp(`${N}\\s*,\\s*${N}`),
]

export function parseCoords(text: string): { lat: string; lng: string } | null {
  const t = decodeURIComponent(text.replace(/%(?![0-9a-f]{2})/gi, '%25')).trim()
  for (const re of PATTERNS) {
    const m = re.exec(t)
    if (m && Math.abs(Number(m[1])) <= 90 && Math.abs(Number(m[2])) <= 180) return { lat: m[1], lng: m[2] }
  }
  return null
}

export const isShortMapsLink = (text: string) => /maps\.app\.goo\.gl|goo\.gl\/maps/.test(text)

// Tên địa điểm trong link dạng /maps/place/<tên>/..., để tự điền Tên điểm.
export function placeName(url: string): string {
  const m = /\/maps\/place\/([^/@?]+)/.exec(url)
  if (!m) return ''
  try {
    return decodeURIComponent(m[1].replace(/\+/g, ' ')).trim()
  } catch {
    return ''
  }
}
