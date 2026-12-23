"""Gọi CSKH Agent (project cskh-agent) để gợi ý trả lời trong hộp thư.

API key của agent chỉ nằm ở backend ERP, trình duyệt không thấy.
"""

import json
import os
import urllib.error
import urllib.request

from app import db

HISTORY = 30  # số tin gần nhất gửi cho agent
TIMEOUT = 60  # agent có thể phải gọi công cụ, chờ lâu hơn gửi tin thường


class Disabled(Exception):
    pass


class NotFound(Exception):
    pass


class Invalid(Exception):
    pass


class AgentError(Exception):
    pass


def _conf() -> tuple[str, str] | None:
    url, key = os.environ.get("CSKH_AGENT_URL"), os.environ.get("CSKH_AGENT_KEY")
    return (url.rstrip("/"), key) if url and key else None


def enabled() -> bool:
    return _conf() is not None


def _post(path: str, payload: dict, timeout: int = TIMEOUT) -> dict | None:
    conf = _conf()
    if conf is None:
        raise Disabled
    url, key = conf
    req = urllib.request.Request(
        url + path,
        data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(256 * 1024)
            return json.loads(body) if body else None
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read(65536)).get("detail")
        except (ValueError, AttributeError):
            detail = None
        msg = detail if isinstance(detail, str) else f"lỗi HTTP {e.code}"
        raise AgentError(f"Trợ lý AI: {msg}") from e
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise AgentError("Không kết nối được trợ lý AI") from e


def suggest(conv_id: int) -> dict:
    if not enabled():
        raise Disabled
    with db.pool().connection() as conn:
        c = conn.execute(
            "SELECT id, channel, customer_name FROM inbox_conversations WHERE id = %s", (conv_id,)
        ).fetchone()
        if c is None:
            raise NotFound
        rows = conn.execute(
            """SELECT direction, body FROM (
                 SELECT direction, body, created_at, id FROM inbox_messages WHERE conversation_id = %s
                 ORDER BY created_at DESC, id DESC LIMIT %s
               ) x ORDER BY created_at, id""",
            (conv_id, HISTORY),
        ).fetchall()
    if not rows or rows[-1]["direction"] != "in":
        raise Invalid("Tin cuối không phải của khách, chưa có gì để gợi ý")
    res = _post(
        "/v1/replies",
        {
            "messages": [{"role": "customer" if r["direction"] == "in" else "agent", "text": r["body"]} for r in rows],
            "conversation_ref": f"erp-inbox-{c['id']}",
            "customer_name": c["customer_name"][:200],
            "channel": c["channel"],
        },
    )
    keys = ("id", "reply", "confidence", "needs_human", "reason")
    if not isinstance(res, dict) or any(k not in res for k in keys):
        raise AgentError("Trợ lý AI trả kết quả không hợp lệ")
    return {k: res[k] for k in keys}


def feedback(suggestion_id: int, final_text: str) -> None:
    """Báo agent câu nhân viên thực sự gửi (để đo AI phải sửa bao nhiêu). Lỗi thì bỏ qua: tin đã gửi cho khách rồi."""
    if not enabled():
        return
    try:
        _post(f"/v1/replies/{suggestion_id}/feedback", {"sent": True, "final_text": final_text[:4000]}, timeout=5)
    except AgentError:
        pass
