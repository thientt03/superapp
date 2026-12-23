
import pytest

from tests.test_attendance import JPEG, at, body, client, set_now, token_for

# fixture reset của test_attendance (autouse) không áp dụng sang file này, nên dựng lại ở đây
from app import auth, db


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    auth._tokens.clear()
    set_now(monkeypatch, at(10, 0))  # 2026-01-10 10:00
    client.headers.update(token_for("u1"))
    with db.pool().connection() as conn:
        for emp in ("u1", "u2"):
            conn.execute(
                "INSERT INTO site_assignments (employee_id, site_id, date_from) VALUES (%s, 1, '2026-01-01')", (emp,)
            )
    yield


def ex(**kw):
    return {"work_date": "2026-01-09", "kind": "both", "check_in": "08:15", "check_out": "17:30",
            "location": "field", "site_id": 1, "reason": "Điện thoại hỏng màn hình", "photos": [JPEG], **kw}


def test_create_approve_writes_logs():
    r = client.post("/api/attendance/explanations", json=ex(photos=[JPEG, JPEG]), headers=token_for("u2"))
    assert r.status_code == 201, r.text
    x = r.json()
    assert x["status"] == "pending" and x["photo_count"] == 2 and x["site_name"].startswith("Công trình mẫu")
    # nhân viên chỉ thấy của mình, admin thấy hết
    assert client.get("/api/attendance/explanations").json()[0]["id"] == x["id"]
    assert client.get("/api/attendance/explanations", headers=token_for("u2")).json()[0]["id"] == x["id"]
    assert client.get("/api/attendance/explanations?status=approved").json() == []
    assert client.get("/api/attendance/explanations?mine=true").json() == []  # admin u1 chưa gửi gì
    mine = client.get("/api/site-assignments?mine=true").json()
    assert {a["employee"]["id"] for a in mine} == {"u1"}

    assert client.post(f"/api/attendance/explanations/{x['id']}/approve", json={}, headers=token_for("u2")).status_code == 403
    r = client.post(f"/api/attendance/explanations/{x['id']}/approve", json={"note": "OK"})
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["reviewer_name"]
    assert client.post(f"/api/attendance/explanations/{x['id']}/approve", json={}).status_code == 409

    days = client.get("/api/attendance?date_from=2026-01-09&date_to=2026-01-09").json()
    d = next(d for d in days if d["employee"]["id"] == "u2")
    assert d["check_in"]["at"] == "08:15" and d["check_out"]["at"] == "17:30"
    assert d["check_in"]["explained"] is True and d["check_in"]["distance_m"] is None
    assert d["late_minutes"] == 15 and d["overtime_minutes"] == 30
    # lượt chấm từ giải trình không có ảnh selfie
    assert client.get(f"/api/attendance/photos/{d['check_in']['id']}").status_code == 404


def test_reject_requires_note_and_writes_nothing():
    xid = client.post("/api/attendance/explanations", json=ex()).json()["id"]
    assert client.post(f"/api/attendance/explanations/{xid}/reject", json={}).status_code == 422
    r = client.post(f"/api/attendance/explanations/{xid}/reject", json={"note": "Ảnh không rõ"})
    assert r.json()["status"] == "rejected" and r.json()["review_note"] == "Ảnh không rõ"
    assert client.get("/api/attendance?date_from=2026-01-09&date_to=2026-01-09").json() == []
    # bị từ chối thì được gửi lại
    assert client.post("/api/attendance/explanations", json=ex()).status_code == 201


