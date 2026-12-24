"""Dữ liệu nghiệp vụ dạng bản ghi JSON theo bộ sưu tập; server kiểm quyền, phạm vi và ẩn trường nhạy cảm.

Luật nghiệp vụ chi tiết (tính tiền, ghi tồn kho…) vẫn ở frontend; ở đây chỉ bảo vệ ai được xem/sửa gì."""
from dataclasses import dataclass

import psycopg
from psycopg.types.json import Jsonb

from app import db, rbac
from app.rbac import Conflict, Invalid, NotFound

HR = tuple(s for s in rbac.SCREENS if s.startswith("/hr/"))
INV = tuple(s for s in rbac.SCREENS if s.startswith("/inventory/"))
ACC = tuple(s for s in rbac.SCREENS if s.startswith("/accounting/"))
APPROVE_FIELDS = {"status", "state"}  # người chỉ có quyền Duyệt được đổi các trường này
MAX_FIELDS = 100


@dataclass(frozen=True)
class Coll:
    screen: str  # màn chủ: quyền tạo/sửa/xoá
    prefix: str  # tiền tố mã tự sinh
    read: tuple[str, ...] = ()  # màn khác cũng được đọc (cùng nghiệp vụ)
    hidden: tuple[tuple[str, str], ...] = ()  # (công tắc, trường) bị ẩn khi thiếu công tắc


C = Coll
COLLECTIONS: dict[str, Coll] = {
    "crm.opportunities": C("/crm/kanban", "CH", ("/crm/analytics",)),
    "crm.customers": C("/crm/list", "KH", hidden=(("see_customer_contact", "phone"), ("see_customer_contact", "email"))),
    "crm.segments": C("/crm/segment", "QT"),
    "crm.activities": C("/crm/activities", "LH"),
    "crm.tickets": C("/crm/tickets", "TCK", hidden=(("see_customer_contact", "phone"),)),
    "sales.quotations": C("/sales/quotations", "BG", ("/sales/reports",)),
    "sales.orders": C("/sales/orders", "SO", ("/sales/quotations", "/sales/reports", "/inventory/overview")),
    "sales.contracts": C("/sales/contracts", "HD", ("/sales/reports",)),
    "sales.pricelists": C("/sales/pricelists", "BGIA", ("/sales/quotations",)),
    "purchase.plans": C("/purchase/plans", "PLAN"),
    "purchase.reqs": C("/purchase/reqs", "PR", ("/purchase/rfq", "/inventory/overview")),
    "purchase.rfq": C("/purchase/rfq", "RFQ", ("/purchase/reqs",), (("see_cost", "lowest_price"),)),
    "purchase.vendors": C("/purchase/vendors", "NCC", ("/purchase/evals",)),
    "purchase.orders": C("/purchase/orders", "PO", ("/purchase/rfq", "/inventory/overview", "/inventory/receipts")),
    "purchase.contracts": C("/purchase/contracts", "HDM"),
    "inventory.items": C("/inventory/items", "SKU", INV, (("see_cost", "cost"),)),
    "inventory.receipts": C("/inventory/receipts", "GR", INV + ("/purchase/orders",)),
    "inventory.issues": C("/inventory/issues", "GI", INV),
    "inventory.audits": C("/inventory/audits", "AUD", INV),
    "inventory.transfers": C("/inventory/transfers", "TRF", INV),
    "hr.attendance": C("/hr/timekeeping", "CC", ("/hr/payroll",)),
    "hr.overtimes": C("/hr/shifts", "OT", ("/hr/payroll",)),
    "hr.employees": C("/hr/employees", "NV", HR, (("see_salary", "base_salary"),)),
    "hr.leaves": C("/hr/leaves", "NP", ("/hr/payroll",)),
    "hr.formulas": C("/hr/salary-formula", "CT", ("/hr/payroll",)),
    "hr.payroll": C("/hr/payroll", "BL", hidden=(("see_salary", "base"), ("see_salary", "bonus"))),
    "hr.campaigns": C("/hr/recruitment", "TD"),
    "hr.kpis": C("/hr/kpi", "KPI"),
    "accounting.receivables": C("/accounting/receivables", "AR", ACC),
    "accounting.payables": C("/accounting/payables", "AP", ACC),
    "accounting.invoices": C("/accounting/invoices", "HDDT", ACC),
    "accounting.ledger": C("/accounting/ledger", "BT", ACC),
    "accounting.cash": C("/accounting/cashflow", "PT", ACC),
    "settings.positions": C("/settings/positions", "VT", ("/hr/employees", "/settings/departments")),
    "settings.company": C("/settings/company", "CTY"),
}


def _coll(name: str) -> Coll:
    if name not in COLLECTIONS:
        raise NotFound
    return COLLECTIONS[name]


def _module(name: str) -> str | None:
    m = name.split(".")[0]
    return m if m in rbac.SCOPED_MODULES else None


def _can_read(p: rbac.Perms, c: Coll) -> bool:
    return any(p.can(s) for s in (c.screen, *c.read))


def _out(p: rbac.Perms, c: Coll, r: dict) -> dict:
    data = dict(r["data"])
    for flag, f in c.hidden:
        if not p.admin and flag not in p.flags:
            data.pop(f, None)
    return {**data, "id": str(r["id"]), "code": r["code"]}


