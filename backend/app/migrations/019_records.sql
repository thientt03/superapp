-- Dữ liệu nghiệp vụ các phân hệ (CRM, bán hàng, mua hàng, kho, HR, kế toán, cấu hình) lưu ở server
-- để backend kiểm quyền màn hình, lọc phạm vi dữ liệu và ẩn trường nhạy cảm. Mỗi bộ sưu tập là một màn hình.
CREATE TABLE records (
  collection text NOT NULL,
  id bigserial PRIMARY KEY,
  code text NOT NULL,
  data jsonb NOT NULL DEFAULT '{}',
  owner_id text REFERENCES employees(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (collection, code)
);
CREATE INDEX records_owner_idx ON records (collection, owner_id);

ALTER TABLE branches ADD COLUMN manager text NOT NULL DEFAULT '';
ALTER TABLE departments ADD COLUMN head text NOT NULL DEFAULT '',
  ADD COLUMN status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive'));
-- rollback: DROP TABLE records; ALTER TABLE branches DROP COLUMN manager; ALTER TABLE departments DROP COLUMN head, DROP COLUMN status;
--   DELETE FROM schema_migrations WHERE version = '019_records.sql';
