-- Học văn phong nhân viên CSKH từ hội thoại cũ (Zalo/Messenger) và từ các nháp đã được duyệt.
CREATE TABLE style_examples (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  customer_text text NOT NULL CHECK (char_length(customer_text) BETWEEN 1 AND 2000),  -- đã che SĐT/email
  reply text NOT NULL CHECK (char_length(reply) BETWEEN 1 AND 2000),
  source text NOT NULL CHECK (source IN ('import', 'approved')),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (customer_text, reply)
);
-- Bản mô tả văn phong (xưng hô, độ dài, cách chào...) đưa vào mọi lần soạn
ALTER TABLE agent_settings ADD COLUMN style_guide text NOT NULL DEFAULT '';
