-- Mỗi nhân viên chỉ chấm công từ 1 điện thoại; admin gỡ gắn khi đổi máy.
CREATE TABLE employee_devices (
  employee_id text PRIMARY KEY REFERENCES employees(id),
  device_id text NOT NULL,
  device_name text,
  bound_at timestamptz NOT NULL DEFAULT now()
);
