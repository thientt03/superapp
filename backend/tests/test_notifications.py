from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import auth, notifications, store
from app.main import app

client = TestClient(app)
anon = TestClient(app)


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    auth._tokens.clear()
    monkeypatch.setattr(store, "now", lambda: datetime(2026, 12, 23, 10, 0, tzinfo=store.TZ))
    for k in ("ZALO_OA_ACCESS_TOKEN", "FB_PAGE_ACCESS_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    r = anon.post("/api/auth/login", json={"username": "demo", "password": "demo123"})
    client.headers["Authorization"] = "Bearer " + r.json()["access_token"]


def simulate(body="Shop ơi", name="Anh Hoàng"):
    r = client.post("/api/inbox/simulate", json={"channel": "zalo", "customer_name": name, "body": body})
    assert r.status_code == 201
    return r.json()["id"]


def assign(cid, ids):
    assert client.patch(f"/api/inbox/conversations/{cid}", json={"assignee_ids": ids}).status_code == 200


def test_requires_auth():
    assert anon.get("/api/notifications").status_code == 401
    assert anon.post("/api/notifications/read-all").status_code == 401


def test_new_message_notifies_only_assignees_and_collapses():
    cid = simulate()
    assert client.get("/api/notifications").json() == {"unread_count": 0, "items": []}  # chưa giao ai
    assign(cid, ["u1", "u2"])
    assert notifications.feed("u2").items[0].title == "Bạn được giao hội thoại Anh Hoàng"
    assert notifications.feed("u3").items == []
    assert client.get("/api/notifications").json()["unread_count"] == 0  # tự giao cho mình thì không báo

    simulate("Báo giá giúp anh")
    simulate("Anh cần gấp")  # tin thứ 2 cập nhật thông báo cũ, không thêm
    feed = client.get("/api/notifications").json()
    assert feed["unread_count"] == 1
    n = feed["items"][0]
    assert n["title"] == "Tin mới từ Anh Hoàng" and n["body"] == "Anh cần gấp" and n["link"] == f"/crm/inbox?c={cid}"
    assert client.get("/api/dashboard").json()["notifications"]["unread_count"] == 1
    assert notifications.feed("u2").unread_count == 2  # được giao + tin mới

    # đọc rồi thì tin sau tạo thông báo mới
    assert client.post(f"/api/notifications/{n['id']}/read").status_code == 204
    simulate("Alo")
    feed = client.get("/api/notifications").json()
    assert feed["unread_count"] == 1 and len(feed["items"]) == 2 and feed["items"][1]["read"] is True


def test_read_all_and_cannot_read_others():
    cid = simulate()
    assign(cid, ["u2"])
    other = notifications.feed("u2").items[0].id
    assert client.post(f"/api/notifications/{other}/read").status_code == 404
    assert notifications.feed("u2").unread_count == 1
    assign(cid, ["u1", "u2"])
    simulate("tin mới")
    assert client.get("/api/notifications").json()["unread_count"] == 1
    assert client.post("/api/notifications/read-all").status_code == 204
    assert client.get("/api/notifications").json()["unread_count"] == 0
    assert notifications.feed("u2").unread_count == 2  # của người khác không bị đụng
