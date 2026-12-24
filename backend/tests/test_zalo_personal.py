import uuid
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import auth, db, store, zalo_personal
from app.agent import llm, policy, worker
from app.main import app

client = TestClient(app)
anon = TestClient(app)
NOW = datetime(2026, 12, 24, 10, 0, tzinfo=store.TZ)
TS = int(NOW.timestamp() * 1000)
SECRET = "bridge-secret"


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    auth._tokens.clear()
    monkeypatch.setattr(store, "now", lambda: NOW)
    monkeypatch.setenv("ZALO_BRIDGE_URL", "http://bridge.test")
    monkeypatch.setenv("ZALO_BRIDGE_SECRET", SECRET)
    monkeypatch.setattr(zalo_personal, "_call", lambda *a, **k: pytest.fail(f"bridge gọi ngoài dự kiến: {a}"))
    with db.pool().connection() as conn:
        conn.execute("UPDATE agent_settings SET enabled = true, review_minutes = 15, pause_minutes = 120, max_auto_per_hour = 5")
    r = anon.post("/api/auth/login", json={"username": "demo", "password": "demo123"})
    client.headers["Authorization"] = "Bearer " + r.json()["access_token"]
    yield
    auth._tokens.clear()


def ev(thread, text, msg=None, **kw):
    return {"thread_id": thread, "thread_name": kw.pop("name", "Anh Hoàng"), "text": text,
            "msg_id": msg or uuid.uuid4().hex[:12], "ts": kw.pop("ts", TS), **kw}


def push(*events, secret=SECRET):
    return anon.post("/api/bridge/zalo-personal/events", json={"events": list(events)}, headers={"X-Bridge-Secret": secret})


def conv(ext):
    with db.pool().connection() as conn:
        c = conn.execute("SELECT * FROM inbox_conversations WHERE channel = 'zalo_personal' AND external_user_id = %s", (ext,)).fetchone()
    return c, client.get(f"/api/inbox/conversations/{c['id']}").json()


def tid():
    return str(uuid.uuid4().int)[:18]


def test_events_need_bridge_secret(monkeypatch):
    t = tid()
    assert push(ev(t, "Chào shop"), secret="sai").status_code == 401
    assert anon.post("/api/bridge/zalo-personal/events", json={"events": [ev(t, "x")]}).status_code == 401
    monkeypatch.delenv("ZALO_BRIDGE_SECRET")
    assert push(ev(t, "Chào shop")).status_code == 401
    monkeypatch.setenv("ZALO_BRIDGE_SECRET", SECRET)
    assert push(ev("../x", "Chào")).status_code == 422
    assert push(ev(t, "   ")).status_code == 422


def test_customer_message_goes_to_inbox_and_agent():
    t = tid()
    m = ev(t, "Báo giá vách kính giúp anh")
    assert push(m, m).json() == {"ok": True}  # bridge gửi lại cùng tin: chỉ lưu 1
    c, d = conv(t)
    assert d["channel"] == "zalo_personal" and c["unread"] == 1 and d["status"] == "open" and not d["is_group"]
    assert [x["body"] for x in d["messages"]] == ["Báo giá vách kính giúp anh"]
    with db.pool().connection() as conn:
        assert conn.execute("SELECT status FROM agent_jobs WHERE conversation_id = %s", (c["id"],)).fetchone()["status"] == "queued"


def test_group_message_keeps_sender_and_agent_off():
    g = tid()
    push(ev(g, "Mai giao hàng nhé", is_group=True, name="Nhóm công trình A", sender_name="Chú Tư"))
    c, d = conv("g:" + g)
    assert d["is_group"] and not d["agent_enabled"] and d["customer_name"] == "Nhóm công trình A"
    assert d["messages"][0]["sender_name"] == "Chú Tư"


def test_history_is_context_only_and_teaches_style():
    t = tid()
    assert push(
        ev(t, "Kính cường lực 10mm giá sao em?", ts=TS - 3000, history=True),
        ev(t, "Dạ 650k/m2 anh nhé, em gửi mẫu anh xem ạ", ts=TS - 2000, history=True, is_self=True, sender_name="NgayDem"),
    ).status_code == 200
    c, d = conv(t)
    assert c["unread"] == 0 and d["status"] == "open" and not d["has_draft"]
    assert [x["direction"] for x in d["messages"]] == ["in", "out"]
    assert d["last_message_preview"].startswith("Dạ 650k")
    with db.pool().connection() as conn:
        assert conn.execute("SELECT 1 FROM agent_jobs WHERE conversation_id = %s", (c["id"],)).fetchone() is None
        assert conn.execute(
            "SELECT source FROM style_examples WHERE customer_text = 'Kính cường lực 10mm giá sao em?'"
        ).fetchone()["source"] == "import"


def test_reply_from_phone_counts_as_staff_reply():
    t = tid()
    push(ev(t, "Shop ơi"))
    c, _ = conv(t)
    with db.pool().connection() as conn:
        a = conn.execute("SELECT id FROM inbox_messages WHERE conversation_id = %s", (c["id"],)).fetchone()["id"]
        conn.execute(
            """INSERT INTO inbox_drafts (conversation_id, answers_message_id, reply, topic, risk, status, created_at)
               VALUES (%s, %s, 'Dạ', 'chao_hoi', 'low', 'pending', %s)""",
            (c["id"], a, NOW),
        )
    push(ev(t, "Dạ em nghe ạ", is_self=True, sender_name="NgayDem"))
    c, d = conv(t)
    assert d["draft"] is None and c["agent_paused_until"] > NOW
    out = d["messages"][-1]
    assert out["direction"] == "out" and out["sender"] is None and out["sender_name"] == "NgayDem" and not out["by_agent"]


