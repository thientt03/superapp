# zalo-bridge

Kết nối **số Zalo chung của công ty** (tài khoản cá nhân) vào Hộp thư ERP, dùng thư viện không chính thức [zca-js](https://github.com/RFS-ADRENO/zca-js).

> Zalo không cho phép tự động hoá tài khoản cá nhân. Số có thể bị khoá. Hãy dùng một số riêng cho công việc, không dùng số cá nhân chính.

## Chạy

```bash
cd zalo-bridge && npm install
npm start   # đọc zalo-bridge/.env nếu có (đã nằm trong .gitignore)
```

`zalo-bridge/.env`:

```
ZALO_BRIDGE_SECRET=<chuỗi ngẫu nhiên >= 16 ký tự, vd. openssl rand -hex 24>
BACKEND_URL=http://127.0.0.1:8000
```

Trong `backend/.env`:

```
ZALO_BRIDGE_URL=http://127.0.0.1:8790
ZALO_BRIDGE_SECRET=<cùng chuỗi ở trên>
```

Sau đó vào **Cấu hình → Agent CSKH → Zalo cá nhân**, bấm **Kết nối** và quét QR bằng Zalo trên điện thoại của số công ty.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `BRIDGE_HOST` / `BRIDGE_PORT` | `127.0.0.1` / `8790` | Chỉ nghe trong máy. ERP chạy máy khác thì đặt sau mạng nội bộ, đừng mở ra Internet. |
| `ZALO_SESSION_FILE` | `~/.superapp/zalo/session.json` | Phiên đăng nhập (cookie, imei, userAgent), quyền 600. Ai có file này là đăng nhập được số Zalo. |
| `ZALO_USER_AGENT` | user agent mặc định của zca-js | Chỉ dùng lúc quét QR. Sau đó luôn dùng đúng giá trị đã lưu. |
| `ZALO_MIN_GAP_MS` / `ZALO_MAX_PER_HOUR` | `4000` / `60` | Khoảng cách tối thiểu giữa 2 tin gửi, và số tin tối đa mỗi giờ. |
| `ZALO_HISTORY_PAGES` | `20` | Số trang tin còn chờ trên máy chủ lấy về sau khi đăng nhập. |

## Tin cũ

Zalo không lưu tin chat 1-1 cá nhân trên máy chủ, chỉ điện thoại có. Muốn lấy, bấm **Đồng bộ tin cũ từ điện thoại** (chọn 7 ngày đến 1 năm), rồi **bấm đồng ý trên Zalo điện thoại**. Điện thoại cần đang mở mạng. Đây là đúng tính năng "Đồng bộ tin nhắn" của Zalo Web: tên thiết bị hiện trên điện thoại khớp với userAgent đã đăng nhập.

## Quy tắc fingerprint

- Giữ nguyên `imei` và `userAgent` từ lần quét QR. Chỉ cập nhật cookie, mỗi 30 phút và khi tắt bridge.
- Không tự đăng nhập lại liên tục. Phiên hết hạn, hoặc bị ngắt vì mở Zalo Web/PC ở nơi khác, thì bridge dừng hẳn và chờ người quét QR lại.
- Mỗi số chỉ chạy một bridge. Gửi tin lần lượt, có hiệu ứng "đang soạn tin", có giãn cách và trần số tin mỗi giờ.
- Tên khách và tên nhóm được lấy theo lô và lưu cache. Kéo tin cũ có nghỉ giữa các trang.

## Agent trên kênh này

- Mọi nháp của agent đều chờ người duyệt. Mỗi lần duyệt, sửa hoặc từ chối được tính vào ô **Đánh giá nháp** ở trang cấu hình.
- Tự gửi chỉ chạy khi bật `PERSONAL_AUTO = True` trong `backend/app/agent/policy.py` **và** trong 50 nháp gần nhất có ít nhất 90% được duyệt nguyên văn. Khi đó vẫn phải qua các luật chủ đề và rủi ro như các kênh khác.
- Tin cũ và tin nhân viên gửi từ điện thoại được dùng để agent học văn phong. Tin agent tự gửi không được dùng.
- Nhóm chat mặc định tắt agent.

## Test

```bash
npm test
```
