import pytest
from psycopg.types.json import Jsonb

from app import db
from tests.test_rbac import client, reset, tok  # noqa: F401  (reset: autouse, khôi phục nhóm quyền)

Q = "/api/records/sales.quotations"


@pytest.fixture(autouse=True)
def restore_records():
    with db.pool().connection() as conn:
        recs = conn.execute("SELECT collection, id, code, data, owner_id FROM records").fetchall()
        brs = conn.execute("SELECT * FROM branches").fetchall()
        deps = conn.execute("SELECT * FROM departments").fetchall()
    yield
    with db.pool().connection() as conn:
        conn.execute("TRUNCATE records")
        for r in recs:
            conn.execute("INSERT INTO records (collection, id, code, data, owner_id) VALUES (%s, %s, %s, %s, %s)",
                         (r["collection"], r["id"], r["code"], Jsonb(r["data"]), r["owner_id"]))
        conn.execute("DELETE FROM departments WHERE code <> ALL(%s)", ([d["code"] for d in deps],))
        conn.execute("DELETE FROM branches WHERE code <> ALL(%s)", ([b["code"] for b in brs],))
        for d in deps:
            conn.execute("UPDATE departments SET name=%s, parent_code=%s, head=%s, status=%s WHERE code=%s",
                         (d["name"], d["parent_code"], d["head"], d["status"], d["code"]))


def sql(q, *a):
    with db.pool().connection() as conn:
        conn.execute(q, a)


def test_screen_permission_and_data_scope():
    r = client.post(Q, json={"customer": "KH A", "total": 5}, headers=tok("u3"))  # Sale, phạm vi Của tôi
    assert r.status_code == 201 and r.json()["code"].startswith("BG-")
    mine = r.json()["id"]
    assert mine in [x["id"] for x in client.get(Q, headers=tok("u3")).json()]
    assert mine not in [x["id"] for x in client.get(Q, headers=tok("test09")).json()]  # Sale khác phòng, chỉ thấy của mình
    assert mine in [x["id"] for x in client.get(Q, headers=tok("u2")).json()]  # Sale Lead PB-0001 thấy cả nhóm con PB-0004
    assert client.get(Q, headers=tok("test01")).status_code == 403  # KTV không có màn báo giá
    assert client.patch(f"{Q}/{mine}", json={"total": 9}, headers=tok("test09")).status_code == 404  # ngoài phạm vi
    assert client.delete(f"{Q}/{mine}", headers=tok("u3")).status_code == 403  # Sale không có quyền xoá
    assert client.patch(f"{Q}/{mine}", json={"total": 9}, headers=tok("u3")).json()["total"] == 9
    assert client.delete(f"{Q}/{mine}").status_code == 204  # admin
    assert client.get("/api/records/khong-co").status_code == 404


def test_codes_unique_and_generated():
    a = client.post(Q, json={"code": "BG-X1", "customer": "A"}).json()
    assert client.post(Q, json={"code": "BG-X1", "customer": "B"}).status_code == 409
    b = client.post(Q, json={"customer": "C"}).json()
    assert b["code"] != a["code"] and b["code"].startswith("BG-")
    assert client.patch(f"{Q}/{b['id']}", json={"code": "BG-X1"}).status_code == 409


def test_sensitive_fields_hidden_and_not_writable():
    sql("DELETE FROM role_flags WHERE role_id = 'ROLE-SALE' AND flag = 'see_customer_contact'")
    c = client.post("/api/records/crm.customers", json={"name": "KH", "phone": "0909"}, headers=tok("u3")).json()
    assert "phone" not in c
    full = [x for x in client.get("/api/records/crm.customers").json() if x["id"] == c["id"]][0]
    assert "phone" not in full  # Sale thiếu công tắc thì không ghi được SĐT
    client.patch(f"/api/records/crm.customers/{c['id']}", json={"phone": "0911"})
    client.patch(f"/api/records/crm.customers/{c['id']}", json={"phone": "0000", "name": "KH2"}, headers=tok("u3"))
    full = [x for x in client.get("/api/records/crm.customers").json() if x["id"] == c["id"]][0]
    assert full["phone"] == "0911" and full["name"] == "KH2"


def test_approve_only_changes_status():
    sql("INSERT INTO role_permissions VALUES ('ROLE-KTV', '/sales/quotations', 'view'), ('ROLE-KTV', '/sales/quotations', 'approve')")
    sql("INSERT INTO role_scopes VALUES ('ROLE-KTV', 'sales', 'all')")
    q = client.post(Q, json={"customer": "A", "status": "pending", "total": 1}).json()
    h = tok("test01")
    assert client.patch(f"{Q}/{q['id']}", json={"status": "accepted"}, headers=h).json()["status"] == "accepted"
    assert client.patch(f"{Q}/{q['id']}", json={"status": "x", "total": 2}, headers=h).status_code == 403


def test_org_crud_guards():
    h = tok("test01")
    assert client.post("/api/org/branches", json={"code": "B1", "name": "B"}, headers=h).status_code == 403
    assert client.post("/api/org/branches", json={"code": "B1", "name": "Chi nhánh", "manager": "u2"}).status_code == 201
    assert client.post("/api/org/branches", json={"code": "B1", "name": "X"}).status_code == 409
    r = client.post("/api/org/departments", json={"code": "D1", "name": "P1", "branch": "B1"})
    assert r.status_code == 201 and r.json()["status"] == "active" and r.json()["parent"] == ""
    assert client.post("/api/org/departments", json={"code": "D2", "name": "P2", "branch": "B1", "parent": "D1"}).status_code == 201
    assert client.patch("/api/org/departments/D1", json={"parent": "D2"}).status_code == 422  # vòng lặp
    assert client.post("/api/org/departments", json={"code": "D3", "name": "P", "branch": "NOPE"}).status_code == 422
    assert client.delete("/api/org/branches/B1").status_code == 409  # còn phòng ban
    assert client.delete("/api/org/departments/D1").status_code == 409  # còn phòng con
    client.post("/api/records/hr.employees", json={"full_name": "A", "department": "D2"})
    assert client.delete("/api/org/departments/D2").json()["detail"] == "Phòng ban đang có 1 nhân viên"
    assert client.patch("/api/org/departments/D2", json={"code": "D9"}).status_code == 409
    r = client.patch("/api/org/departments/D1", json={"code": "D1X", "head": "u2"})  # không ai trỏ tới mã D1 ngoài phòng con
    assert r.status_code == 409
    assert client.patch("/api/org/branches/B1", json={"name": "Đổi tên"}).json()["name"] == "Đổi tên"
    assert client.post("/api/org/departments", json={"name": "Tự sinh mã", "branch": "B1"}).json()["code"] == "PB-0005"
    assert any(d["code"] == "PB-0004" and d["parent"] == "PB-0001" for d in client.get("/api/org/departments", headers=h).json())
