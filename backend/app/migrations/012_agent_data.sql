-- Dữ liệu agent CSKH tra cứu: sản phẩm/bảng giá, tồn kho, câu hỏi thường gặp, đơn hàng, báo giá.
-- Đây là dữ liệu giả lập để chạy thử; khi có module Bán hàng/Kho thật thì các bảng này là nguồn chính.
CREATE TABLE products (
  code text PRIMARY KEY,
  name text NOT NULL,
  category text NOT NULL,
  unit text NOT NULL,
  price bigint NOT NULL CHECK (price >= 0),  -- giá niêm yết (VNĐ), chưa gồm VAT
  description text NOT NULL DEFAULT ''
);

CREATE TABLE stock (
  product_code text NOT NULL REFERENCES products(code) ON DELETE CASCADE,
  warehouse text NOT NULL,
  qty numeric NOT NULL CHECK (qty >= 0),
  PRIMARY KEY (product_code, warehouse)
);

CREATE TABLE faqs (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  question text NOT NULL,
  answer text NOT NULL,
  tags text NOT NULL DEFAULT ''  -- từ khoá không dấu, cách nhau bởi dấu cách
);

CREATE TABLE sales_orders (
  code text PRIMARY KEY,
  customer_name text NOT NULL,
  phone text NOT NULL,
  ordered_on date NOT NULL,
  status text NOT NULL CHECK (status IN ('confirmed','producing','shipping','delivered','installed','cancelled')),
  delivery_date date,
  total bigint NOT NULL,
  paid bigint NOT NULL DEFAULT 0,
  note text NOT NULL DEFAULT ''
);
CREATE INDEX sales_orders_phone_idx ON sales_orders (phone);

CREATE TABLE order_lines (
  order_code text NOT NULL REFERENCES sales_orders(code) ON DELETE CASCADE,
  product_code text NOT NULL REFERENCES products(code),
  qty numeric NOT NULL CHECK (qty > 0),
  price bigint NOT NULL
);

CREATE TABLE quotations (
  code text PRIMARY KEY,
  customer_name text NOT NULL,
  phone text NOT NULL,
  issued_on date NOT NULL,
  valid_until date NOT NULL,
  status text NOT NULL CHECK (status IN ('draft','sent','accepted','rejected','expired')),
  total bigint NOT NULL,
  summary text NOT NULL
);

INSERT INTO products (code, name, category, unit, price, description) VALUES
  ('VK-CL10', 'Vách kính cường lực 10mm', 'Vách kính', 'm2', 650000, 'Kính cường lực trắng trong 10mm, đã gồm phụ kiện kẹp, chưa gồm khung nhôm'),
  ('VK-CL12', 'Vách kính cường lực 12mm', 'Vách kính', 'm2', 780000, 'Kính cường lực 12mm cho vách cao trên 3m'),
  ('VK-PH-NHOM', 'Vách kính phòng họp khung nhôm Xingfa', 'Vách kính', 'm2', 1150000, 'Kính 10mm + khung nhôm Xingfa sơn tĩnh điện, cách âm tốt'),
  ('CK-BLS', 'Cửa kính bản lề sàn 10mm', 'Cửa kính', 'bộ', 5900000, 'Bộ cửa 1 cánh 1x2.2m, bản lề sàn VVP, tay nắm inox'),
  ('CK-LUA', 'Cửa kính lùa treo 10mm', 'Cửa kính', 'bộ', 6800000, 'Ray treo inox, cánh 1x2.2m'),
  ('KT-TB', 'Kính ốp bếp sơn màu 8mm', 'Kính trang trí', 'm2', 850000, 'Kính cường lực sơn màu theo bảng màu, chịu nhiệt'),
  ('GU-PT', 'Gương phòng tắm viền mài 5mm', 'Gương', 'm2', 450000, 'Gương bỉ, mài cạnh, khoan lỗ theo yêu cầu'),
  ('PK-KEP', 'Kẹp kính inox 304', 'Phụ kiện', 'cái', 45000, 'Kẹp kính - tường 90 độ'),
  ('BLV-CS', 'Bàn làm việc chân sắt sơn tĩnh điện', 'Nội thất', 'cái', 1450000, 'Mặt gỗ MDF chống ẩm 1.2x0.6m');

INSERT INTO stock (product_code, warehouse, qty) VALUES
  ('VK-CL10', 'Kho Tổng Thủ Đức', 320), ('VK-CL10', 'Kho Chi Nhánh Đà Nẵng', 60),
  ('VK-CL12', 'Kho Tổng Thủ Đức', 85),
  ('VK-PH-NHOM', 'Kho Tổng Thủ Đức', 40),
  ('CK-BLS', 'Kho Tổng Thủ Đức', 12), ('CK-BLS', 'Kho Chi Nhánh Đà Nẵng', 3),
  ('CK-LUA', 'Kho Tổng Thủ Đức', 0),
  ('KT-TB', 'Kho Tổng Thủ Đức', 55),
  ('GU-PT', 'Kho Tổng Thủ Đức', 140),
  ('PK-KEP', 'Kho Tổng Thủ Đức', 2400),
  ('BLV-CS', 'Kho Thành Phẩm Q9', 85);

