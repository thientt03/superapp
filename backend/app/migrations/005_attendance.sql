-- Điểm chấm công = khu vực/công trình của khách hàng nơi KTV triển khai
CREATE TABLE work_sites (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 200),
  address text CHECK (char_length(address) <= 500),
  lat double precision NOT NULL CHECK (lat BETWEEN -90 AND 90),
  lng double precision NOT NULL CHECK (lng BETWEEN -180 AND 180),
  radius_m integer NOT NULL DEFAULT 200 CHECK (radius_m BETWEEN 20 AND 5000),
  active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now()
);
-- KTV chỉ được chấm ở điểm được phân công còn hiệu lực trong ngày
CREATE TABLE site_assignments (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  employee_id text NOT NULL REFERENCES employees(id),
  site_id bigint NOT NULL REFERENCES work_sites(id),
  date_from date NOT NULL,
  date_to date,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (date_to IS NULL OR date_to >= date_from)
);
CREATE INDEX site_assignments_emp_idx ON site_assignments (employee_id, date_from);
CREATE TABLE attendance_logs (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  employee_id text NOT NULL REFERENCES employees(id),
  work_date date NOT NULL,
  kind text NOT NULL CHECK (kind IN ('in','out')),
  at timestamptz NOT NULL DEFAULT now(),
  site_id bigint NOT NULL REFERENCES work_sites(id),
  lat double precision NOT NULL,
  lng double precision NOT NULL,
  accuracy_m real NOT NULL,
  distance_m real NOT NULL,
  photo text NOT NULL,
  device text,
  UNIQUE (employee_id, work_date, kind)
);
CREATE INDEX attendance_logs_date_idx ON attendance_logs (work_date, employee_id);
INSERT INTO work_sites (name, address, lat, lng, radius_m) VALUES
  ('Công trình mẫu - Toà nhà AB', '1 Lê Duẩn, Q.1, TP.HCM', 10.7769, 106.7009, 200);
-- rollback: DROP TABLE attendance_logs, site_assignments, work_sites; DELETE FROM schema_migrations WHERE version = '005_attendance.sql';
-- dữ liệu demo: user demo (u1) được phân công vào công trình mẫu
INSERT INTO site_assignments (employee_id, site_id, date_from) VALUES ('u1', 1, CURRENT_DATE);
