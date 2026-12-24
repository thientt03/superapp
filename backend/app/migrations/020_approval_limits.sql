-- Hạn mức phê duyệt theo cấp: phiếu dừng ở cấp đầu tiên có hạn mức >= số tiền. NULL = không giới hạn.
ALTER TABLE approval_flow_steps ADD COLUMN max_amount bigint CHECK (max_amount > 0);
-- rollback: ALTER TABLE approval_flow_steps DROP COLUMN max_amount; DELETE FROM schema_migrations WHERE version = '020_approval_limits.sql';
