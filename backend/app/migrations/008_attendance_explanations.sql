-- Giải trình công: KTV quên/hỏng điện thoại khai giờ vào/ra kèm lý do + ảnh; admin duyệt thì ghi vào attendance_logs.
CREATE TABLE attendance_explanations (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  employee_id text NOT NULL REFERENCES employees(id),
  work_date date NOT NULL,
  kind text NOT NULL CHECK (kind IN ('in', 'out', 'both')),
  check_in time,
  check_out time,
  site_id bigint NOT NULL REFERENCES work_sites(id),
  reason text NOT NULL CHECK (char_length(reason) BETWEEN 5 AND 1000),
  photos text[] NOT NULL CHECK (cardinality(photos) BETWEEN 1 AND 3),
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
  reviewer_id text REFERENCES employees(id),
  review_note text CHECK (char_length(review_note) <= 500),
  reviewed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK ((kind = 'out' OR check_in IS NOT NULL) AND (kind = 'in' OR check_out IS NOT NULL)),
  CHECK (check_in IS NULL OR check_out IS NULL OR check_out > check_in)
);
-- mỗi ngày chỉ 1 giải trình đang chờ duyệt
CREATE UNIQUE INDEX attendance_explanations_pending_uq ON attendance_explanations (employee_id, work_date) WHERE status = 'pending';
CREATE INDEX attendance_explanations_status_idx ON attendance_explanations (status, work_date DESC);

-- lượt chấm tạo từ giải trình không có GPS/ảnh selfie
ALTER TABLE attendance_logs
  ALTER COLUMN lat DROP NOT NULL,
  ALTER COLUMN lng DROP NOT NULL,
  ALTER COLUMN accuracy_m DROP NOT NULL,
  ALTER COLUMN distance_m DROP NOT NULL,
  ALTER COLUMN photo DROP NOT NULL,
  ADD COLUMN explanation_id bigint REFERENCES attendance_explanations(id);
