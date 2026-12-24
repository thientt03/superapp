import base64
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import attendance, auth, db, store
from app.main import app

client = TestClient(app)
anon = TestClient(app)
JPEG = base64.b64encode(b"\xff\xd8\xff\xe0" + b"x" * 100).decode()
SITE = (10.7769, 106.7009)  # điểm seed id=1, bán kính 200 m


def at(h, m=0, days=0):
    return datetime(2026, 1, 10, h, m, tzinfo=store.TZ) + timedelta(days=days)


def set_now(monkeypatch, t):
    monkeypatch.setattr(store, "now", lambda: t)


def token_for(user_id):
    t = "tok-" + user_id
    auth._tokens[t] = (user_id, store.now() + auth.TOKEN_TTL)
    return {"Authorization": "Bearer " + t}


def assign(emp, site=1, start="2026-01-01", end=None):
    with db.pool().connection() as conn:
        conn.execute(
            "INSERT INTO site_assignments (employee_id, site_id, date_from, date_to) VALUES (%s,%s,%s,%s)",
            (emp, site, start, end),
        )


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    auth._tokens.clear()
    set_now(monkeypatch, at(8, 5))
    client.headers.update(token_for("u1"))
    assign("u1")
    assign("u2")
    yield
    auth._tokens.clear()


DEV = "phone-aaaaaaaaaaaaaaaa"


def body(lat=SITE[0], lng=SITE[1], **kw):
    return {"lat": lat, "lng": lng, "accuracy_m": 10, "photo": JPEG, "device": "test", "device_id": DEV, **kw}


def test_distance():
    # 0.001 độ vĩ ≈ 111 m
    assert 110 < attendance.distance_m(10.0, 106.0, 10.001, 106.0) < 112
    assert attendance.distance_m(*SITE, *SITE) == 0


def test_check_in_out_late_and_overtime(monkeypatch):
    r = client.post("/api/attendance/check-in", json=body())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["check_in"]["at"] == "08:05" and d["check_in"]["site_name"].startswith("Công trình mẫu")
    assert d["late_minutes"] == 5 and d["check_out"] is None
    assert client.get("/api/dashboard").json()["attendance"]["checked_in_at"] == "08:05"

    set_now(monkeypatch, at(18, 30))
    d = client.post("/api/attendance/check-out", json=body(lat=SITE[0] + 0.001)).json()
    assert d["check_out"]["at"] == "18:30" and 100 < d["check_out"]["distance_m"] < 120
    assert d["overtime_minutes"] == 90
    assert client.get("/api/dashboard").json()["attendance"]["checked_out_at"] == "18:30"


def test_outside_radius_rejected():
    r = client.post("/api/attendance/check-in", json=body(lat=SITE[0] + 0.003))  # ~333 m
    assert r.status_code == 422
    assert "ngoài bán kính cho phép 200 m" in r.json()["detail"]


@pytest.mark.parametrize("kw,msg", [
    ({"is_mocked": True}, "giả lập"),
    ({"accuracy_m": 80}, "chưa đủ chính xác"),
    ({"photo": base64.b64encode(b"GIF89a").decode()}, "JPEG"),
    ({"photo": "không phải base64"}, "Ảnh không hợp lệ"),
])
def test_anti_spoof_and_photo_checks(kw, msg):
    r = client.post("/api/attendance/check-in", json=body(**kw))
    assert r.status_code == 422 and msg in r.json()["detail"]


def test_bad_coordinates_422():
    assert client.post("/api/attendance/check-in", json=body(lat=91)).status_code == 422
    assert client.post("/api/attendance/check-in", json={**body(), "photo": ""}).status_code == 422


def test_double_and_out_without_in_409():
    r = client.post("/api/attendance/check-out", json=body())
    assert r.status_code == 409 and r.json()["detail"] == "Bạn chưa chấm vào hôm nay"
    client.post("/api/attendance/check-in", json=body())
    r = client.post("/api/attendance/check-in", json=body())
    assert r.status_code == 409 and r.json()["detail"] == "Bạn đã chấm vào hôm nay"


def test_unauth_401():
    assert anon.post("/api/attendance/check-in", json=body()).status_code == 401


def test_new_day_resets(monkeypatch):
    client.post("/api/attendance/check-in", json=body())
    set_now(monkeypatch, at(7, 50, days=1))
    client.headers.update(token_for("u1"))
    assert client.get("/api/dashboard").json()["attendance"]["checked_in_at"] is None
    assert client.post("/api/attendance/check-in", json=body()).json()["late_minutes"] == 0


def test_history_month_and_admin_list(monkeypatch):
    client.post("/api/attendance/check-in", json=body())
    u2 = token_for("u2")
    client.post("/api/attendance/check-in", json=body(), headers=u2)
    mine = client.get("/api/attendance/me", params={"month": "2026-01"}).json()
    assert [d["employee"]["id"] for d in mine] == ["u1"]
    assert client.get("/api/attendance/me", params={"month": "2026-02"}).json() == []
    assert client.get("/api/attendance/me", params={"month": "xx"}).status_code == 422

    all_ = client.get("/api/attendance", params={"date_from": "2026-01-10"}).json()
    assert {d["employee"]["id"] for d in all_} == {"u1", "u2"}
    assert client.get("/api/attendance", headers=u2).status_code == 403
    assert client.get("/api/attendance", params={"date_from": "2026-01-10", "date_to": "2026-05-10"}).status_code == 422


