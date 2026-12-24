import re
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import auth, db, rbac, store
from app.main import app

client = TestClient(app)


def tok(user_id):
    t = "tok-" + user_id
    auth._tokens[t] = (user_id, store.now() + auth.TOKEN_TTL)
    return {"Authorization": "Bearer " + t}


@pytest.fixture(autouse=True)
def reset():
    """Đưa nhóm quyền, tài khoản về như seed sau mỗi test."""
    with db.pool().connection() as conn:
        snap = {t: conn.execute(f"SELECT * FROM {t}").fetchall() for t in ("role_permissions", "role_scopes", "role_flags", "user_roles")}
        roles = conn.execute("SELECT * FROM roles").fetchall()
        emps = conn.execute("SELECT id, full_name, username, department_code, active FROM employees").fetchall()
    client.headers.update(tok("u1"))
    yield
    with db.pool().connection() as conn:
        conn.execute("TRUNCATE role_permissions, role_scopes, role_flags, user_roles, permission_audit")
        conn.execute("DELETE FROM employees WHERE id <> ALL(%s)", ([e["id"] for e in emps],))
        conn.execute("DELETE FROM roles WHERE id <> ALL(%s)", ([r["id"] for r in roles],))
        for e in emps:
            conn.execute("UPDATE employees SET full_name=%s, username=%s, department_code=%s, active=%s WHERE id=%s",
                         (e["full_name"], e["username"], e["department_code"], e["active"], e["id"]))
        for t, rows in snap.items():
            for r in rows:
                cols = list(r)
                conn.execute(f"INSERT INTO {t} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", list(r.values()))


def test_catalog_matches_web_menu():
    menu = (Path(__file__).resolve().parents[2] / "frontend/src/menu.ts").read_text()
    paths = set(re.findall(r"leaf\('(/[^']+)'", menu))
    assert paths == set(rbac.SCREENS)


