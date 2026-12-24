"""Tài khoản đăng nhập (gắn với employees), chi nhánh, phòng ban."""
import hashlib
import secrets

import psycopg

from app import db
from app.rbac import ADMIN_ROLE, Conflict, Invalid, NotFound

ITER = 600_000


def hash_password(password: str) -> tuple[bytes, bytes]:
    salt = secrets.token_bytes(16)
    return salt, hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITER)


def branches() -> list[dict]:
    with db.pool().connection() as conn:
        return conn.execute("SELECT code, name, address FROM branches ORDER BY code").fetchall()


def departments() -> list[dict]:
    with db.pool().connection() as conn:
        return conn.execute(
            """SELECT d.code, d.name, d.branch_code, d.parent_code, b.name AS branch_name
               FROM departments d JOIN branches b ON b.code = d.branch_code ORDER BY d.code"""
        ).fetchall()


ACCOUNT_SELECT = """
SELECT e.id, e.full_name, e.username, e.active, e.department_code,
       d.name AS department_name, d.branch_code, b.name AS branch_name,
       COALESCE((SELECT array_agg(u.role_id ORDER BY u.role_id) FROM user_roles u WHERE u.employee_id = e.id), '{}') AS role_ids
FROM employees e
LEFT JOIN departments d ON d.code = e.department_code
LEFT JOIN branches b ON b.code = d.branch_code
"""


def list_accounts() -> list[dict]:
    with db.pool().connection() as conn:
        return conn.execute(ACCOUNT_SELECT + " WHERE e.username IS NOT NULL ORDER BY e.full_name, e.id").fetchall()


def _get(conn, emp_id: str) -> dict:
    r = conn.execute(ACCOUNT_SELECT + " WHERE e.id = %s", (emp_id,)).fetchone()
    if r is None or r["username"] is None:
        raise NotFound
    return r


def _check_refs(conn, department: str | None, roles: list[str] | None) -> None:
    if department and conn.execute("SELECT 1 FROM departments WHERE code = %s", (department,)).fetchone() is None:
        raise Invalid("Phòng ban không tồn tại")
    if roles:
        known = {r["id"] for r in conn.execute("SELECT id FROM roles WHERE id = ANY(%s)", (roles,))}
        if missing := set(roles) - known:
            raise Invalid(f"Nhóm quyền không tồn tại: {', '.join(sorted(missing))}")


def _username_free(conn, username: str, except_id: str | None = None) -> None:
    r = conn.execute("SELECT id FROM employees WHERE lower(username) = lower(%s)", (username,)).fetchone()
    if r and r["id"] != except_id:
        raise Conflict("Tên đăng nhập đã tồn tại")


def _set_roles(conn, emp_id: str, roles: list[str]) -> None:
    conn.execute("DELETE FROM user_roles WHERE employee_id = %s", (emp_id,))
    for r in sorted(set(roles)):
        conn.execute("INSERT INTO user_roles (employee_id, role_id) VALUES (%s,%s)", (emp_id, r))


def _keep_an_admin(conn) -> None:
    ok = conn.execute(
        """SELECT 1 FROM user_roles u JOIN employees e ON e.id = u.employee_id
           WHERE u.role_id = %s AND e.active AND e.username IS NOT NULL LIMIT 1""",
        (ADMIN_ROLE,),
    ).fetchone()
    if not ok:
        raise Conflict("Phải còn ít nhất một tài khoản Quản trị viên đang hoạt động")


def create_account(b) -> dict:
    with db.pool().connection() as conn:
        _check_refs(conn, b.department_code, b.role_ids)
        _username_free(conn, b.username)
        emp_id = b.id
        if emp_id:
            if conn.execute("SELECT 1 FROM employees WHERE id = %s", (emp_id,)).fetchone():
                raise Conflict("Mã nhân viên đã tồn tại")
        else:
            n = conn.execute("SELECT count(*) AS n FROM employees").fetchone()["n"] + 1
            while conn.execute("SELECT 1 FROM employees WHERE id = %s", (f"NV-{n:04d}",)).fetchone():
                n += 1
            emp_id = f"NV-{n:04d}"
        salt, h = hash_password(b.password)
        conn.execute(
            """INSERT INTO employees (id, full_name, username, password_salt, password_hash, department_code, active)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (emp_id, b.full_name, b.username, salt, h, b.department_code, b.active),
        )
        _set_roles(conn, emp_id, b.role_ids)
        return _get(conn, emp_id)


def update_account(emp_id: str, b) -> dict:
    with db.pool().connection() as conn:
        cur = _get(conn, emp_id)
        _check_refs(conn, b.department_code, b.role_ids)
        if b.username is not None:
            _username_free(conn, b.username, emp_id)
        conn.execute(
            "UPDATE employees SET full_name = %s, username = %s, department_code = %s, active = %s WHERE id = %s",
            (
                b.full_name or cur["full_name"],
                b.username or cur["username"],
                cur["department_code"] if "department_code" not in b.model_fields_set else b.department_code,
                cur["active"] if b.active is None else b.active,
                emp_id,
            ),
        )
        if b.password:
            salt, h = hash_password(b.password)
            conn.execute("UPDATE employees SET password_salt = %s, password_hash = %s WHERE id = %s", (salt, h, emp_id))
        if b.role_ids is not None:
            _set_roles(conn, emp_id, b.role_ids)
        _keep_an_admin(conn)  # lỗi thì khối with rollback cả cập nhật
        return _get(conn, emp_id)


def delete_account(emp_id: str) -> None:
    try:
        with db.pool().connection() as conn:
            _get(conn, emp_id)
            conn.execute("DELETE FROM user_roles WHERE employee_id = %s", (emp_id,))
            conn.execute("DELETE FROM employee_devices WHERE employee_id = %s", (emp_id,))
            conn.execute("DELETE FROM employees WHERE id = %s", (emp_id,))
            _keep_an_admin(conn)
    except psycopg.errors.ForeignKeyViolation:
        raise Conflict("Tài khoản đã có dữ liệu (công việc, chấm công, hội thoại…), hãy chuyển sang Đã khoá thay vì xoá")


def is_active(user_id: str) -> bool:
    with db.pool().connection() as conn:
        r = conn.execute("SELECT active FROM employees WHERE id = %s", (user_id,)).fetchone()
    return bool(r and r["active"])