def test_photo_access():
    log_id = client.post("/api/attendance/check-in", json=body()).json()["check_in"]["id"]
    r = client.get(f"/api/attendance/photos/{log_id}")
    assert r.status_code == 200 and r.content.startswith(b"\xff\xd8\xff")
    # nhân viên khác không xem được ảnh của người khác
    assert client.get(f"/api/attendance/photos/{log_id}", headers=token_for("u2")).status_code == 404
    assert client.get("/api/attendance/photos/99999").status_code == 404


def test_work_sites_admin_only():
    new = {"name": "Nhà máy KH Bình Dương", "lat": 11.0, "lng": 106.6, "radius_m": 300}
    assert client.post("/api/work-sites", json=new, headers=token_for("u2")).status_code == 403
    r = client.post("/api/work-sites", json=new)
    assert r.status_code == 201
    site = r.json()
    assert site["radius_m"] == 300 and site["active"] is True

    r = client.patch(f"/api/work-sites/{site['id']}", json={"active": False, "radius_m": 500})
    assert r.json()["active"] is False and r.json()["radius_m"] == 500
    assert client.patch(f"/api/work-sites/{site['id']}", json={"name": None}).status_code == 422
    assert client.patch(f"/api/work-sites/{site['id']}", json={}).status_code == 422
    assert client.patch("/api/work-sites/99999", json={"active": False}).status_code == 404
    assert client.post("/api/work-sites", json={**new, "radius_m": 5}).status_code == 422
    names = [s["name"] for s in client.get("/api/work-sites").json()]
    assert "Nhà máy KH Bình Dương" in names


def test_check_in_at_inactive_site_rejected():
    with db.pool().connection() as conn:
        conn.execute("UPDATE work_sites SET active = false WHERE id = 1")
    try:
        r = client.post("/api/attendance/check-in", json=body())
        assert r.status_code == 422
    finally:
        with db.pool().connection() as conn:
            conn.execute("UPDATE work_sites SET active = true WHERE id = 1")


def test_only_assigned_site_counts():
    with db.pool().connection() as conn:
        conn.execute("TRUNCATE site_assignments")
    r = client.post("/api/attendance/check-in", json=body())
    assert r.status_code == 422 and "chưa được phân công" in r.json()["detail"]
    # phân công đã hết hạn thì không tính
    assign("u1", start="2025-12-01", end="2026-01-09")
    assert client.post("/api/attendance/check-in", json=body()).status_code == 422
    # đứng trong bán kính điểm KHÔNG được phân công -> từ chối
    far = client.post("/api/work-sites", json={"name": "KH khác", "lat": 11.0, "lng": 106.6}).json()
    assign("u1", site=far["id"])
    r = client.post("/api/attendance/check-in", json=body())
    assert r.status_code == 422 and "KH khác" in r.json()["detail"]
    assert client.get("/api/dashboard").json()["attendance"]["sites_today"] == ["KH khác"]


def test_check_in_first_customer_check_out_last_customer(monkeypatch):
    b = client.post("/api/work-sites", json={"name": "KH B", "lat": 10.8, "lng": 106.7}).json()
    assign("u1", site=b["id"])
    assert client.post("/api/attendance/check-in", json=body()).status_code == 200
    set_now(monkeypatch, at(17, 0))
    d = client.post("/api/attendance/check-out", json=body(lat=10.8, lng=106.7)).json()
    assert d["check_in"]["site_name"].startswith("Công trình mẫu") and d["check_out"]["site_name"] == "KH B"
    assert d["overtime_minutes"] == 0


def test_assignment_api():
    u2 = token_for("u2")
    new = {"employee_id": "u3", "site_id": 1, "date_from": "2026-01-10", "date_to": "2026-01-12"}
    assert client.post("/api/site-assignments", json=new, headers=u2).status_code == 403
    r = client.post("/api/site-assignments", json=new)
    assert r.status_code == 201
    a = r.json()
    assert a["employee"]["id"] == "u3" and a["date_to"] == "2026-01-12"
    assert client.post("/api/site-assignments", json={**new, "employee_id": "nobody"}).status_code == 422
    assert client.post("/api/site-assignments", json={**new, "site_id": 99999}).status_code == 422
    assert client.post("/api/site-assignments", json={**new, "date_to": "2026-01-01"}).status_code == 422

    assert {x["employee"]["id"] for x in client.get("/api/site-assignments", params={"day": "2026-01-13"}).json()} == {"u1", "u2"}
    # nhân viên chỉ thấy phân công của mình
    assert {x["employee"]["id"] for x in client.get("/api/site-assignments", headers=u2).json()} == {"u2"}
    assert client.delete(f"/api/site-assignments/{a['id']}", headers=u2).status_code == 403
    assert client.delete(f"/api/site-assignments/{a['id']}").status_code == 204
    assert client.delete(f"/api/site-assignments/{a['id']}").status_code == 404


