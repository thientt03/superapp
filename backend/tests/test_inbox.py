import hashlib
import hmac
import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import auth, inbox, store
from app.main import app

client = TestClient(app)
anon = TestClient(app)
NOW = datetime(2026, 12, 23, 10, 0, tzinfo=store.TZ)


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    auth._tokens.clear()
    auth._fails.clear()
    monkeypatch.setattr(store, "now", lambda: NOW)
    for k in ("ZALO_OA_ACCESS_TOKEN", "FB_PAGE_ACCESS_TOKEN", "FB_APP_SECRET", "FB_VERIFY_TOKEN", "ZALO_APP_ID", "ZALO_OA_SECRET", "ZALO_BRIDGE_URL"):
        monkeypatch.delenv(k, raising=False)
    r = anon.post("/api/auth/login", json={"username": "demo", "password": "demo123"})
    client.headers["Authorization"] = "Bearer " + r.json()["access_token"]
    yield
    auth._tokens.clear()


def simulate(channel="zalo", name="Anh Hoàng", body="Xin chào"):
    r = client.post("/api/inbox/simulate", json={"channel": channel, "customer_name": name, "body": body})
    assert r.status_code == 201, r.text
    return r.json()


def test_requires_auth():
    assert anon.get("/api/inbox/conversations").status_code == 401
    assert anon.post("/api/inbox/simulate", json={}).status_code == 401


def test_channels_mock_until_token(monkeypatch):
    assert client.get("/api/inbox/channels").json() == [
        {"channel": "zalo", "connected": False},
        {"channel": "facebook", "connected": False},
        {"channel": "zalo_personal", "connected": False},
    ]
    monkeypatch.setenv("ZALO_OA_ACCESS_TOKEN", "t")
    assert client.get("/api/inbox/channels").json()[0]["connected"] is True
    r = client.post("/api/inbox/simulate", json={"channel": "zalo", "customer_name": "A", "body": "x"})
    assert r.status_code == 409


def test_simulate_groups_by_customer_and_counts_unread():
    a = simulate(body="Một")
    b = simulate(body="Hai")
    assert a["id"] == b["id"]
    assert b["unread"] == 2 and b["last_message_preview"] == "Hai"
    assert [m["body"] for m in b["messages"]] == ["Một", "Hai"]
    simulate(channel="facebook", name="Chị Lan", body="Hi")
    lst = client.get("/api/inbox/conversations").json()
    assert len(lst) == 2
    assert [c["channel"] for c in client.get("/api/inbox/conversations?channel=facebook").json()] == ["facebook"]


def test_open_marks_read_and_reply_in_mock_mode(monkeypatch):
    c = simulate()
    called = []
    monkeypatch.setattr(inbox, "_post_json", lambda *a: called.append(a) or {})
    d = client.get(f"/api/inbox/conversations/{c['id']}").json()
    assert d["unread"] == 0
    r = client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "  Dạ em chào anh  "})
    assert r.status_code == 201
    last = r.json()["messages"][-1]
    assert last["direction"] == "out" and last["body"] == "Dạ em chào anh" and last["sender"]["id"] == "u1"
    assert called == []  # giả lập: không gọi ra ngoài


def test_reply_real_channel_calls_api_and_does_not_store_on_failure(monkeypatch):
    c = simulate(channel="facebook", name="Chị Lan")
    monkeypatch.setenv("FB_PAGE_ACCESS_TOKEN", "tok&x")
    sent = []
    monkeypatch.setattr(inbox, "_post_json", lambda url, payload, headers: sent.append((url, payload)) or {"message_id": "m"})
    assert client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "Ok"}).status_code == 201
    assert sent[0][0].endswith("access_token=tok%26x")
    assert sent[0][1]["message"] == {"text": "Ok"} and sent[0][1]["recipient"]["id"].startswith("sim-")

    monkeypatch.setattr(inbox, "_post_json", lambda *a: {"error": {"message": "expired"}})
    r = client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "Lỗi"})
    assert r.status_code == 502
    bodies = [m["body"] for m in client.get(f"/api/inbox/conversations/{c['id']}").json()["messages"]]
    assert "Lỗi" not in bodies


