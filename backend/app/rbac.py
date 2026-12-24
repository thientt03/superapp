"""Phân quyền: nhóm quyền × (màn hình, hành động), phạm vi dữ liệu theo phân hệ, công tắc dữ liệu nhạy cảm.

Màn hình = đường dẫn menu web (frontend/src/menu.ts); test_rbac kiểm tra hai bên khớp nhau.
Một người có thể thuộc nhiều nhóm; quyền cộng dồn, phạm vi lấy mức rộng nhất. Nhóm hệ thống (Quản trị viên) có mọi quyền.
"""
from dataclasses import dataclass, field

from psycopg.types.json import Jsonb

from app import db

ACTIONS = {"view": "Xem", "create": "Tạo", "edit": "Sửa", "delete": "Xoá", "approve": "Duyệt", "export": "Xuất"}
CRUD = ("view", "create", "edit", "delete", "export")
CRUDA = CRUD + ("approve",)
VIEW_EXPORT = ("view", "export")

# (khoá phân hệ, nhãn, có phạm vi dữ liệu?, [(màn hình, nhãn, hành động)])
MODULES: list[tuple[str, str, bool, list[tuple[str, str, tuple[str, ...]]]]] = [
    ("general", "Chung", False, [
        ("/dashboard", "Tổng Quan", ("view",)),
        ("/tasks", "Công Việc", ("view", "create", "edit", "delete")),
        ("/approvals", "Phê Duyệt", ("view", "create", "approve")),
        ("/reports", "Báo Cáo & Thống Kê", VIEW_EXPORT),
    ]),
    ("crm", "CRM & Khách Hàng", True, [
        ("/crm/inbox", "Hộp Thư Zalo & Facebook", ("view", "edit", "approve")),
        ("/crm/kanban", "Cơ Hội", CRUD),
        ("/crm/list", "Danh Sách Khách Hàng", CRUD),
        ("/crm/segment", "Phân Loại Khách Hàng", CRUD),
        ("/crm/activities", "Hoạt Động & Lịch Hẹn", CRUD),
        ("/crm/tickets", "Ticket & Khiếu Nại", CRUD),
        ("/crm/analytics", "Phân Tích CRM", VIEW_EXPORT),
    ]),
    ("sales", "Bán Hàng (Sales)", True, [
        ("/sales/quotations", "Báo Giá", CRUDA),
        ("/sales/orders", "Đơn Bán Hàng", CRUDA),
        ("/sales/contracts", "Hợp Đồng Bán Hàng", CRUD),
        ("/sales/pricelists", "Bảng Giá", CRUD),
        ("/sales/reports", "Báo Cáo Doanh Thu", VIEW_EXPORT),
    ]),
    ("purchase", "Mua Hàng (Purchase)", True, [
        ("/purchase/plans", "Kế Hoạch Mua Hàng", CRUD),
        ("/purchase/reqs", "Yêu Cầu Mua Hàng (PR)", CRUDA),
        ("/purchase/rfq", "Báo Giá Nhà Cung Cấp", CRUD),
        ("/purchase/vendors", "Nhà Cung Cấp", CRUD),
        ("/purchase/evals", "Đánh Giá Nhà Cung Cấp", CRUD),
        ("/purchase/orders", "Đơn Mua Hàng (PO)", CRUDA),
        ("/purchase/contracts", "Hợp Đồng Mua Hàng", CRUD),
    ]),
    ("inventory", "Quản Lý Kho", True, [
        ("/inventory/overview", "Tổng Quan Kho", VIEW_EXPORT),
        ("/inventory/receipts", "Nhập Kho (GR)", CRUDA),
        ("/inventory/issues", "Xuất Kho (GI)", CRUDA),
        ("/inventory/audits", "Kiểm Kê Kho", CRUDA),
        ("/inventory/transfers", "Điều Chuyển Kho", CRUDA),
        ("/inventory/reports", "Báo Cáo Tồn Kho", VIEW_EXPORT),
        ("/inventory/items", "Danh Mục & Định Mức Tồn", CRUD),
    ]),
    ("hr", "Nhân Sự (HR)", True, [
        ("/hr/employees", "Hồ Sơ Nhân Viên", CRUD),
        ("/hr/timekeeping", "Chấm Công", ("view", "approve", "export")),
        ("/hr/work-sites", "Điểm Chấm Công & Phân Công", CRUD),
        ("/hr/shifts", "Ca Làm & Tăng Ca", CRUDA),
        ("/hr/leaves", "Quản Lý Nghỉ Phép", CRUDA),
        ("/hr/salary-formula", "Công Thức Tính Lương", CRUD),
        ("/hr/payroll", "Tính Lương & Thuế", CRUDA),
        ("/hr/recruitment", "Tuyển Dụng & Đào Tạo", CRUD),
        ("/hr/kpi", "Đánh Giá KPI & Hiệu Suất", CRUD),
    ]),
    ("accounting", "Tài Chính & Kế Toán", True, [
        ("/accounting/cashflow", "Sổ Quỹ & Thu Chi", CRUDA),
        ("/accounting/receivables", "Công Nợ Phải Thu (AR)", CRUD),
        ("/accounting/payables", "Công Nợ Phải Trả (AP)", CRUD),
        ("/accounting/invoices", "Hóa Đơn VAT Điện Tử", CRUD),
        ("/accounting/ledger", "Sổ Cái & Định Khoản", CRUD),
        ("/accounting/reports", "Báo Cáo Tài Chính (BCTC)", VIEW_EXPORT),
    ]),
    ("settings", "Cấu Hình Hệ Thống", False, [
        ("/settings/users", "Người Dùng", ("view", "create", "edit", "delete")),
        ("/settings/roles", "Nhóm Quyền (Roles)", ("view", "create", "edit", "delete")),
        ("/settings/approval-tree", "Cây Phê Duyệt", ("view", "edit")),
        ("/settings/branches", "Chi Nhánh", ("view", "create", "edit", "delete")),
        ("/settings/departments", "Phòng Ban", ("view", "create", "edit", "delete")),
        ("/settings/positions", "Vị Trí Công Việc", ("view", "create", "edit", "delete")),
        ("/settings/company", "Công Ty", ("view", "edit")),
        ("/settings/agent", "Agent CSKH", ("view", "edit")),
    ]),
]
SCREENS: dict[str, tuple[str, ...]] = {s: acts for _, _, _, items in MODULES for s, _, acts in items}
SCOPED_MODULES = [k for k, _, scoped, _ in MODULES if scoped]
SCOPES = {"own": "Của tôi", "department": "Phòng ban của tôi", "branch": "Chi nhánh của tôi", "all": "Toàn công ty"}
_RANK = {s: i for i, s in enumerate(SCOPES)}
FLAGS = {
    "see_cost": "Xem giá vốn / giá nhập",
    "see_salary": "Xem lương",
    "see_customer_contact": "Xem số điện thoại & email khách hàng",
}
ADMIN_ROLE = "ROLE-ADMIN"


