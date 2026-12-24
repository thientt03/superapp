import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import auth, db, store
from app.agent import llm, style, worker
from app.main import app

client = TestClient(app)
anon = TestClient(app)

PASTE = """[09:12] Anh Tuấn: Chào shop
[09:12] Anh Tuấn: Vách kính 10mm giá sao em
[09:15] Lan CSKH: Dạ em chào anh ạ 😊
Bên em vách 10mm là 650k/m2 chưa VAT anh nhé, anh để lại sđt 0912 345 678 em gọi tư vấn ạ
[09:16] Anh Tuấn: Giá 10mm: vậy là ok
[09:20] Lan CSKH: Dạ vâng anh ❤️
---
Chị Hà: Bao giờ lắp được em
Lan CSKH: Dạ 3-5 ngày sau khi chốt kích thước chị nha
"""


@pytest.fixture(autouse=True)
def login():
    auth._tokens.clear()
    r = anon.post("/api/auth/login", json={"username": "demo", "password": "demo123"})
    client.headers["Authorization"] = "Bearer " + r.json()["access_token"]


def test_parse_text_pairs_and_redacts():
    convs = style.parse_text(PASTE, {"lan cskh"})
    assert len(convs) == 2
    ps = style.pairs(convs)
    assert ps[0] == ("Chào shop\nVách kính 10mm giá sao em",
                     "Dạ em chào anh ạ 😊\nBên em vách 10mm là 650k/m2 chưa VAT anh nhé, anh để lại sđt [sđt] em gọi tư vấn ạ")
    assert ps[1] == ("Giá 10mm: vậy là ok", "Dạ vâng anh ❤️")  # "Giá 10mm:" không bị coi là tên người
    assert ps[2] == ("Bao giờ lắp được em", "Dạ 3-5 ngày sau khi chốt kích thước chị nha")
    assert style.redact("mail a.b@x.vn, +84 912345678, mã 123456789") == "mail [email], [sđt], mã [số]"


def test_parse_facebook_fixes_encoding_and_order():
    fb = {"participants": [], "messages": [
        {"sender_name": "Kính Việt", "timestamp_ms": 2, "content": "Dạ em chào chị ạ".encode().decode("latin-1")},
        {"sender_name": "Chị Lan", "timestamp_ms": 1, "content": "Shop ơi".encode().decode("latin-1")},
        {"sender_name": "Chị Lan", "timestamp_ms": 3, "photos": [{}]},
    ]}
    convs = style.parse_facebook(json.dumps(fb), {"kinh viet"})
    assert style.pairs(convs) == [("Shop ơi", "Dạ em chào chị ạ")]
    with pytest.raises(style.Invalid):
        style.parse_facebook("{}", {"x"})


def test_import_api_dry_run_then_import_dedupes():
    body = {"format": "text", "content": PASTE, "staff_names": ["Lan CSKH"], "dry_run": True}
    r = client.post("/api/agent/style/import", json=body).json()
    assert r["conversations"] == 2 and r["pairs"] == 3 and r["added"] == 0 and len(r["samples"]) == 3
    assert client.get("/api/agent/style").json()["imported"] == 0
    body["dry_run"] = False
    assert client.post("/api/agent/style/import", json=body).json()["added"] == 3
    r = client.post("/api/agent/style/import", json=body).json()
    assert r["added"] == 0 and r["duplicates"] == 3
    bad = client.post("/api/agent/style/import", json={**body, "staff_names": ["Không ai"]})
    assert bad.status_code == 422 and "Không tìm thấy cặp" in bad.json()["detail"]
    assert client.delete("/api/agent/style/examples").json()["imported"] == 0


def test_guide_save_and_ai_draft(monkeypatch):
    assert client.put("/api/agent/style/guide", json={"style_guide": "- Xưng em, gọi anh/chị\n- Luôn có dạ, ạ"}).json()["style_guide"].startswith("- Xưng em")
    assert client.post("/api/agent/style/guide/draft").status_code == 422  # chưa đủ dữ liệu
    client.post("/api/agent/style/import", json={"format": "text", "content": PASTE * 2, "staff_names": ["Lan CSKH"]})
    for i in range(3):
        client.post("/api/agent/style/import", json={"format": "text", "content": f"Khách {i}: hỏi {i}\nLan CSKH: Dạ {i} ạ\nKhách {i}: ok", "staff_names": ["Lan CSKH"]})
    seen = {}
    monkeypatch.setattr(llm, "complete", lambda sys, user: seen.update(user=user) or "- Xưng em, thân thiện")
    assert client.post("/api/agent/style/guide/draft").json() == {"style_guide": "- Xưng em, thân thiện"}
    assert "Nhân viên: Dạ" in seen["user"]


def test_admin_only():
    assert anon.get("/api/agent/style").status_code == 401
    with db.pool().connection() as conn:
        conn.execute("UPDATE employees SET is_admin = false WHERE id = 'u1'")
    try:
        assert client.get("/api/agent/style").status_code == 403
    finally:
        with db.pool().connection() as conn:
            conn.execute("UPDATE employees SET is_admin = true WHERE id = 'u1'")


def test_similar_prefers_matching_examples_and_system_prompt():
    style.import_history("text", PASTE, ["Lan CSKH"], False)
    ex = style.similar("bao gio lap dat", k=2)
    assert ex[0]["reply"].startswith("Dạ 3-5 ngày")
    sys = llm._system("- Xưng em", ex)
    assert "- Xưng em" in sys and "Nhân viên: Dạ 3-5 ngày" in sys and "KHÔNG chép giá" in sys
    assert llm._system("", []) == llm.SYSTEM


def test_worker_passes_style_and_approval_teaches(monkeypatch):
    style.import_history("text", PASTE, ["Lan CSKH"], False)
    style.save_guide("- Xưng em")
    monkeypatch.setattr(store, "now", lambda: datetime(2026, 12, 24, 9, 0, tzinfo=store.TZ))
    monkeypatch.setenv("AGENT_DEBOUNCE_SECONDS", "0")
    monkeypatch.setattr(llm, "configured", lambda: True)
    got = {}

    def fake(msgs, name, ch, guide="", examples=None):
        got.update(guide=guide, examples=examples)
        return llm.Draft(reply="Dạ bên em lắp 3-5 ngày ạ", topic="lap_dat", risk="low", reason="", facts_used=[])

    monkeypatch.setattr(llm, "draft", fake)
    cid = client.post("/api/inbox/simulate", json={"channel": "zalo", "customer_name": "Chị Mai", "body": "Bao giờ lắp được vậy em"}).json()["id"]
    assert worker.process_one()
    assert got["guide"] == "- Xưng em" and got["examples"][0]["reply"].startswith("Dạ 3-5 ngày")
    d = client.get(f"/api/inbox/conversations/{cid}").json()["draft"]
    client.post(f"/api/inbox/drafts/{d['id']}/approve", json={"body": "Dạ 3-5 ngày làm việc chị nha"})
    with db.pool().connection() as conn:
        row = conn.execute("SELECT customer_text, reply FROM style_examples WHERE source = 'approved'").fetchone()
    assert row == {"customer_text": "Bao giờ lắp được vậy em", "reply": "Dạ 3-5 ngày làm việc chị nha"}
    assert client.get("/api/agent/style").json()["approved"] == 1
