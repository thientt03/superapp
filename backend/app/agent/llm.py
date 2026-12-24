"""Gọi LLM soạn câu trả lời CSKH. File DUY NHẤT biết đang dùng nhà cung cấp nào.

Hiện dùng DeepSeek qua API chuẩn OpenAI (/chat/completions + function calling). Đổi nhà cung cấp, hoặc tách
ra service riêng, chỉ cần sửa file này: phần còn lại chỉ gọi draft() và nhận Draft.

Biến môi trường: LLM_API_KEY (bắt buộc), LLM_BASE_URL (mặc định https://api.deepseek.com), LLM_MODEL (mặc định deepseek-chat).
"""

import json
import os
import re
import urllib.error
import urllib.request
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app.agent import tools

MAX_ROUNDS = 5  # số lượt gọi tool tối đa trước khi bắt buộc trả lời
TIMEOUT = 60

Topic = Literal[
    "chao_hoi", "gio_lam_viec", "dia_chi", "hoi_gia", "ton_kho", "don_hang", "bao_gia",
    "khao_sat", "lap_dat", "bao_hanh", "thanh_toan", "khieu_nai", "hoan_tien", "giam_gia", "khac",
]


class LLMError(Exception):
    pass


class _Answer(BaseModel):
    """Phần AI tự viết (đã kiểm tra schema)."""
    reply: str = Field(min_length=1, max_length=2000)
    topic: Topic
    risk: Literal["low", "medium", "high"]
    reason: str = Field(max_length=500)


class Draft(_Answer):
    facts_used: list[dict]  # do code ghi lại từ các tool đã chạy, không phải AI tự khai


SYSTEM = """Bạn là nhân viên chăm sóc khách hàng của một công ty kính và nội thất (vách kính, cửa kính, gương, kính trang trí).
Viết câu trả lời tiếp theo cho khách trong hội thoại, bằng tiếng Việt, xưng "em", gọi khách là anh/chị theo cách khách xưng hô.
Ngắn gọn, lịch sự, tự nhiên như nhắn Zalo/Messenger, không dùng markdown.

Quy tắc bắt buộc:
- Giá, tồn kho, trạng thái đơn hàng, báo giá, giờ làm việc, chính sách: CHỈ lấy từ kết quả công cụ. Không có dữ liệu thì không được bịa,
  hãy nói sẽ kiểm tra và phản hồi lại, và đặt risk = "high".
- Không hứa giảm giá, không hứa ngày giao/lắp nếu dữ liệu không ghi, không nhận lỗi thay công ty.
- Tra đơn hàng/báo giá cần mã hoặc số điện thoại: nếu khách chưa cho thì hỏi lại.
- Khiếu nại, đòi hoàn tiền, xin giảm giá, khách bực bội: vẫn soạn câu trả lời xoa dịu nhưng risk = "high".

Khi đã đủ thông tin, trả lời DUY NHẤT một object JSON, không kèm chữ nào khác:
{"reply": "<câu gửi khách>", "topic": "<một trong: chao_hoi gio_lam_viec dia_chi hoi_gia ton_kho don_hang bao_gia khao_sat lap_dat bao_hanh thanh_toan khieu_nai hoan_tien giam_gia khac>",
 "risk": "low|medium|high", "reason": "<vì sao trả lời như vậy, dữ liệu nào đã dùng, điều gì cần người kiểm tra>"}"""


def configured() -> bool:
    return bool(os.environ.get("LLM_API_KEY", "").strip())


def _config() -> tuple[str, str, str]:
    key = os.environ.get("LLM_API_KEY", "").strip()
    if not key:
        raise LLMError("Chưa cấu hình LLM_API_KEY")
    base = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com").rstrip("/")
    return key, base, os.environ.get("LLM_MODEL", "deepseek-chat")