def test_delete_site_keeps_history():
    sid = client.post("/api/work-sites", json={"name": "Điểm tạm", "lat": 11.0, "lng": 106.6, "radius_m": 300}).json()["id"]
    assign("u2", site=sid)
    assert client.delete(f"/api/work-sites/{sid}", headers=token_for("u2")).status_code == 403
    assert client.delete(f"/api/work-sites/{sid}").status_code == 204
    assert all(s["id"] != sid for s in client.get("/api/work-sites").json())
    with db.pool().connection() as conn:
        assert conn.execute("SELECT 1 FROM site_assignments WHERE site_id = %s", (sid,)).fetchone() is None
    assert client.delete(f"/api/work-sites/{sid}").status_code == 404

    assert client.post("/api/attendance/check-in", json=body()).status_code == 200
    r = client.delete("/api/work-sites/1")
    assert r.status_code == 409 and "Đang sử dụng" in r.json()["detail"]
    assert any(s["id"] == 1 for s in client.get("/api/work-sites").json())


def test_site_map_url_saved_and_validated():
    link = "https://maps.app.goo.gl/abc123"
    new = {"name": "Có link", "lat": 11.0, "lng": 106.6, "map_url": link}
    site = client.post("/api/work-sites", json=new).json()
    assert site["map_url"] == link
    r = client.patch(f"/api/work-sites/{site['id']}", json={"map_url": "https://www.google.com/maps/@1,2"})
    assert r.json()["map_url"] == "https://www.google.com/maps/@1,2"
    assert client.post("/api/work-sites", json={**new, "map_url": "javascript:alert(1)"}).status_code == 422


def test_device_binding():
    other = "phone-bbbbbbbbbbbbbbbb"
    # lượt chấm lỗi (ngoài bán kính) không gắn máy
    assert client.post("/api/attendance/check-in", json=body(lat=SITE[0] + 0.01, device_id=other)).status_code == 422
    assert client.get("/api/employee-devices").json() == []
    # lượt chấm đầu thành công gắn máy
    assert client.post("/api/attendance/check-in", json=body()).status_code == 200
    devs = client.get("/api/employee-devices").json()
    assert [(d["employee"]["id"], d["device_name"]) for d in devs] == [("u1", "test")]
    # máy khác bị chặn
    r = client.post("/api/attendance/check-out", json=body(device_id=other))
    assert r.status_code == 422 and "điện thoại khác" in r.json()["detail"]
    # chỉ admin xem/gỡ
    assert client.get("/api/employee-devices", headers=token_for("u2")).status_code == 403
    assert client.delete("/api/employee-devices/u1", headers=token_for("u2")).status_code == 403
    assert client.delete("/api/employee-devices/u1").status_code == 204
    assert client.delete("/api/employee-devices/u1").status_code == 404
    # gỡ xong thì máy mới chấm được và được gắn
    assert client.post("/api/attendance/check-out", json=body(device_id=other)).status_code == 200


def test_device_id_required_and_validated():
    b = body()
    del b["device_id"]
    assert client.post("/api/attendance/check-in", json=b).status_code == 422
    assert client.post("/api/attendance/check-in", json=body(device_id="short")).status_code == 422
    assert client.post("/api/attendance/check-in", json=body(device_id="x" * 20 + "'; drop")).status_code == 422


def test_assignment_hours_drive_late_and_overtime(monkeypatch):
    new = {"employee_id": "u3", "site_id": 1, "date_from": "2026-01-10"}
    for bad in ({"start_time": "13:00"}, {"start_time": "13:00", "end_time": "12:00"}, {"start_time": "25:00", "end_time": "26:00"}):
        assert client.post("/api/site-assignments", json={**new, **bad}).status_code == 422, bad
    r = client.post("/api/site-assignments", json={**new, "start_time": "13:00", "end_time": "21:00"})
    assert r.status_code == 201 and (r.json()["start_time"], r.json()["end_time"]) == ("13:00", "21:00")
    u3 = token_for("u3")
    assert client.get("/api/dashboard", headers=u3).json()["attendance"]["shift_start"] == "13:00"

    set_now(monkeypatch, at(13, 20))
    assert client.post("/api/attendance/check-in", json=body(), headers=u3).json()["late_minutes"] == 20
    set_now(monkeypatch, at(21, 45))
    r = client.post("/api/attendance/check-out", json=body(), headers=token_for("u3"))
    assert r.json().get("overtime_minutes") == 45, r.text
    # 08:05 của u1 (không đặt giờ) vẫn theo ca mặc định
    set_now(monkeypatch, at(8, 5))
    assert client.post("/api/attendance/check-in", json=body(), headers=token_for("u1")).json()["late_minutes"] == 5