def _clean(p: rbac.Perms, c: Coll, body: dict) -> tuple[str | None, dict]:
    if not isinstance(body, dict) or len(body) > MAX_FIELDS or not all(isinstance(k, str) for k in body):
        raise Invalid("Dữ liệu không hợp lệ")
    data = {k: v for k, v in body.items() if k not in ("id", "code")}
    for flag, f in c.hidden:  # thiếu công tắc thì không được ghi trường bị ẩn
        if not p.admin and flag not in p.flags:
            data.pop(f, None)
    code = body.get("code")
    if code is not None and not isinstance(code, str):
        raise Invalid("Mã không hợp lệ")
    return (code or "").strip() or None, data  # mã rỗng: tạo thì tự sinh, sửa thì giữ mã cũ


def _scope_sql(conn, p: rbac.Perms, name: str) -> tuple[str, list]:
    m = _module(name)
    ids = rbac.visible_ids(conn, p, m) if m else None
    return ("", []) if ids is None else (" AND owner_id = ANY(%s)", [ids])


def _row(conn, p: rbac.Perms, name: str, rid: str) -> dict:
    if not rid.isdigit():
        raise NotFound
    extra, args = _scope_sql(conn, p, name)
    r = conn.execute(f"SELECT * FROM records WHERE collection = %s AND id = %s{extra}", [name, int(rid), *args]).fetchone()
    if r is None:
        raise NotFound
    return r


def list_records(user_id: str, name: str) -> list[dict]:
    c = _coll(name)
    with db.pool().connection() as conn:
        p = rbac.load(conn, user_id)
        if not _can_read(p, c):
            raise rbac.Forbidden("Bạn không có quyền xem dữ liệu này")
        extra, args = _scope_sql(conn, p, name)
        rows = conn.execute(f"SELECT * FROM records WHERE collection = %s{extra} ORDER BY id", [name, *args]).fetchall()
        return [_out(p, c, r) for r in rows]


def _next_code(conn, name: str, prefix: str) -> str:
    n = conn.execute(
        r"SELECT COALESCE(MAX((substring(code from '(\d+)$'))::bigint), 0) AS n FROM records WHERE collection = %s", (name,)
    ).fetchone()["n"]
    while True:
        n += 1
        code = f"{prefix}-{n:04d}"
        if not conn.execute("SELECT 1 FROM records WHERE collection = %s AND code = %s", (name, code)).fetchone():
            return code


def _dup(fn):
    try:
        return fn()
    except psycopg.errors.UniqueViolation:
        raise Conflict("Mã đã tồn tại")


def create(user_id: str, name: str, body: dict) -> dict:
    c = _coll(name)
    with db.pool().connection() as conn, conn.transaction():
        p = rbac.load(conn, user_id)
        p.require(c.screen, "create")
        code, data = _clean(p, c, body)
        conn.execute("SELECT pg_advisory_xact_lock(727002, hashtext(%s))", (name,))  # mã tự sinh không trùng khi tạo đồng thời
        code = code or _next_code(conn, name, c.prefix)
        r = _dup(lambda: conn.execute(
            "INSERT INTO records (collection, code, data, owner_id) VALUES (%s, %s, %s, %s) RETURNING *",
            (name, code, Jsonb(data), user_id),
        ).fetchone())
        return _out(p, c, r)


def update(user_id: str, name: str, rid: str, body: dict) -> dict:
    c = _coll(name)
    with db.pool().connection() as conn, conn.transaction():
        p = rbac.load(conn, user_id)
        if not p.can(c.screen, "edit"):
            if not (p.can(c.screen, "approve") and set(body) <= APPROVE_FIELDS | {"id"}):
                p.require(c.screen, "edit")
        cur = _row(conn, p, name, rid)
        code, data = _clean(p, c, body)
        r = _dup(lambda: conn.execute(
            "UPDATE records SET code = %s, data = data || %s, updated_at = now() WHERE id = %s RETURNING *",
            (code or cur["code"], Jsonb(data), cur["id"]),
        ).fetchone())
        return _out(p, c, r)


def delete(user_id: str, name: str, rid: str) -> None:
    c = _coll(name)
    with db.pool().connection() as conn, conn.transaction():
        p = rbac.load(conn, user_id)
        p.require(c.screen, "delete")
        conn.execute("DELETE FROM records WHERE id = %s", (_row(conn, p, name, rid)["id"],))


def uses_department(conn, code: str) -> str | None:
    """Lý do không xoá/đổi mã được phòng ban vì dữ liệu nghiệp vụ còn trỏ tới (None nếu không còn)."""
    q = "SELECT count(*) AS n FROM records WHERE collection = %s AND data->>%s = %s"
    if n := conn.execute(q, ("hr.employees", "department", code)).fetchone()["n"]:
        return f"Phòng ban đang có {n} nhân viên"
    if n := conn.execute(q, ("settings.positions", "department", code)).fetchone()["n"]:
        return f"Phòng ban đang có {n} vị trí công việc"
    n = conn.execute(
        "SELECT count(*) AS n FROM records WHERE collection = 'hr.formulas' AND %s = ANY(string_to_array(data->>'departments', ','))",
        (code,),
    ).fetchone()["n"]
    return f"Phòng ban đang dùng trong {n} công thức lương" if n else None