def test_zalo_reply_payload(monkeypatch):
    c = simulate()
    monkeypatch.setenv("ZALO_OA_ACCESS_TOKEN", "zt")
    sent = []
    monkeypatch.setattr(inbox, "_post_json", lambda url, payload, headers: sent.append((url, payload, headers)) or {"error": 0})
    assert client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "Ok"}).status_code == 201
    assert sent[0][0] == inbox.ZALO_CS and sent[0][2] == {"access_token": "zt"}
    monkeypatch.setattr(inbox, "_post_json", lambda *a: {"error": -216, "message": "token invalid"})
    assert client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "x"}).status_code == 502


def test_assign_unassign_and_status():
    c = simulate()
    url = f"/api/inbox/conversations/{c['id']}"
    r = client.patch(url, json={"assignee_ids": ["u2"]})
    assert [a["full_name"] for a in r.json()["assignees"]] == ["Trần Thị B"]
    assert client.get("/api/inbox/conversations?mine=true").json() == []
    # nhiều người cùng phụ trách, trùng id thì bỏ trùng
    r = client.patch(url, json={"assignee_ids": ["u2", "u1", "u1"], "status": "done"})
    assert r.json()["status"] == "done" and sorted(a["id"] for a in r.json()["assignees"]) == ["u1", "u2"]
    assert [x["id"] for x in client.get("/api/inbox/conversations?mine=true&status=done").json()] == [c["id"]]
    # đổi trạng thái không đụng người phụ trách
    assert len(client.patch(url, json={"status": "open"}).json()["assignees"]) == 2
    assert client.patch(url, json={"assignee_ids": []}).json()["assignees"] == []
    assert client.patch(url, json={"assignee_ids": ["u1", "nope"]}).status_code == 422
    assert client.get(url).json()["assignees"] == []  # lỗi thì không giao dở dang
    assert client.patch(url, json={"assignee_id": "u1"}).status_code == 422
    # khách nhắn lại thì mở lại
    assert simulate()["status"] == "open"


def test_validation_and_not_found():
    c = simulate()
    assert client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "   "}).status_code == 422
    assert client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "x" * 2001}).status_code == 422
    assert client.get("/api/inbox/conversations/999").status_code == 404
    assert client.post("/api/inbox/conversations/999/messages", json={"body": "x"}).status_code == 404
    assert client.patch("/api/inbox/conversations/999", json={"status": "done"}).status_code == 404
    assert client.get("/api/inbox/conversations?channel=sms").status_code == 422


# ---------- Webhook ----------


def fb_sign(raw: bytes, secret="s"):
    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def fb_payload(mid="m1", text="Hello", echo=False):
    return json.dumps({"object": "page", "entry": [{"messaging": [
        {"sender": {"id": "PSID12345"}, "timestamp": 1766458800000, "message": {"mid": mid, "text": text, **({"is_echo": True} if echo else {})}}
    ]}]}).encode()


def test_facebook_verify(monkeypatch):
    q = {"hub.mode": "subscribe", "hub.verify_token": "v", "hub.challenge": "123"}
    assert anon.get("/api/webhooks/facebook", params=q).status_code == 403  # chưa cấu hình
    monkeypatch.setenv("FB_VERIFY_TOKEN", "v")
    r = anon.get("/api/webhooks/facebook", params=q)
    assert r.status_code == 200 and r.text == "123"
    assert anon.get("/api/webhooks/facebook", params={**q, "hub.verify_token": "x"}).status_code == 403


