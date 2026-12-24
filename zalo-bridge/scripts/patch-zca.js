// Vá zca-js 2.4.0 cho bản libzproto mới trên Zalo Web (12/2026), dùng cho "Đồng bộ tin cũ từ điện thoại":
// 1. Thêm import wasm-bindgen __wbindgen_error_new (định nghĩa y như worker của Zalo Web).
// 2. Bản mới đổi số thứ tự export: malloc export_2 -> export_1, free export_1 -> export_3, realloc export_3 -> export_2.
//    Không cố định số: chọn theo số tham số (malloc 2, free 3), chạy được cả bản cũ và mới.
// 3. zprotoSync2DecryptMetadata có thêm 1 cặp (ptr, len) tuỳ chọn: truyền 0 = không có.
// Chạy tự động sau npm install; phần nào đã vá (hoặc zca-js đã sửa) thì bỏ qua.
// shortcut: vá tay trong node_modules, bỏ file này khi zca-js ra bản hỗ trợ libzproto mới.
import { readFileSync, writeFileSync } from 'node:fs'

const INSTANCE = '    wasm = new WebAssembly.Instance(module, imports).exports;\n'
const PATCHES = [
  [
    '        __wbindgen_string_new: (ptr, len) => addHeapObject(getString(ptr, len)),\n',
    '        __wbindgen_string_new: (ptr, len) => addHeapObject(getString(ptr, len)),\n        __wbindgen_error_new: (ptr, len) => addHeapObject(new Error(getString(ptr, len))),\n',
  ],
  [
    INSTANCE,
    INSTANCE +
      '    const pickExport = (n) => [1, 2, 3].map((i) => wasm[`__wbindgen_export_${i}`]).find((f) => typeof f === "function" && f.length === n);\n' +
      '    zcaMalloc = pickExport(2);\n' +
      '    zcaFree = pickExport(3);\n' +
      '    if (!zcaMalloc || !zcaFree)\n' +
      '        throw unsupported("cannot find malloc/free exports");\n',
  ],
  ['    let lastPanic = "";\n', '    let lastPanic = "";\n    let zcaMalloc, zcaFree;\n'],
  ['wasm.__wbindgen_export_2(data.length, 1)', 'zcaMalloc(data.length, 1)'],
  ['wasm.__wbindgen_export_1(ptr, len, 1);', 'zcaFree(ptr, len, 1);'],
  ['p3, l3, 0, 0);', 'p3, l3, 0, 0, 0, 0);'],
]

for (const f of ['node_modules/zca-js/dist/sync/zproto.js', 'node_modules/zca-js/dist/cjs/sync/zproto.cjs']) {
  let s = readFileSync(f, 'utf8')
  let changed = 0
  for (const [from, to] of PATCHES) {
    if (s.includes(to)) continue
    if (!s.includes(from)) throw new Error(`patch-zca: không tìm thấy chỗ vá "${from.trim().slice(0, 60)}" trong ${f}, kiểm tra lại phiên bản zca-js`)
    s = s.replace(from, to)
    changed++
  }
  if (changed) {
    writeFileSync(f, s)
    console.log(`patch-zca: vá ${changed} chỗ trong ${f}`)
  }
}
