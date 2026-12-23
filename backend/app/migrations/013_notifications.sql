-- Thông báo cho từng nhân viên (thay số 3 cố định trên chuông).
CREATE TABLE notifications (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  employee_id text NOT NULL REFERENCES employees(id),
  kind text NOT NULL,              -- inbox_message, inbox_assigned, ...
  ref_id bigint,                   -- id bản ghi liên quan (vd. hội thoại)
  title text NOT NULL,
  body text NOT NULL DEFAULT '',
  link text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now(),
  read_at timestamptz
);
CREATE INDEX notifications_feed_idx ON notifications (employee_id, created_at DESC);
-- Mỗi bản ghi chỉ giữ 1 thông báo chưa đọc cho mỗi người: tin mới cập nhật thông báo cũ, không chất đống
CREATE UNIQUE INDEX notifications_unread_uq ON notifications (employee_id, kind, ref_id) WHERE read_at IS NULL;