def test_erp_reply_goes_through_bridge_and_echo_is_deduped(monkeypatch):
    g = tid()
    push(ev(g, "Ai báo giá giúp", is_group=True, name="Nhóm B", sender_name="Anh Ba"))
    c, _ = conv("g:" + g)
    calls = []
    monkeypatch.setattr(zalo_personal, "_call", lambda m, p, payload=None, timeout=15: calls.append((m, p, payload)) or {"msg_id": 777})
    assert client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "Dạ em gửi ạ"}).status_code == 201
    assert calls == [("POST", "/send", {"thread_id": g, "is_group": True, "text": "Dạ em gửi ạ"})]
    push(ev(g, "Dạ em gửi ạ", msg="777", is_group=True, name="Nhóm B", is_self=True, sender_name="NgayDem"))
    _, d = conv("g:" + g)
    assert [m["body"] for m in d["messages"]].count("Dạ em gửi ạ") == 1
    assert d["messages"][-1]["sender"]["id"] == "u1"

    def down(*a, **k):
        raise zalo_personal.BridgeError("Không kết nối được zalo-bridge")
    monkeypatch.setattr(zalo_personal, "_call", down)
    r = client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "Lỗi"})
    assert r.status_code == 502 and "zalo-bridge" in r.json()["detail"]


def test_personal_gate():
    assert policy.personal_gate(50, 50, enabled=False).startswith("Zalo cá nhân chưa bật")
    assert "10/50" in policy.personal_gate(10, 10, enabled=True)
    assert "88%" in policy.personal_gate(44, 50, enabled=True)
    assert policy.personal_gate(45, 50, enabled=True) == ""


def test_agent_never_auto_sends_on_personal_until_gate_passes(monkeypatch):
    monkeypatch.setattr(policy, "AUTO_TOPICS", frozenset({"gio_lam_viec"}))
    monkeypatch.setattr(llm, "configured", lambda: True)
    monkeypatch.setattr(llm, "draft", lambda *a, **k: llm.Draft(reply="Dạ 8h–17h30 ạ", topic="gio_lam_viec", risk="low", reason="FAQ", facts_used=[]))
    t = tid()
    push(ev(t, "Mấy giờ mở cửa?"))
    monkeypatch.setattr(store, "now", lambda: datetime(2026, 12, 24, 10, 1, tzinfo=store.TZ))  # qua thời gian gom tin
    while worker.process_one():
        pass
    _, d = conv(t)
    assert d["draft"]["review_reason"].startswith("Zalo cá nhân chưa bật")
    assert not any(m["by_agent"] for m in d["messages"])


def test_status_and_commands(monkeypatch):
    def bridge(m, p, payload=None, timeout=15):
        if p == "/status":
            return {"state": "qr", "qr": "data:image/png;base64,AAA", "account_name": None, "error": None}
        assert (m, p) == ("POST", "/login")
        return {}
    monkeypatch.setattr(zalo_personal, "_call", bridge)
    r = client.post("/api/zalo-personal/login")
    assert r.status_code == 200 and r.json()["state"] == "qr" and r.json()["qr"].startswith("data:image/png")
    assert r.json()["quality"]["window"] == policy.PERSONAL_WINDOW

    def down(*a, **k):
        raise zalo_personal.BridgeError("Không kết nối được zalo-bridge")
    monkeypatch.setattr(zalo_personal, "_call", down)
    assert client.get("/api/zalo-personal").json()["state"] == "bridge_down"
    assert client.post("/api/zalo-personal/sync").status_code == 502
    assert client.post("/api/zalo-personal/rm").status_code == 422
    monkeypatch.delenv("ZALO_BRIDGE_URL")
    assert client.get("/api/zalo-personal").json()["state"] == "off"


def test_status_needs_agent_settings_permission():
    r = anon.post("/api/auth/login", json={"username": "levanc", "password": "test123"})
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    assert anon.get("/api/zalo-personal", headers=h).status_code == 403
    assert anon.post("/api/zalo-personal/logout", headers=h).status_code == 403


def test_sync_from_phone_passes_days_and_shows_progress(monkeypatch):
    calls = []

    def bridge(m, p, payload=None, timeout=15):
        calls.append((m, p, payload))
        return {"state": "connected", "account_name": "NgayDem", "qr": None, "error": None,
                "sync": {"status": "waiting_confirm", "days": 90, "conversations": 0, "messages": 0, "error": None}}
    monkeypatch.setattr(zalo_personal, "_call", bridge)
    r = client.post("/api/zalo-personal/sync?days=90")
    assert r.status_code == 200 and r.json()["sync"]["status"] == "waiting_confirm"
    assert calls[0] == ("POST", "/sync-history", {"days": 90})
    assert client.post("/api/zalo-personal/sync?days=0").status_code == 422
    assert client.post("/api/zalo-personal/sync?days=400").status_code == 422


def test_resync_fixes_body_of_existing_message():
    t = tid()
    push(ev(t, "[Ảnh] anh xem giúp", msg="p1"))
    push(ev(t, "[Ảnh] https://photo-stal-1.zdn.vn/a.jpg\nanh xem giúp", msg="p1", history=True))
    c, d = conv(t)
    assert [m["body"] for m in d["messages"]] == ["[Ảnh] https://photo-stal-1.zdn.vn/a.jpg\nanh xem giúp"]
    assert c["unread"] == 1  # sửa nội dung không tính là tin mới
    push(ev(t, "[Ảnh] khác", msg="p1"))  # tin trực tiếp gửi lại không ghi đè
    _, d = conv(t)
    assert d["messages"][0]["body"].startswith("[Ảnh] https://")
