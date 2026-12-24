-- Giờ làm theo từng phân công (KTV ngoài công ty không theo giờ hành chính). NULL = dùng ca mặc định 08:00–17:00.
ALTER TABLE site_assignments
  ADD COLUMN start_time time,
  ADD COLUMN end_time time,
  ADD CONSTRAINT site_assignments_hours_chk CHECK ((start_time IS NULL) = (end_time IS NULL) AND (end_time IS NULL OR end_time > start_time));
-- rollback: ALTER TABLE site_assignments DROP CONSTRAINT site_assignments_hours_chk, DROP COLUMN start_time, DROP COLUMN end_time; DELETE FROM schema_migrations WHERE version = '017_assignment_hours.sql';
