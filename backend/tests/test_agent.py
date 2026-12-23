import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.agent import llm, tools


# ---------- tools: dữ liệu giả lập từ migration 012 ----------

def test_search_products_without_diacritics():
    r = tools.search_products("vach kinh 10mm")
    assert r[0]["code"] == "VK-CL10" and r[0]["price_vnd"] == 650000
    assert {"warehouse": "Kho Tổng Thủ Đức", "qty": 320.0} in r[0]["stock"]
    assert tools.search_products("xyz khong co") == []


def test_faq_and_orders_and_quotes():
    assert "8h00" in tools.search_faq("gio lam viec")[0]["answer"]
    o = tools.find_orders(phone="0900.000.201")
    assert o[0]["code"] == "SO-2026-0201" and o[0]["status"] == "đã giao" and o[0]["items"] == ["Cửa kính bản lề sàn 10mm x 1 bộ"]
    assert tools.find_orders(code="so-2026-0205")[0]["remaining_vnd"] == 20700000
    assert "error" in tools.find_orders()[0] and "error" in tools.find_orders(code="SO-0")[0]
    assert tools.get_quotation(code="BG-2026-045")[0]["status"] == "đã gửi khách"


def test_run_rejects_bad_calls():
    assert "error" in tools.run("drop_table", {})[0]
    assert "error" in tools.run("search_products", {"query": 1})[0]
    assert "error" in tools.run("search_products", {"evil": "x"})[0]
    assert "error" in tools.run("search_products", {})[0]


# ---------- llm: DeepSeek giả (API chuẩn OpenAI) ----------

class FakeLLM(BaseHTTPRequestHandler):
    replies: list = []
    requests: list = []
    status = 200

    def do_POST(self):
        FakeLLM.requests.append((self.path, self.headers["Authorization"], json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        body = json.dumps({"choices": [{"message": FakeLLM.replies.pop(0)}]} if FakeLLM.status == 200 else {"error": "x"}).encode()
        self.send_response(FakeLLM.status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def llm_url():
    srv = HTTPServer(("127.0.0.1", 0), FakeLLM)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


@pytest.fixture(autouse=True)
def env(monkeypatch, llm_url):
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("LLM_BASE_URL", llm_url)
    FakeLLM.replies, FakeLLM.requests, FakeLLM.status = [], [], 200


def tool_call(name, args, id="c1"):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


ANSWER = {"reply": "Dạ vách kính 10mm bên em 650.000đ/m2 chưa VAT ạ", "topic": "hoi_gia", "risk": "low", "reason": "giá từ bảng giá"}
MSGS = [{"direction": "in", "body": "Cho anh hỏi giá vách kính 10mm"}]


def test_draft_runs_tools_and_records_facts():
    FakeLLM.replies = [tool_call("search_products", {"query": "vach kinh 10mm"}), {"role": "assistant", "content": "```json\n" + json.dumps(ANSWER) + "\n```"}]
    d = llm.draft(MSGS, "Anh Hoàng", "zalo")
    assert d.reply == ANSWER["reply"] and d.topic == "hoi_gia" and d.risk == "low"
    assert d.facts_used[0]["tool"] == "search_products" and d.facts_used[0]["result"][0]["code"] == "VK-CL10"
    (path, auth, first), (_, _, second) = FakeLLM.requests
    assert path == "/chat/completions" and auth == "Bearer sk-test" and first["model"] == "deepseek-chat"
    assert "Khách: Cho anh hỏi giá vách kính 10mm" in first["messages"][1]["content"]
    assert {t["function"]["name"] for t in first["tools"]} == {"search_products", "search_faq", "find_orders", "get_quotation"}
    tool_msg = second["messages"][-1]
    assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "c1" and "VK-CL10" in tool_msg["content"]


def test_draft_errors():
    FakeLLM.replies = [{"role": "assistant", "content": "Dạ em chào anh"}]  # không phải JSON
    with pytest.raises(llm.LLMError, match="JSON"):
        llm.draft(MSGS, "A", "zalo")
    FakeLLM.replies = [{"role": "assistant", "content": json.dumps({**ANSWER, "topic": "bay_ra"})}]
    with pytest.raises(llm.LLMError):
        llm.draft(MSGS, "A", "zalo")
    FakeLLM.replies = [tool_call("search_faq", {"query": "x"}) for _ in range(llm.MAX_ROUNDS)]
    with pytest.raises(llm.LLMError, match="quá"):
        llm.draft(MSGS, "A", "zalo")
    FakeLLM.status = 401
    with pytest.raises(llm.LLMError, match="không hợp lệ"):
        llm.draft(MSGS, "A", "zalo")


def test_draft_needs_key(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY")
    with pytest.raises(llm.LLMError, match="LLM_API_KEY"):
        llm.draft(MSGS, "A", "zalo")