class Forbidden(Exception):
    pass


class NotFound(Exception):
    pass


class Invalid(Exception):
    pass


class Conflict(Exception):
    pass


@dataclass
class Perms:
    user_id: str
    admin: bool = False
    screens: dict[str, set[str]] = field(default_factory=dict)
    scopes: dict[str, str] = field(default_factory=dict)
    flags: set[str] = field(default_factory=set)
    department: str | None = None
    branch: str | None = None

    def can(self, screen: str, action: str = "view") -> bool:
        return self.admin or action in self.screens.get(screen, ())

    def require(self, screen: str, action: str = "view") -> None:
        if not self.can(screen, action):
            raise Forbidden(f"Bạn không có quyền {ACTIONS[action].lower()} ở màn này")

    def scope(self, module: str) -> str:
        return "all" if self.admin else self.scopes.get(module, "own")

    def out(self) -> dict:
        if self.admin:
            return {"admin": True, "screens": {s: list(a) for s, a in SCREENS.items()},
                    "scopes": {m: "all" for m in SCOPED_MODULES}, "flags": list(FLAGS)}
        return {"admin": False, "screens": {s: sorted(a) for s, a in self.screens.items()},
                "scopes": {m: self.scope(m) for m in SCOPED_MODULES}, "flags": sorted(self.flags)}


def load(conn, user_id: str) -> Perms:
    p = Perms(user_id)
    me = conn.execute(
        "SELECT e.department_code, d.branch_code FROM employees e LEFT JOIN departments d ON d.code = e.department_code WHERE e.id = %s",
        (user_id,),
    ).fetchone()
    if me:
        p.department, p.branch = me["department_code"], me["branch_code"]
    roles = [r["role_id"] for r in conn.execute("SELECT role_id FROM user_roles WHERE employee_id = %s", (user_id,))]
    if not roles:
        return p
    if conn.execute("SELECT 1 FROM roles WHERE id = ANY(%s) AND is_system", (roles,)).fetchone():
        p.admin = True
        return p
    for r in conn.execute("SELECT screen, action FROM role_permissions WHERE role_id = ANY(%s)", (roles,)):
        p.screens.setdefault(r["screen"], set()).add(r["action"])
    for r in conn.execute("SELECT module, scope FROM role_scopes WHERE role_id = ANY(%s)", (roles,)):
        if _RANK[r["scope"]] > _RANK[p.scopes.get(r["module"], "own")]:
            p.scopes[r["module"]] = r["scope"]
    p.flags = {r["flag"] for r in conn.execute("SELECT flag FROM role_flags WHERE role_id = ANY(%s)", (roles,))}
    return p


