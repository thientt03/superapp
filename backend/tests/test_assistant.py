import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from app import auth, store
from app.main import app

client = TestClient(app)
anon = TestClient(app)


class FakeAgent(BaseHTTPRequestHandler):
    """CSKH Agent giả: ghi lại request, trả response đã soạn."""

    requests: list = []
    status = 200
    body: dict = {}

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeAgent.requests.append((self.path, self.headers["Authorization"], data))
        out = json.dumps(FakeAgent.body).encode()
        self.send_response(FakeAgent.status if self.path == "/v1/replies" else 204)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        if self.path == "/v1/replies":
            self.wfile.write(out)

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def agent_url():
    srv = HTTPServer(("127.0.0.1", 0), FakeAgent)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


@pytest.fixture(autouse=True)
def reset(monkeypatch, agent_url):
    auth._tokens.clear()
    monkeypatch.setattr(store, "now", lambda: datetime(2026, 12, 23, 10, 0, tzinfo=store.TZ))
    monkeypatch.setenv("CSKH_AGENT_URL", agent_url + "/")
    monkeypatch.setenv("CSKH_AGENT_KEY", "cska_test")
    for k in ("ZALO_OA_ACCESS_TOKEN", "FB_PAGE_ACCESS_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    FakeAgent.requests = []
    FakeAgent.status = 200
    FakeAgent.body = {"id": 7, "reply": "Dạ em chào anh ạ", "confidence": "high", "needs_human": False, "reason": "chào", "tool_calls": []}
    r = anon.post("/api/auth/login", json={"username": "demo", "password": "demo123"})
    client.headers["Authorization"] = "Bearer " + r.json()["access_token"]


def conv(body="Shop ơi báo giá vách kính", name="Anh Hoàng"):
    return client.post("/api/inbox/simulate", json={"channel": "zalo", "customer_name": name, "body": body}).json()


def test_requires_auth():
    assert anon.get("/api/inbox/assistant").status_code == 401
    assert anon.post("/api/inbox/conversations/1/suggest").status_code == 401


def test_enabled_flag(monkeypatch):
    assert client.get("/api/inbox/assistant").json() == {"enabled": True}
    monkeypatch.delenv("CSKH_AGENT_KEY")
    assert client.get("/api/inbox/assistant").json() == {"enabled": False}
    c = conv()
    r = client.post(f"/api/inbox/conversations/{c['id']}/suggest")
    assert r.status_code == 503 and "CSKH_AGENT_URL" in r.json()["detail"]


def test_suggest_sends_transcript_and_returns_suggestion():
    c = conv("Chào shop")
    client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "Dạ em chào anh"})
    conv("Vách kính bao nhiêu 1m2?")
    r = client.post(f"/api/inbox/conversations/{c['id']}/suggest")
    assert r.status_code == 200, r.text
    assert r.json() == {"id": 7, "reply": "Dạ em chào anh ạ", "confidence": "high", "needs_human": False, "reason": "chào"}
    path, authz, data = FakeAgent.requests[0]
    assert path == "/v1/replies" and authz == "Bearer cska_test"
    assert data == {
        "messages": [
            {"role": "customer", "text": "Chào shop"},
            {"role": "agent", "text": "Dạ em chào anh"},
            {"role": "customer", "text": "Vách kính bao nhiêu 1m2?"},
        ],
        "conversation_ref": f"erp-inbox-{c['id']}",
        "customer_name": "Anh Hoàng",
        "channel": "zalo",
    }


def test_suggest_needs_customer_last_and_existing_conv():
    c = conv()
    client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "Dạ"})
    r = client.post(f"/api/inbox/conversations/{c['id']}/suggest")
    assert r.status_code == 422 and FakeAgent.requests == []
    assert client.post("/api/inbox/conversations/999/suggest").status_code == 404


def test_agent_errors_are_502(monkeypatch):
    c = conv()
    FakeAgent.status, FakeAgent.body = 502, {"detail": "Claude API đang quá tải, thử lại sau"}
    r = client.post(f"/api/inbox/conversations/{c['id']}/suggest")
    assert r.status_code == 502 and r.json()["detail"] == "Trợ lý AI: Claude API đang quá tải, thử lại sau"
    FakeAgent.status, FakeAgent.body = 200, {"reply": "thiếu id"}
    assert client.post(f"/api/inbox/conversations/{c['id']}/suggest").status_code == 502
    monkeypatch.setenv("CSKH_AGENT_URL", "http://127.0.0.1:1")  # không có ai nghe
    r = client.post(f"/api/inbox/conversations/{c['id']}/suggest")
    assert r.status_code == 502 and "Không kết nối" in r.json()["detail"]


def test_reply_with_suggestion_sends_feedback_and_survives_agent_down(monkeypatch):
    c = conv()
    r = client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "Dạ em gửi giá ạ", "suggestion_id": 7})
    assert r.status_code == 201
    assert FakeAgent.requests == [("/v1/replies/7/feedback", "Bearer cska_test", {"sent": True, "final_text": "Dạ em gửi giá ạ"})]
    FakeAgent.requests = []
    client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "Không dùng AI"})
    assert FakeAgent.requests == []
    monkeypatch.setenv("CSKH_AGENT_URL", "http://127.0.0.1:1")
    r = client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "Vẫn gửi được", "suggestion_id": 8})
    assert r.status_code == 201 and r.json()["messages"][-1]["body"] == "Vẫn gửi được"
    assert client.post(f"/api/inbox/conversations/{c['id']}/messages", json={"body": "x", "suggestion_id": "7"}).status_code == 422
