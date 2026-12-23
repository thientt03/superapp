-- Hộp thư chung: gom tin nhắn Zalo OA và Fanpage Facebook.
-- Số 010 để không trùng các migration 005–009 của nhánh chấm công khi gộp.
CREATE TABLE inbox_conversations (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  channel text NOT NULL CHECK (channel IN ('zalo','facebook')),
  external_user_id text NOT NULL CHECK (char_length(external_user_id) BETWEEN 1 AND 128),
  customer_name text NOT NULL CHECK (char_length(customer_name) BETWEEN 1 AND 200),
  customer_avatar text,
  assignee_id text REFERENCES employees(id),
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','done')),
  unread int NOT NULL DEFAULT 0 CHECK (unread >= 0),
  last_message_at timestamptz NOT NULL DEFAULT now(),
  last_message_preview text NOT NULL DEFAULT '',
  UNIQUE (channel, external_user_id)
);
CREATE INDEX inbox_conversations_recent_idx ON inbox_conversations (last_message_at DESC, id DESC);

CREATE TABLE inbox_messages (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  conversation_id bigint NOT NULL REFERENCES inbox_conversations(id) ON DELETE CASCADE,
  direction text NOT NULL CHECK (direction IN ('in','out')),
  body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 2000),
  sender_id text REFERENCES employees(id),
  -- id tin trên Zalo/Facebook: webhook có thể gửi lại cùng một tin, dùng để bỏ trùng
  external_message_id text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (conversation_id, external_message_id)
);
CREATE INDEX inbox_messages_conv_idx ON inbox_messages (conversation_id, created_at, id);

-- Dữ liệu mẫu để chạy thử khi chưa kết nối kênh thật
WITH c AS (
  INSERT INTO inbox_conversations (channel, external_user_id, customer_name, assignee_id, status, unread, last_message_at, last_message_preview) VALUES
    ('zalo', 'zl-demo-1', 'Anh Hoàng - Thi công nội thất', NULL, 'open', 2, now() - interval '5 minutes', 'Bên mình báo giá giúp anh vách kính phòng họp nhé'),
    ('facebook', 'fb-demo-1', 'Chị Mai Lan', 'u1', 'open', 1, now() - interval '40 minutes', 'Shop còn làm lắp đặt cuối tuần không ạ?'),
    ('zalo', 'zl-demo-2', 'Công ty Minh Phát', 'u2', 'open', 0, now() - interval '3 hours', 'Dạ em gửi anh hợp đồng bản cập nhật ạ'),
    ('facebook', 'fb-demo-2', 'Trần Quốc Bảo', NULL, 'done', 0, now() - interval '1 day', 'Cảm ơn shop, mình nhận hàng rồi')
  RETURNING id, external_user_id
)
INSERT INTO inbox_messages (conversation_id, direction, body, sender_id, created_at)
SELECT c.id, m.direction, m.body, m.sender_id, now() - m.ago
FROM c JOIN (VALUES
  ('zl-demo-1', 'in', 'Chào em, anh cần làm vách kính cho phòng họp khoảng 20m2', NULL, interval '8 minutes'),
  ('zl-demo-1', 'in', 'Bên mình báo giá giúp anh vách kính phòng họp nhé', NULL, interval '5 minutes'),
  ('fb-demo-1', 'in', 'Shop còn làm lắp đặt cuối tuần không ạ?', NULL, interval '40 minutes'),
  ('zl-demo-2', 'in', 'Em gửi lại giúp anh hợp đồng nhé', NULL, interval '4 hours'),
  ('zl-demo-2', 'out', 'Dạ em gửi anh hợp đồng bản cập nhật ạ', 'u2', interval '3 hours'),
  ('fb-demo-2', 'in', 'Đơn của mình giao chưa shop?', NULL, interval '26 hours'),
  ('fb-demo-2', 'out', 'Dạ đơn đã giao sáng nay ạ', 'u1', interval '25 hours'),
  ('fb-demo-2', 'in', 'Cảm ơn shop, mình nhận hàng rồi', NULL, interval '24 hours')
) AS m(ext, direction, body, sender_id, ago) ON m.ext = c.external_user_id;