def perms(user_id: str) -> Perms:
    with db.pool().connection() as conn:
        return load(conn, user_id)


def visible_ids(conn, p: Perms, module: str) -> list[str] | None:
    """Nhân viên mà người này được xem dữ liệu trong phân hệ; None = toàn công ty.
    Phòng ban gồm cả phòng ban con; chưa xếp phòng ban/chi nhánh thì chỉ thấy của mình."""
    s = p.scope(module)
    if s == "all":
        return None
    if s == "department" and p.department:
        rows = conn.execute(
            """WITH RECURSIVE t AS (SELECT code FROM departments WHERE code = %s
                 UNION SELECT d.code FROM departments d JOIN t ON d.parent_code = t.code)
               SELECT id FROM employees WHERE department_code IN (SELECT code FROM t)""",
            (p.department,),
        ).fetchall()
    elif s == "branch" and p.branch:
        rows = conn.execute(
            "SELECT e.id FROM employees e JOIN departments d ON d.code = e.department_code WHERE d.branch_code = %s",
            (p.branch,),
        ).fetchall()
    else:
        return [p.user_id]
    ids = {r["id"] for r in rows} | {p.user_id}
    return sorted(ids)


# ---------- Danh mục & nhóm quyền ----------

def catalog() -> dict:
    return {
        "actions": ACTIONS,
        "modules": [
            {"key": k, "label": lbl, "scoped": scoped,
             "screens": [{"path": s, "label": sl, "actions": list(a)} for s, sl, a in items]}
            for k, lbl, scoped, items in MODULES
        ],
        "scopes": SCOPES,
        "flags": FLAGS,
    }


ROLE_SELECT = """
SELECT r.id, r.name, r.description, r.is_system,
       (SELECT count(*) FROM user_roles u JOIN employees e ON e.id = u.employee_id WHERE u.role_id = r.id AND e.active) AS user_count
FROM roles r
"""


def list_roles() -> list[dict]:
    with db.pool().connection() as conn:
        return conn.execute(ROLE_SELECT + " ORDER BY r.is_system DESC, r.id").fetchall()


def _role(conn, role_id: str) -> dict:
    r = conn.execute(ROLE_SELECT + " WHERE r.id = %s", (role_id,)).fetchone()
    if r is None:
        raise NotFound
    return r


def _audit(conn, actor: str, role_id: str, action: str, detail: dict) -> None:
    conn.execute(
        "INSERT INTO permission_audit (actor_id, role_id, action, detail) VALUES (%s,%s,%s,%s)",
        (actor, role_id, action, Jsonb(detail)),
    )


def create_role(actor: str, role_id: str | None, name: str, description: str) -> dict:
    with db.pool().connection() as conn:
        if not role_id:
            n = conn.execute("SELECT count(*) AS n FROM roles").fetchone()["n"] + 1
            while conn.execute("SELECT 1 FROM roles WHERE id = %s", (f"ROLE-{n:03d}",)).fetchone():
                n += 1
            role_id = f"ROLE-{n:03d}"
        if conn.execute("SELECT 1 FROM roles WHERE id = %s", (role_id,)).fetchone():
            raise Conflict("Mã nhóm quyền đã tồn tại")
        conn.execute("INSERT INTO roles (id, name, description) VALUES (%s,%s,%s)", (role_id, name, description))
        _audit(conn, actor, role_id, "create", {"name": name})
        return _role(conn, role_id)


def update_role(actor: str, role_id: str, name: str | None, description: str | None) -> dict:
    with db.pool().connection() as conn:
        cur = _role(conn, role_id)
        conn.execute(
            "UPDATE roles SET name = %s, description = %s WHERE id = %s",
            (name or cur["name"], cur["description"] if description is None else description, role_id),
        )
        _audit(conn, actor, role_id, "rename", {"name": name, "description": description})
        return _role(conn, role_id)


def delete_role(actor: str, role_id: str) -> None:
    with db.pool().connection() as conn:
        r = _role(conn, role_id)
        if r["is_system"]:
            raise Conflict("Không thể xoá nhóm Quản trị viên")
        n = conn.execute("SELECT count(*) AS n FROM user_roles WHERE role_id = %s", (role_id,)).fetchone()["n"]
        if n:
            raise Conflict(f"Nhóm quyền đang được gán cho {n} tài khoản")
        conn.execute("DELETE FROM roles WHERE id = %s", (role_id,))
        _audit(conn, actor, role_id, "delete", {})