def test_facebook_webhook_signature_and_dedupe(monkeypatch):
    raw = fb_payload()
    assert anon.post("/api/webhooks/facebook", content=raw, headers={"X-Hub-Signature-256": fb_sign(raw)}).status_code == 404
    monkeypatch.setenv("FB_APP_SECRET", "s")
    assert anon.post("/api/webhooks/facebook", content=raw).status_code == 422
    assert anon.post("/api/webhooks/facebook", content=raw, headers={"X-Hub-Signature-256": fb_sign(raw, "bad")}).status_code == 422
    for _ in range(2):  # Facebook gửi lại cùng tin: chỉ lưu một lần
        assert anon.post("/api/webhooks/facebook", content=raw, headers={"X-Hub-Signature-256": fb_sign(raw)}).status_code == 200
    echo = fb_payload(mid="m2", echo=True)
    anon.post("/api/webhooks/facebook", content=echo, headers={"X-Hub-Signature-256": fb_sign(echo)})
    [c] = client.get("/api/inbox/conversations").json()
    assert c["channel"] == "facebook" and c["unread"] == 1 and c["customer_name"].endswith("2345")
    bad = b"not json"
    assert anon.post("/api/webhooks/facebook", content=bad, headers={"X-Hub-Signature-256": fb_sign(bad)}).status_code == 400


def zalo_body(text="Chào shop", msg_id="z1", event="user_send_text"):
    return json.dumps({"app_id": "A", "event_name": event, "timestamp": "1766458800000",
                       "sender": {"id": "ZUSER9876"}, "message": {"text": text, "msg_id": msg_id}}).encode()


def zalo_sign(raw: bytes, secret="zs"):
    ts = json.loads(raw)["timestamp"]
    return "mac=" + hashlib.sha256(("A" + raw.decode() + ts + secret).encode()).hexdigest()


def test_zalo_webhook(monkeypatch):
    raw = zalo_body()
    assert anon.post("/api/webhooks/zalo", content=raw, headers={"X-ZEvent-Signature": zalo_sign(raw)}).status_code == 404
    monkeypatch.setenv("ZALO_APP_ID", "A")
    monkeypatch.setenv("ZALO_OA_SECRET", "zs")
    assert anon.post("/api/webhooks/zalo", content=raw, headers={"X-ZEvent-Signature": zalo_sign(raw, "x")}).status_code == 422
    for _ in range(2):
        assert anon.post("/api/webhooks/zalo", content=raw, headers={"X-ZEvent-Signature": zalo_sign(raw)}).status_code == 200
    other = zalo_body(event="user_send_image", msg_id="z2")
    assert anon.post("/api/webhooks/zalo", content=other, headers={"X-ZEvent-Signature": zalo_sign(other)}).status_code == 200
    [c] = client.get("/api/inbox/conversations").json()
    assert c["channel"] == "zalo" and c["unread"] == 1 and c["last_message_preview"] == "Chào shop"


def test_webhook_too_large(monkeypatch):
    monkeypatch.setenv("FB_APP_SECRET", "s")
    raw = b"x" * (256 * 1024 + 1)
    assert anon.post("/api/webhooks/facebook", content=raw, headers={"X-Hub-Signature-256": fb_sign(raw)}).status_code == 413


def test_conversation_list_pages_by_cursor_without_gaps():
    for i in range(5):
        simulate(name=f"Khách trang {i}", body=f"Tin {i}")
    seen, page, before = [], None, {}
    while page is None or len(page) == 2:
        r = client.get("/api/inbox/conversations", params={"limit": 2, **before})
        assert r.status_code == 200
        page = r.json()
        seen += page
        if page:
            before = {"before_at": page[-1]["last_message_at"], "before_id": page[-1]["id"]}
    all_ids = [c["id"] for c in client.get("/api/inbox/conversations", params={"limit": 200}).json()]
    assert [c["id"] for c in seen] == all_ids  # đủ, đúng thứ tự, không trùng
    assert client.get("/api/inbox/conversations", params={"before_id": 1}).status_code == 422
    assert client.get("/api/inbox/conversations", params={"limit": 0}).status_code == 422