def _chat(messages: list[dict], with_tools: bool = True) -> dict:
    key, base, model = _config()
    payload = {"model": model, "messages": messages, "temperature": 0.3}
    if with_tools:
        payload["tools"] = [{"type": "function", "function": t} for t in tools.TOOLS]
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            data = json.loads(r.read(4_000_000))
    except urllib.error.HTTPError as e:
        detail = e.read(2000).decode(errors="replace")
        if e.code in (401, 403):
            raise LLMError("Khoá LLM_API_KEY không hợp lệ") from e
        if e.code == 402:
            raise LLMError("Tài khoản LLM hết số dư") from e
        if e.code == 429:
            raise LLMError("LLM đang giới hạn tốc độ, thử lại sau") from e
        raise LLMError(f"LLM lỗi {e.code}: {detail[:200]}") from e
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        raise LLMError(f"Không gọi được LLM: {e}") from e
    try:
        return data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as e:
        raise LLMError("LLM trả về sai định dạng") from e


def _transcript(messages: list[dict], customer_name: str, channel: str) -> str:
    who = {"in": "Khách", "out": "Nhân viên"}
    lines = [f"{who[m['direction']]}: {m['body']}" for m in messages[-30:]]
    return f"Kênh: {channel}. Tên khách: {customer_name}.\nHội thoại (cũ → mới):\n" + "\n".join(lines)


def _parse(content: str) -> _Answer:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (content or "").strip())
    try:
        return _Answer.model_validate_json(text)
    except ValidationError as e:
        raise LLMError(f"LLM trả lời không đúng định dạng JSON yêu cầu: {text[:200]}") from e


def _system(style_guide: str, examples: list[dict]) -> str:
    """Văn phong nhân viên thật: bản mô tả + vài cặp hỏi/đáp giống tình huống hiện tại (few-shot)."""
    parts = [SYSTEM]
    if style_guide.strip():
        parts.append("Văn phong của nhân viên công ty, hãy viết đúng như vậy:\n" + style_guide.strip())
    if examples:
        shots = "\n\n".join(f"Khách: {e['customer_text']}\nNhân viên: {e['reply']}" for e in examples)
        parts.append("Ví dụ nhân viên đã trả lời khách (học giọng văn, cách xưng hô, độ dài; KHÔNG chép giá/số liệu trong ví dụ, "
                     "số liệu chỉ lấy từ công cụ):\n" + shots)
    return "\n\n".join(parts)


def complete(system: str, user: str) -> str:
    """Một lượt hỏi-đáp văn bản, không công cụ (vd. soạn bản mô tả văn phong)."""
    msg = _chat([{"role": "system", "content": system}, {"role": "user", "content": user}], with_tools=False)
    text = (msg.get("content") or "").strip()
    if not text:
        raise LLMError("LLM trả lời rỗng")
    return text


def draft(messages: list[dict], customer_name: str, channel: str, style_guide: str = "", examples: list[dict] | None = None) -> Draft:
    """messages: [{"direction": "in"|"out", "body": str}], tin cuối nên là của khách."""
    convo = [
        {"role": "system", "content": _system(style_guide, examples or [])},
        {"role": "user", "content": _transcript(messages, customer_name, channel)},
    ]
    facts: list[dict] = []
    for _ in range(MAX_ROUNDS):
        msg = _chat(convo)
        calls = msg.get("tool_calls") or []
        if not calls:
            return Draft(**_parse(msg.get("content", "")).model_dump(), facts_used=facts)
        convo.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for c in calls:
            name = c.get("function", {}).get("name", "")
            try:
                args = json.loads(c.get("function", {}).get("arguments") or "{}")
            except json.JSONDecodeError:
                args = None
            result = tools.run(name, args) if args is not None else [{"error": "Tham số không phải JSON"}]
            facts.append({"tool": name, "args": args, "result": result})
            convo.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": json.dumps(result, ensure_ascii=False)})
    raise LLMError(f"LLM gọi công cụ quá {MAX_ROUNDS} lượt mà chưa trả lời")