def get_matrix(role_id: str) -> dict:
    with db.pool().connection() as conn:
        r = _role(conn, role_id)
        screens: dict[str, list[str]] = {}
        for x in conn.execute("SELECT screen, action FROM role_permissions WHERE role_id = %s ORDER BY screen, action", (role_id,)):
            screens.setdefault(x["screen"], []).append(x["action"])
        scopes = {x["module"]: x["scope"] for x in conn.execute("SELECT module, scope FROM role_scopes WHERE role_id = %s", (role_id,))}
        flags = [x["flag"] for x in conn.execute("SELECT flag FROM role_flags WHERE role_id = %s ORDER BY flag", (role_id,))]
        audit = conn.execute(
            """SELECT a.action, a.detail, a.at, e.full_name AS actor_name FROM permission_audit a
               LEFT JOIN employees e ON e.id = a.actor_id WHERE a.role_id = %s ORDER BY a.at DESC, a.id DESC LIMIT 20""",
            (role_id,),
        ).fetchall()
    if r["is_system"]:
        screens = {s: list(a) for s, a in SCREENS.items()}
        scopes = {m: "all" for m in SCOPED_MODULES}
        flags = list(FLAGS)
    return {"role": r, "screens": screens, "scopes": {m: scopes.get(m, "own") for m in SCOPED_MODULES},
            "flags": flags, "audit": audit}


def save_matrix(actor: str, role_id: str, screens: dict[str, list[str]], scopes: dict[str, str], flags: list[str]) -> dict:
    for s, acts in screens.items():
        if s not in SCREENS:
            raise Invalid(f"Màn hình không tồn tại: {s}")
        bad = set(acts) - set(SCREENS[s])
        if bad:
            raise Invalid(f"Hành động không áp dụng cho {s}: {', '.join(sorted(bad))}")
    for m, sc in scopes.items():
        if m not in SCOPED_MODULES or sc not in SCOPES:
            raise Invalid(f"Phạm vi không hợp lệ: {m}={sc}")
    if set(flags) - set(FLAGS):
        raise Invalid("Công tắc dữ liệu không hợp lệ")
    with db.pool().connection() as conn:
        if _role(conn, role_id)["is_system"]:
            raise Conflict("Nhóm Quản trị viên luôn có toàn quyền, không chỉnh được")
        before = get_matrix_conn(conn, role_id)
        conn.execute("DELETE FROM role_permissions WHERE role_id = %s", (role_id,))
        conn.execute("DELETE FROM role_scopes WHERE role_id = %s", (role_id,))
        conn.execute("DELETE FROM role_flags WHERE role_id = %s", (role_id,))
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO role_permissions (role_id, screen, action) VALUES (%s,%s,%s)",
                            [(role_id, s, a) for s, acts in screens.items() for a in sorted(set(acts))])
            cur.executemany("INSERT INTO role_scopes (role_id, module, scope) VALUES (%s,%s,%s)",
                            [(role_id, m, sc) for m, sc in scopes.items()])
            cur.executemany("INSERT INTO role_flags (role_id, flag) VALUES (%s,%s)", [(role_id, f) for f in sorted(set(flags))])
        after = get_matrix_conn(conn, role_id)
        _audit(conn, actor, role_id, "permissions", _diff(before, after))
    return get_matrix(role_id)


def get_matrix_conn(conn, role_id: str) -> dict:
    perms_ = {f"{x['screen']}:{x['action']}" for x in conn.execute("SELECT screen, action FROM role_permissions WHERE role_id = %s", (role_id,))}
    scopes = {x["module"]: x["scope"] for x in conn.execute("SELECT module, scope FROM role_scopes WHERE role_id = %s", (role_id,))}
    flags = {x["flag"] for x in conn.execute("SELECT flag FROM role_flags WHERE role_id = %s", (role_id,))}
    return {"perms": perms_, "scopes": scopes, "flags": flags}


def _diff(a: dict, b: dict) -> dict:
    return {
        "added": sorted(b["perms"] - a["perms"]),
        "removed": sorted(a["perms"] - b["perms"]),
        "scopes": {m: s for m, s in b["scopes"].items() if a["scopes"].get(m, "own") != s},
        "flags_added": sorted(b["flags"] - a["flags"]),
        "flags_removed": sorted(a["flags"] - b["flags"]),
    }