INSERT INTO faqs (question, answer, tags) VALUES
  ('Giờ làm việc của công ty?', 'Bên em làm việc từ 8h00 đến 17h30, thứ Hai đến thứ Bảy. Chủ nhật nghỉ, tin nhắn sẽ được trả lời vào sáng thứ Hai.', 'gio lam viec mo cua dong cua chu nhat thu bay'),
  ('Showroom ở đâu?', 'Showroom: 123 Võ Văn Ngân, phường Linh Chiểu, TP Thủ Đức, TP.HCM. Chi nhánh Đà Nẵng: 45 Nguyễn Văn Linh, quận Hải Châu.', 'dia chi showroom o dau chi nhanh da nang ghe xem'),
  ('Có khảo sát, đo đạc tận nơi không?', 'Bên em khảo sát và đo đạc miễn phí trong TP.HCM và Đà Nẵng, hẹn trước 1 ngày. Tỉnh khác tính phí đi lại.', 'khao sat do dac tan noi mien phi hen lich'),
  ('Bao lâu thì lắp đặt xong?', 'Vách và cửa kính cường lực cần 3–5 ngày làm việc để gia công sau khi chốt kích thước, lắp đặt trong 1 ngày với công trình dưới 50m2.', 'bao lau thoi gian lap dat gia cong may ngay tien do'),
  ('Có lắp đặt cuối tuần không?', 'Bên em lắp đặt cả thứ Bảy. Chủ nhật chỉ nhận lắp khi đã hẹn trước và có phụ phí ngoài giờ.', 'lap dat cuoi tuan thu bay chu nhat ngoai gio'),
  ('Chế độ bảo hành?', 'Kính cường lực bảo hành 12 tháng lỗi kỹ thuật, phụ kiện bản lề sàn bảo hành 24 tháng. Không bảo hành vỡ do va đập.', 'bao hanh bao lau loi vo hong'),
  ('Thanh toán thế nào?', 'Đặt cọc 50% khi chốt đơn, thanh toán phần còn lại sau khi lắp đặt nghiệm thu. Nhận chuyển khoản hoặc tiền mặt.', 'thanh toan dat coc chuyen khoan tien mat tra gop'),
  ('Giá đã gồm VAT và lắp đặt chưa?', 'Giá niêm yết chưa gồm VAT 8%. Đơn trong nội thành đã gồm công lắp đặt, chưa gồm tháo dỡ vách cũ.', 'gia vat lap dat bao gom chua thue'),
  ('Có chiết khấu không?', 'Chiết khấu tuỳ theo khối lượng và chính sách đối tác, nhân viên kinh doanh sẽ báo cụ thể sau khi khảo sát.', 'chiet khau giam gia khuyen mai uu dai');

INSERT INTO sales_orders (code, customer_name, phone, ordered_on, status, delivery_date, total, paid, note) VALUES
  ('SO-2026-0201', 'Trần Quốc Bảo', '0900000201', CURRENT_DATE - 6, 'delivered', CURRENT_DATE - 1, 5900000, 5900000, 'Giao sáng, khách tự lắp'),
  ('SO-2026-0205', 'Công ty Minh Phát', '0900000205', CURRENT_DATE - 4, 'producing', CURRENT_DATE + 3, 41400000, 20700000, 'Vách văn phòng tầng 3'),
  ('SO-2026-0207', 'Chị Mai Lan', '0900000207', CURRENT_DATE - 2, 'confirmed', CURRENT_DATE + 5, 3150000, 1575000, 'Gương phòng tắm 7m2');
INSERT INTO order_lines (order_code, product_code, qty, price) VALUES
  ('SO-2026-0201', 'CK-BLS', 1, 5900000),
  ('SO-2026-0205', 'VK-PH-NHOM', 36, 1150000),
  ('SO-2026-0207', 'GU-PT', 7, 450000);

INSERT INTO quotations (code, customer_name, phone, issued_on, valid_until, status, total, summary) VALUES
  ('BG-2026-045', 'Anh Hoàng - Thi công nội thất', '0900000045', CURRENT_DATE - 1, CURRENT_DATE + 14, 'sent', 23000000, 'Vách kính phòng họp khung nhôm Xingfa 20m2'),
  ('BG-2026-042', 'Tập Đoàn Xây Dựng Hòa Bình', '0900000042', CURRENT_DATE - 20, CURRENT_DATE - 6, 'expired', 650000000, 'Vách kính mặt dựng toà nhà văn phòng');
