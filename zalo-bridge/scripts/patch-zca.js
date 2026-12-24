// Vá zca-js 2.4.0: bản libzproto mới trên Zalo Web (12/2026) cần thêm import wasm-bindgen __wbindgen_error_new,
// zca-js chưa có nên "Đồng bộ tin cũ từ điện thoại" báo không tương thích. Định nghĩa lấy đúng như worker của Zalo Web:
// tạo Error từ chuỗi trong bộ nhớ wasm. Chạy tự động sau npm install; zca-js đã có sẵn thì bỏ qua.
// shortcut: vá tay trong node_modules, bỏ file này khi zca-js ra bản hỗ trợ __wbindgen_error_new.
import { readFileSync, writeFileSync } from 'node:fs'

const ANCHOR = '        __wbindgen_string_new: (ptr, len) => addHeapObject(getString(ptr, len)),\n'
const ADD = '        __wbindgen_error_new: (ptr, len) => addHeapObject(new Error(getString(ptr, len))),\n'
for (const f of ['node_modules/zca-js/dist/sync/zproto.js', 'node_modules/zca-js/dist/cjs/sync/zproto.cjs']) {
  const s = readFileSync(f, 'utf8')
  if (s.includes('__wbindgen_error_new')) continue
  if (!s.includes(ANCHOR)) throw new Error(`patch-zca: không tìm thấy chỗ vá trong ${f}, kiểm tra lại phiên bản zca-js`)
  writeFileSync(f, s.replace(ANCHOR, ANCHOR + ADD))
  console.log('patch-zca: đã thêm __wbindgen_error_new vào', f)
}