def test_login_from_db_and_locked_account():
    assert client.post("/api/auth/login", json={"username": "TEST01", "password": "test123"}).status_code == 200
    assert client.post("/api/auth/login", json={"username": "test01", "password": "sai"}).status_code == 401
    h = tok("test01")
    assert client.get("/api/dashboard", headers=h).status_code == 200
    r = client.patch("/api/accounts/test01", json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False
    assert client.get("/api/dashboard", headers=h).status_code == 401  # token cũ bị chặn ngay
    assert client.post("/api/auth/login", json={"username": "test01", "password": "test123"}).status_code == 401


def test_my_permissions_union_and_widest_scope():
    p = client.get("/api/me/permissions", headers=tok("u3")).json()  # Sale
    assert p["admin"] is False and p["scopes"]["crm"] == "own"
    assert "/settings/roles" not in p["screens"] and set(p["screens"]["/crm/inbox"]) == {"view", "edit"}
    # thêm nhóm Thủ kho: quyền cộng dồn
    client.patch("/api/accounts/u3", json={"role_ids": ["ROLE-SALE", "ROLE-SALE-LEAD"]})
    p = client.get("/api/me/permissions", headers=tok("u3")).json()
    assert p["scopes"]["crm"] == "department" and "approve" in p["screens"]["/crm/inbox"]
    a = client.get("/api/me/permissions").json()
    assert a["admin"] is True and a["scopes"]["hr"] == "all"


def test_forbidden_without_permission():
    h = tok("test01")  # KTV: không có Hộp thư, không quản lý nhóm quyền
    assert client.get("/api/inbox/conversations", headers=h).status_code == 403
    assert client.get("/api/roles", headers=h).status_code == 403
    assert client.put("/api/roles/ROLE-KTV/permissions", headers=h, json={"screens": {}}).status_code == 403
    assert client.get("/api/tasks", headers=h, params={"scope": "assigned_to_me"}).status_code == 200


def test_matrix_save_validate_audit_and_system_role():
    m = client.get("/api/roles/ROLE-KTV/permissions").json()
    assert m["role"]["user_count"] == 11 and m["scopes"]["hr"] == "own"
    body = {"screens": {"/hr/timekeeping": ["view", "approve"], "/dashboard": ["view"]}, "scopes": {"hr": "department"}, "flags": ["see_salary"]}
    r = client.put("/api/roles/ROLE-KTV/permissions", json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["screens"] == {"/dashboard": ["view"], "/hr/timekeeping": ["approve", "view"]} and out["flags"] == ["see_salary"]
    a = out["audit"][0]
    assert a["action"] == "permissions" and "/hr/timekeeping:approve" in a["detail"]["added"] and "/tasks:view" in a["detail"]["removed"]
    assert client.get("/api/me/permissions", headers=tok("test01")).json()["scopes"]["hr"] == "department"
    for bad in ({"screens": {"/nope": ["view"]}}, {"screens": {"/dashboard": ["delete"]}}, {"screens": {}, "scopes": {"settings": "all"}},
                {"screens": {}, "flags": ["x"]}):
        assert client.put("/api/roles/ROLE-KTV/permissions", json=bad).status_code == 422, bad
    assert client.put("/api/roles/ROLE-ADMIN/permissions", json={"screens": {}}).status_code == 409
    assert client.get("/api/roles/ROLE-ADMIN/permissions").json()["scopes"]["crm"] == "all"


def test_role_crud():
    r = client.post("/api/roles", json={"name": "Giám sát công trình", "description": "x"})
    assert r.status_code == 201 and r.json()["id"].startswith("ROLE-")
    rid = r.json()["id"]
    assert client.post("/api/roles", json={"id": rid, "name": "trùng"}).status_code == 409
    assert client.patch(f"/api/roles/{rid}", json={"name": "Giám sát"}).json()["name"] == "Giám sát"
    assert client.delete("/api/roles/ROLE-KTV").status_code == 409  # đang gán
    assert client.delete("/api/roles/ROLE-ADMIN").status_code == 409
    assert client.delete(f"/api/roles/{rid}").status_code == 204


def test_accounts_crud_and_keep_one_admin():
    r = client.post("/api/accounts", json={"full_name": "KTV Mới", "username": "ktv.moi", "password": "matkhau1",
                                           "department_code": "PB-KT", "role_ids": ["ROLE-KTV"]})
    assert r.status_code == 201, r.text
    acc = r.json()
    assert acc["branch_code"] == "HCM-TD" and acc["role_ids"] == ["ROLE-KTV"]
    assert client.post("/api/auth/login", json={"username": "ktv.moi", "password": "matkhau1"}).status_code == 200
    assert client.post("/api/accounts", json={"full_name": "x", "username": "KTV.MOI", "password": "matkhau1"}).status_code == 409
    assert client.post("/api/accounts", json={"full_name": "x", "username": "y.y", "password": "matkhau1", "department_code": "PB-X"}).status_code == 422
    assert client.patch(f"/api/accounts/{acc['id']}", json={"password": "doimk22"}).status_code == 200
    assert client.post("/api/auth/login", json={"username": "ktv.moi", "password": "doimk22"}).status_code == 200
    assert client.delete(f"/api/accounts/{acc['id']}").status_code == 204
    # u1 là admin duy nhất
    r = client.patch("/api/accounts/u1", json={"role_ids": ["ROLE-SALE"]})
    assert r.status_code == 409 and "Quản trị viên" in r.json()["detail"]
    assert client.patch("/api/accounts/u1", json={"active": False}).status_code == 409
    assert "ROLE-ADMIN" in client.get("/api/accounts").json()[[a["id"] for a in client.get("/api/accounts").json()].index("u1")]["role_ids"]


def test_delete_account_with_data_refused():
    client.post("/api/tasks", json={"title": "Việc", "assignee_id": "test02"})
    r = client.delete("/api/accounts/test02")
    assert r.status_code == 409 and "Đã khoá" in r.json()["detail"]


def test_hr_scope_on_attendance_and_assignments():
    with db.pool().connection() as conn:
        for e in ("test01", "test02", "test06"):
            conn.execute("INSERT INTO site_assignments (employee_id, site_id, date_from) VALUES (%s, 1, %s)", (e, date(2026, 1, 1)))
    def who(h):
        return {a["employee"]["id"] for a in client.get("/api/site-assignments", headers=h).json()}
    assert who(tok("test01")) == {"test01"}  # KTV: của tôi
    client.put("/api/roles/ROLE-KTV/permissions", json={"screens": {"/hr/work-sites": ["view"], "/hr/timekeeping": ["view"]}, "scopes": {"hr": "department"}})
    assert who(tok("test01")) == {"test01", "test02"}  # cùng Phòng Kỹ Thuật, không thấy test06 (Hà Nội)
    client.put("/api/roles/ROLE-KTV/permissions", json={"screens": {"/hr/work-sites": ["view"]}, "scopes": {"hr": "all"}})
    assert who(tok("test01")) >= {"test01", "test02", "test06"}
    # không có quyền tạo phân công
    r = client.post("/api/site-assignments", headers=tok("test01"), json={"employee_id": "test02", "site_id": 1, "date_from": "2026-01-10"})
    assert r.status_code == 403


def test_crm_scope_on_inbox():
    def conv(name, assignees):
        c = client.post("/api/inbox/simulate", json={"channel": "zalo", "customer_name": name, "body": "chào"}).json()
        client.patch(f"/api/inbox/conversations/{c['id']}", json={"assignee_ids": assignees})
        return c["id"]
    a = conv("Khách A", ["u3"])        # u3: Nhóm Sales B2B (con của Phòng Kinh Doanh)
    b = conv("Khách B", ["test09"])    # test09: Phòng Kinh Doanh
    c = conv("Khách C", [])            # chưa giao
    d = conv("Khách D", ["test13"])    # Kho vận
    def seen(user):
        return {x["id"] for x in client.get("/api/inbox/conversations", headers=tok(user)).json()}
    assert seen("u3") == {a}                    # Sale: của tôi
    assert seen("u2") == {a, b, c}              # Trưởng nhóm: phòng ban + phòng con + chưa giao
    assert seen("u1") >= {a, b, c, d}
    assert client.get(f"/api/inbox/conversations/{b}", headers=tok("u3")).status_code == 404
    assert client.post(f"/api/inbox/conversations/{a}/messages", headers=tok("u3"), json={"body": "dạ"}).status_code == 201
