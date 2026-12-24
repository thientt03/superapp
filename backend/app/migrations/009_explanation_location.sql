-- Giải trình cho mọi nhân viên: tại công ty (không cần điểm, ảnh tuỳ chọn) hoặc ngoài công ty (bắt buộc ảnh).
ALTER TABLE attendance_explanations
  ADD COLUMN location text NOT NULL DEFAULT 'field' CHECK (location IN ('office', 'field')),
  ALTER COLUMN site_id DROP NOT NULL,
  DROP CONSTRAINT attendance_explanations_photos_check,
  ADD CONSTRAINT attendance_explanations_photos_check
    CHECK (cardinality(photos) <= 3 AND (location = 'office' OR cardinality(photos) >= 1));
ALTER TABLE attendance_explanations ALTER COLUMN location DROP DEFAULT;
-- lượt chấm từ giải trình tại công ty không gắn điểm chấm công
ALTER TABLE attendance_logs ALTER COLUMN site_id DROP NOT NULL;
