"""Kênh Zalo cá nhân: số Zalo chung của công ty, đăng nhập và giữ phiên ở zalo-bridge (Node, zca-js).

Backend không giữ cookie/imei: phiên đăng nhập chỉ nằm trên máy chạy bridge.
Backend gọi bridge để gửi tin, xem trạng thái, lấy QR; bridge đẩy tin về /api/bridge/zalo-personal/events.
Hai bên xác thực nhau bằng ZALO_BRIDGE_SECRET.
"""

import hmac
import json
import os
import urllib.error
import urllib.request

from app.agent import policy


class BridgeError(Exception):
    pass


class Unauthorized(Exception):
    pass


def _url() -> str:
    return os.environ.get("ZALO_BRIDGE_URL", "").rstrip("/")


def _secret() -> str:
    return os.environ.get("ZALO_BRIDGE_SECRET", "")


def configured() -> bool:
    return bool(_url() and _secret())


def check_secret(given: str | None) -> None:
    if not configured() or not given or not hmac.compare_digest(given, _secret()):
        raise Unauthorized


def _call(method: str, path: str, payload: dict | None = None, timeout: float = 15) -> dict:
    if not configured():
        raise BridgeError("Chưa cấu hình ZALO_BRIDGE_URL và ZALO_BRIDGE_SECRET")
    req = urllib.request.Request(
        _url() + path,
        data=None if payload is None else json.dumps(payload).encode(),
        method=method,
        headers={"Content-Type": "application/json", "X-Bridge-Secret": _secret()},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read(2_000_000) or b"{}")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read(65536)).get("error")
        except (ValueError, AttributeError):
            msg = None
        raise BridgeError(msg or f"zalo-bridge trả lỗi {e.code}") from e
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise BridgeError(f"Không kết nối được zalo-bridge: {e}") from e


def send(external_user_id: str, text: str) -> str | None:
    """Nhóm lưu với tiền tố "g:". Bridge giãn nhịp gửi như người thật nên có thể chờ vài giây."""
    is_group = external_user_id.startswith("g:")
    res = _call("POST", "/send", {"thread_id": external_user_id.removeprefix("g:"), "is_group": is_group, "text": text}, timeout=60)
    return str(res["msg_id"]) if res.get("msg_id") else None


def quality(conn) -> dict:
    """Đánh giá nháp trên kênh này: trong REVIEW_WINDOW nháp người đã xử lý gần nhất, bao nhiêu được duyệt nguyên văn."""
    r = conn.execute(
        """SELECT count(*) AS reviewed, count(*) FILTER (WHERE status = 'approved') AS exact,
                  count(*) FILTER (WHERE status = 'edited') AS edited, count(*) FILTER (WHERE status = 'rejected') AS rejected
           FROM (SELECT d.status FROM inbox_drafts d JOIN inbox_conversations c ON c.id = d.conversation_id
                 WHERE c.channel = 'zalo_personal' AND d.status IN ('approved', 'edited', 'rejected')
                 ORDER BY d.decided_at DESC LIMIT %s) x""",
        (policy.PERSONAL_WINDOW,),
    ).fetchone()
    return {**r, "window": policy.PERSONAL_WINDOW, "auto_blocked": policy.personal_gate(r["exact"], r["reviewed"])}


def status(conn) -> dict:
    out = {"configured": configured(), "state": "off", "account_name": None, "qr": None, "error": None, "sync": None,
           "quality": quality(conn)}
    if not configured():
        return out
    try:
        res = _call("GET", "/status", timeout=5)
        out.update({k: res.get(k) for k in ("state", "account_name", "qr", "error", "sync")})
    except BridgeError as e:
        out.update(state="bridge_down", error=str(e))
    return out


def command(name: str, days: int = 30) -> None:
    """login (lấy QR mới), logout (xoá phiên trên bridge), sync (đồng bộ tin cũ `days` ngày từ điện thoại)."""
    path = {"login": "/login", "logout": "/logout", "sync": "/sync-history"}[name]
    _call("POST", path, {"days": days} if name == "sync" else None)