@pytest.mark.parametrize("kw,code,msg", [
    ({"work_date": "2026-01-11"}, 422, "tương lai"),
    ({"work_date": "2026-01-02"}, 422, "7 ngày"),
    ({"work_date": "2026-01-10", "check_out": "11:00"}, 422, "tương lai"),
    ({"check_in": "18:00"}, 422, "Giờ ra phải sau"),
    ({"kind": "in", "check_in": None}, 422, "giờ vào"),
    ({"check_in": "25:00"}, 422, ""),
    ({"site_id": 999}, 422, "không được phân công"),
    ({"photos": []}, 422, "ngoài công ty phải có"),
    ({"location": "home"}, 422, ""),
    ({"photos": [JPEG] * 4}, 422, ""),
    ({"photos": ["bm90IGpwZWc="]}, 422, "JPEG"),
    ({"reason": "abc"}, 422, ""),
    ({"kind": "out"}, 409, "chưa có giờ vào"),
])
def test_validation(kw, code, msg):
    r = client.post("/api/attendance/explanations", json=ex(**kw))
    assert r.status_code == code, r.text
    assert msg in str(r.json()["detail"])


def test_conflicts_with_real_check_and_duplicates(monkeypatch):
    assert client.post("/api/attendance/explanations", json=ex()).status_code == 201
    assert client.post("/api/attendance/explanations", json=ex()).status_code == 409  # đã có 1 đang chờ

    # hôm nay đã chấm vào thật thì chỉ giải trình giờ ra
    set_now(monkeypatch, at(8, 5))
    assert client.post("/api/attendance/check-in", json=body()).status_code == 200
    set_now(monkeypatch, at(18, 0))
    today = {"work_date": "2026-01-10", "check_in": "08:00", "check_out": "17:00"}
    assert "đã có giờ vào" in client.post("/api/attendance/explanations", json=ex(**today)).json()["detail"]
    xid = client.post("/api/attendance/explanations", json=ex(**today, kind="out")).json()["id"]
    # trong lúc chờ duyệt KTV lại chấm ra được → duyệt bị chặn, không ghi trùng
    assert client.post("/api/attendance/check-out", json=body()).status_code == 200
    assert client.post(f"/api/attendance/explanations/{xid}/approve", json={}).status_code == 409


def test_photo_access():
    xid = client.post("/api/attendance/explanations", json=ex(), headers=token_for("u2")).json()["id"]
    assert client.get(f"/api/attendance/explanations/{xid}/photos/0", headers=token_for("u2")).status_code == 200
    assert client.get(f"/api/attendance/explanations/{xid}/photos/0").status_code == 200  # admin
    assert client.get(f"/api/attendance/explanations/{xid}/photos/1").status_code == 404
    assert client.get(f"/api/attendance/explanations/{xid}/photos/0", headers=token_for("u3")).status_code == 404


def test_office_explanation_no_site_photo_optional():
    # nhân viên văn phòng không có phân công điểm vẫn giải trình được
    with db.pool().connection() as conn:
        conn.execute("DELETE FROM site_assignments WHERE employee_id = 'u3'")
    body = ex(location="office", site_id=1, photos=[], reason="Quên chấm công buổi sáng")
    r = client.post("/api/attendance/explanations", json=body, headers=token_for("u3"))
    assert r.status_code == 201, r.text
    x = r.json()
    assert x["location"] == "office" and x["site_id"] is None and x["site_name"] is None and x["photo_count"] == 0
    assert client.post(f"/api/attendance/explanations/{x['id']}/approve", json={}).status_code == 200
    d = client.get("/api/attendance?date_from=2026-01-09&date_to=2026-01-09").json()[0]
    assert d["employee"]["id"] == "u3" and d["check_in"]["site_name"] == "Tại công ty" and d["check_in"]["explained"]


def test_field_without_assignment_allowed_without_site():
    with db.pool().connection() as conn:
        conn.execute("DELETE FROM site_assignments WHERE employee_id = 'u3'")
    r = client.post("/api/attendance/explanations", json=ex(site_id=None), headers=token_for("u3"))
    assert r.status_code == 201 and r.json()["site_name"] is None
    # có chọn điểm thì điểm phải được giao
    assert client.post("/api/attendance/explanations", json=ex(work_date="2026-01-08"), headers=token_for("u3")).status_code == 422
