from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import auth, db, inbox, notifications, store
from app.agent import llm, policy, worker
from app.main import app

client = TestClient(app)
anon = TestClient(app)
T0 = datetime(2026, 12, 23, 10, 0, tzinfo=store.TZ)


class Clock:
    t = T0


def draft_of(topic="gio_lam_viec", risk="low", facts=None, reply="Dạ bên em mở cửa 8h–17h30 ạ"):
    return llm.Draft(reply=reply, topic=topic, risk=risk, reason="theo FAQ", facts_used=facts or [])


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    auth._tokens.clear()
    Clock.t = T0
    monkeypatch.setattr(store, "now", lambda: Clock.t)
    monkeypatch.setenv("AGENT_DEBOUNCE_SECONDS", "15")
    for k in ("ZALO_OA_ACCESS_TOKEN", "FB_PAGE_ACCESS_TOKEN", "ZALO_BRIDGE_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(llm, "configured", lambda: True)
    monkeypatch.setattr(policy, "AUTO_TOPICS", frozenset())  # mặc định trong test: mọi nháp chờ duyệt
    calls = []
    monkeypatch.setattr(llm, "draft", lambda msgs, name, ch, guide="", examples=None: calls.append(msgs) or Gen.next())
    Gen.queue = [draft_of(topic="hoi_gia", risk="medium")]
    with db.pool().connection() as conn:
        conn.execute("UPDATE agent_settings SET enabled = true, review_minutes = 15, pause_minutes = 120, max_auto_per_hour = 5")
    r = anon.post("/api/auth/login", json={"username": "demo", "password": "demo123"})
    client.headers["Authorization"] = "Bearer " + r.json()["access_token"]
    return calls


class Gen:
    queue: list = []

    @staticmethod
    def next():
        d = Gen.queue[0] if len(Gen.queue) == 1 else Gen.queue.pop(0)
        if isinstance(d, Exception):
            raise d
        return d


def tick(seconds):
    Clock.t += timedelta(seconds=seconds)


def customer(body="Bên mình mở cửa mấy giờ?", name="Anh Hoàng"):
    r = client.post("/api/inbox/simulate", json={"channel": "zalo", "customer_name": name, "body": body})
    assert r.status_code == 201
    return r.json()["id"]


def detail(cid):
    return client.get(f"/api/inbox/conversations/{cid}").json()


def job(cid):
    with db.pool().connection() as conn:
        return conn.execute("SELECT * FROM agent_jobs WHERE conversation_id = %s", (cid,)).fetchone()


def run():
    """Chạy worker tới khi hết job đến hạn."""
    n = 0
    while worker.process_one():
        n += 1
    return n


# ---------- policy ----------

def test_policy_rules():
    ok = [{"tool": "search_products", "args": {}, "result": [{"code": "VK"}]}]
    assert policy.decide(draft_of(), 0, 5, frozenset()) == ("review", "Chủ đề chưa được bật tự gửi")
    assert policy.decide(draft_of(), 0, 5, frozenset({"gio_lam_viec"})) == ("auto", "")
    assert policy.decide(draft_of(risk="medium"), 0, 5, frozenset({"gio_lam_viec"}))[0] == "review"
    assert policy.decide(draft_of(), 5, 5, frozenset({"gio_lam_viec"}))[1] == "Đã chạm giới hạn tự gửi trong 1 giờ"
    assert policy.decide(draft_of(topic="khieu_nai"), 0, 5, frozenset({"khieu_nai"}))[1] == "Chủ đề luôn cần người duyệt"
    assert policy.decide(draft_of(topic="hoi_gia"), 0, 5, frozenset({"hoi_gia"}))[1] == "Không tra được dữ liệu để đối chiếu"
    bad = [{"tool": "find_orders", "args": {}, "result": [{"error": "Không tìm thấy đơn hàng"}]}]
    assert policy.decide(draft_of(topic="don_hang", facts=bad), 0, 5, frozenset({"don_hang"}))[0] == "review"
    assert policy.decide(draft_of(topic="hoi_gia", facts=ok), 0, 5, frozenset({"hoi_gia"})) == ("auto", "")


# ---------- hàng đợi ----------

def test_debounce_and_one_job_per_conversation(reset):
    cid = customer("Alo")
    tick(5)
    customer("Shop ơi báo giá")
    j = job(cid)
    assert j["status"] == "queued" and j["seq"] == 2 and j["run_at"] == Clock.t + timedelta(seconds=15)
    assert run() == 0  # chưa đến hạn
    tick(15)
    assert run() == 1
    assert [m["body"] for m in reset[0]] == ["Alo", "Shop ơi báo giá"]  # gom cả 2 tin, soạn 1 lần
    assert job(cid)["status"] == "done"


def test_message_arriving_while_drafting_discards_and_requeues(monkeypatch):
    cid = customer("Alo")
    tick(20)

    def slow_draft(msgs, name, ch, guide="", examples=None):
        customer("À cho hỏi thêm")  # khách nhắn tiếp khi AI đang soạn
        return draft_of()

    monkeypatch.setattr(llm, "draft", slow_draft)
    assert worker.process_one()
    assert detail(cid)["draft"] is None
    assert job(cid)["status"] == "queued" and job(cid)["seq"] == 2


# ---------- chờ duyệt ----------

def test_review_draft_notifies_assignees_and_approve():
    cid = customer()
    client.patch(f"/api/inbox/conversations/{cid}", json={"assignee_ids": ["u1", "u2"]})
    tick(20)
    run()
    d = detail(cid)["draft"]
    assert d["topic"] == "hoi_gia" and d["review_reason"] == "Chủ đề chưa được bật tự gửi"
    assert d["expires_at"] == (Clock.t + timedelta(minutes=15)).isoformat()
    assert [c["has_draft"] for c in client.get("/api/inbox/conversations").json()] == [True]
    kinds = {n.kind for n in notifications.feed("u2").items}
    assert "inbox_draft" in kinds

    r = client.post(f"/api/inbox/drafts/{d['id']}/approve", json={})
    assert r.status_code == 200
    out = r.json()["messages"][-1]
    assert out["body"] == d["reply"] and out["sender"]["id"] == "u1" and out["by_agent"] is False
    assert r.json()["draft"] is None
    assert client.post(f"/api/inbox/drafts/{d['id']}/approve", json={}).status_code == 409
    assert client.post("/api/inbox/drafts/999/approve", json={}).status_code == 404


def test_edit_and_reject():
    cid = customer()
    tick(20)
    run()
    d = detail(cid)["draft"]
    r = client.post(f"/api/inbox/drafts/{d['id']}/approve", json={"body": "Dạ em gửi anh báo giá ngay ạ"})
    assert r.json()["messages"][-1]["body"] == "Dạ em gửi anh báo giá ngay ạ"
    with db.pool().connection() as conn:
        st = conn.execute("SELECT status, final_text FROM inbox_drafts WHERE id = %s", (d["id"],)).fetchone()
    assert st == {"status": "edited", "final_text": "Dạ em gửi anh báo giá ngay ạ"}

    customer("Còn hàng không?")
    tick(20)
    run()
    d2 = detail(cid)["draft"]
    assert client.post(f"/api/inbox/drafts/{d2['id']}/reject").json()["draft"] is None
    assert detail(cid)["messages"][-1]["body"] == "Còn hàng không?"  # bỏ nháp thì không gửi gì


def test_new_customer_message_supersedes_pending_draft():
    cid = customer()
    tick(20)
    run()
    old = detail(cid)["draft"]["id"]
    customer("Thôi để anh hỏi cái khác")
    assert detail(cid)["draft"] is None
    assert client.post(f"/api/inbox/drafts/{old}/approve", json={}).status_code == 409
    tick(20)
    run()
    assert detail(cid)["draft"]["id"] != old


def test_human_reply_discards_draft_and_pauses_agent(reset):
    cid = customer()
    tick(20)
    run()
    client.post(f"/api/inbox/conversations/{cid}/messages", json={"body": "Dạ em tự trả lời"})
    assert detail(cid)["draft"] is None
    customer("Ok em")
    tick(20)
    calls_before = len(reset)
    run()
    assert len(reset) == calls_before and job(cid)["last_error"] == "Nhân viên vừa trả lời, agent tạm nghỉ"
    tick(120 * 60)
    customer("Alo")
    tick(20)
    run()
    assert detail(cid)["draft"] is not None


# ---------- tự gửi ----------

def test_auto_send_and_rate_limit(monkeypatch):
    monkeypatch.setattr(policy, "AUTO_TOPICS", frozenset({"gio_lam_viec"}))
    with db.pool().connection() as conn:
        conn.execute("UPDATE agent_settings SET max_auto_per_hour = 2")
    Gen.queue = [draft_of()]
    cid = customer()
    for i in range(3):
        tick(20)
        run()
        if i < 2:
            customer(f"Hỏi lại lần {i}")
    msgs = detail(cid)["messages"]
    agent = [m for m in msgs if m["by_agent"]]
    assert len(agent) == 2 and agent[0]["sender"] is None
    assert detail(cid)["draft"]["review_reason"] == "Đã chạm giới hạn tự gửi trong 1 giờ"


def test_auto_send_channel_error_falls_back_to_review(monkeypatch):
    monkeypatch.setattr(policy, "AUTO_TOPICS", frozenset({"gio_lam_viec"}))
    Gen.queue = [draft_of()]
    cid = customer()

    def boom(*a):
        raise inbox.ChannelError("Zalo từ chối tin nhắn: token hết hạn")

    monkeypatch.setattr(inbox, "_send", boom)
    tick(20)
    run()
    d = detail(cid)["draft"]
    assert d["review_reason"].startswith("Tự gửi lỗi: Zalo từ chối") and not any(m["by_agent"] for m in detail(cid)["messages"])


# ---------- bỏ qua / lỗi ----------

def test_skips(monkeypatch, reset):
    cid = customer()
    client.patch(f"/api/inbox/conversations/{cid}", json={"agent_enabled": False})
    tick(20)
    run()
    assert job(cid)["status"] == "skipped" and job(cid)["last_error"] == "Agent đang tắt"
    assert detail(cid)["agent_enabled"] is False
    client.patch(f"/api/inbox/conversations/{cid}", json={"agent_enabled": True})
    monkeypatch.setattr(llm, "configured", lambda: False)
    customer("Alo")
    tick(20)
    run()
    assert job(cid)["last_error"] == "Chưa cấu hình LLM_API_KEY" and reset == []


def test_llm_error_retries_then_fails():
    Gen.queue = [llm.LLMError("LLM đang giới hạn tốc độ, thử lại sau")]
    cid = customer()
    tick(20)
    run()
    j = job(cid)
    assert j["status"] == "queued" and j["attempts"] == 1 and j["run_at"] == Clock.t + timedelta(seconds=30)
    tick(30)
    run()
    assert job(cid)["run_at"] == Clock.t + timedelta(seconds=60)
    tick(60)
    run()
    assert job(cid)["status"] == "failed" and detail(cid)["draft"] is None


# ---------- quá hạn ----------

def test_expired_draft_sends_hold_once_and_notifies():
    cid = customer()
    client.patch(f"/api/inbox/conversations/{cid}", json={"assignee_ids": ["u2"]})
    tick(20)
    run()
    tick(14 * 60)
    assert worker.expire_due() == 0
    tick(61)
    assert worker.expire_due() == 1
    msgs = detail(cid)["messages"]
    assert msgs[-1]["by_agent"] and msgs[-1]["body"].startswith("Dạ em đã nhận được tin nhắn")
    assert detail(cid)["draft"] is None
    assert any(n.title.startswith("Quá hạn chưa ai duyệt") for n in notifications.feed("u2").items)
    assert worker.expire_due() == 0
    tick(20)
    assert run() == 0  # câu giữ chân là tin của agent, không tạo job mới


def test_assignee_approves_without_role_permission_and_unassigned_notifies_approvers():
    sale = TestClient(app)
    sale.headers["Authorization"] = "Bearer " + anon.post(
        "/api/auth/login", json={"username": "levanc", "password": "test123"}).json()["access_token"]
    # Chưa giao ai: nháp báo cho người có quyền Duyệt (admin u1), không báo cho Sale; Sale không duyệt được.
    cid = customer()
    tick(20)
    run()
    d = detail(cid)["draft"]
    assert "inbox_draft" in {n.kind for n in notifications.feed("u1").items}
    assert "inbox_draft" not in {n.kind for n in notifications.feed("u3").items}
    assert sale.post(f"/api/inbox/drafts/{d['id']}/approve", json={}).status_code == 403

    # Giao cho Sale (u3, nhóm Sale không có quyền Duyệt): vẫn duyệt được nháp của hội thoại mình.
    client.patch(f"/api/inbox/conversations/{cid}", json={"assignee_ids": ["u3"]})
    r = sale.post(f"/api/inbox/drafts/{d['id']}/approve", json={})
    assert r.status_code == 200 and r.json()["messages"][-1]["sender"]["id"] == "u3"
