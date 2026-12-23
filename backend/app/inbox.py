"""Hộp thư chung: gom tin nhắn Zalo OA và Fanpage Facebook về một nơi.

Kênh chưa có token trong biến môi trường thì chạy chế độ giả lập: trả lời chỉ lưu vào DB,
tin đến tạo bằng /api/inbox/simulate. Điền token là chạy thật, không cần đổi code.
"""

import hashlib
import hmac
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from app import db, notifications, store
from app.schemas import (
    ChannelInfo,
    Conversation,
    ConversationDetail,
    ConversationUpdate,
    Employee,
    InboxMessage,
)

FB_GRAPH = "https://graph.facebook.com/v21.0/me/messages"
ZALO_CS = "https://openapi.zalo.me/v3.0/oa/message/cs"
CHANNEL_NAMES = {"zalo": "Zalo", "facebook": "Facebook"}


class NotFound(Exception):
    pass


class Invalid(Exception):
    pass


class Conflict(Exception):
    pass


class ChannelError(Exception):
    pass


# ---------- Cấu hình kênh ----------


def _token(channel: str) -> str | None:
    return os.environ.get("ZALO_OA_ACCESS_TOKEN" if channel == "zalo" else "FB_PAGE_ACCESS_TOKEN") or None


def channels() -> list[ChannelInfo]:
    return [ChannelInfo(channel=c, connected=_token(c) is not None) for c in ("zalo", "facebook")]


def _post_json(url: str, payload: dict, headers: dict[str, str]) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", **headers}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read(65536) or b"{}")
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise ChannelError(f"Không gửi được tin qua kênh: {e}") from e


def _send(channel: str, external_user_id: str, text: str) -> None:
    token = _token(channel)
    if token is None:
        return  # giả lập
    if channel == "facebook":
        res = _post_json(
            f"{FB_GRAPH}?access_token={urllib.parse.quote(token)}",
            {"recipient": {"id": external_user_id}, "messaging_type": "RESPONSE", "message": {"text": text}},
            {},
        )
        if "error" in res:
            raise ChannelError("Facebook từ chối tin nhắn: " + str(res["error"].get("message", ""))[:200])
    else:
        res = _post_json(
            ZALO_CS,
            {"recipient": {"user_id": external_user_id}, "message": {"text": text}},
            {"access_token": token},
        )
        if res.get("error", 0) != 0:
            raise ChannelError("Zalo từ chối tin nhắn: " + str(res.get("message", ""))[:200])


# ---------- Đọc / ghi hội thoại ----------

SELECT = """
SELECT c.*, COALESCE((
  SELECT json_agg(json_build_object('id', e.id, 'full_name', e.full_name, 'avatar_url', e.avatar_url) ORDER BY e.full_name)
  FROM inbox_assignees a JOIN employees e ON e.id = a.employee_id WHERE a.conversation_id = c.id
), '[]') AS assignees
FROM inbox_conversations c
"""


def _iso(t: datetime) -> str:
    return t.astimezone(store.TZ).isoformat()


def _conv(r: dict) -> dict:
    return dict(
        id=r["id"],
        channel=r["channel"],
        customer_name=r["customer_name"],
        customer_avatar=r["customer_avatar"],
        assignees=[Employee(**a) for a in r["assignees"]],
        status=r["status"],
        unread=r["unread"],
        last_message_at=_iso(r["last_message_at"]),
        last_message_preview=r["last_message_preview"],
    )


def _row(conn, conv_id: int, lock: bool = False) -> dict:
    r = conn.execute(f"{SELECT} WHERE c.id = %s" + (" FOR UPDATE OF c" if lock else ""), (conv_id,)).fetchone()
    if r is None:
        raise NotFound
    return r


def list_conversations(user_id: str, channel: str | None, status: str | None, mine: bool) -> list[Conversation]:
    where, args = [], []
    if channel:
        where.append("c.channel = %s")
        args.append(channel)
    if status:
        where.append("c.status = %s")
        args.append(status)
    if mine:
        where.append("EXISTS (SELECT 1 FROM inbox_assignees a WHERE a.conversation_id = c.id AND a.employee_id = %s)")
        args.append(user_id)
    sql = SELECT + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY c.last_message_at DESC, c.id DESC LIMIT 200"
    with db.pool().connection() as conn:
        return [Conversation(**_conv(r)) for r in conn.execute(sql, args).fetchall()]


def _detail(conn, conv_id: int) -> ConversationDetail:
    r = _row(conn, conv_id)
    msgs = conn.execute(
        """SELECT * FROM (
             SELECT m.*, e.full_name AS s_name, e.avatar_url AS s_avatar
             FROM inbox_messages m LEFT JOIN employees e ON e.id = m.sender_id
             WHERE m.conversation_id = %s ORDER BY m.created_at DESC, m.id DESC LIMIT 500
           ) x ORDER BY created_at, id""",
        (conv_id,),
    ).fetchall()
    return ConversationDetail(
        **_conv(r),
        messages=[
            InboxMessage(
                id=m["id"],
                direction=m["direction"],
                body=m["body"],
                sender=Employee(id=m["sender_id"], full_name=m["s_name"], avatar_url=m["s_avatar"]) if m["sender_id"] else None,
                created_at=_iso(m["created_at"]),
            )
            for m in msgs
        ],
    )


def get_conversation(conv_id: int) -> ConversationDetail:
    """Mở hội thoại = đã đọc."""
    with db.pool().connection() as conn:
        if conn.execute("UPDATE inbox_conversations SET unread = 0 WHERE id = %s", (conv_id,)).rowcount == 0:
            raise NotFound
        return _detail(conn, conv_id)


def reply(user_id: str, conv_id: int, body: str) -> ConversationDetail:
    with db.pool().connection() as conn:
        r = _row(conn, conv_id)
    # Gửi ra ngoài trước, không giữ transaction trong lúc chờ Zalo/Facebook; gửi lỗi thì không lưu
    _send(r["channel"], r["external_user_id"], body)
    with db.pool().connection() as conn, conn.transaction():
        now = store.now()
        conn.execute(
            "INSERT INTO inbox_messages (conversation_id, direction, body, sender_id, created_at) VALUES (%s, 'out', %s, %s, %s)",
            (conv_id, body, user_id, now),
        )
        conn.execute(
            "UPDATE inbox_conversations SET unread = 0, last_message_at = %s, last_message_preview = %s WHERE id = %s",
            (now, body[:200], conv_id),
        )
        return _detail(conn, conv_id)


def _assignee_ids(conn, conv_id: int) -> list[str]:
    return [r["employee_id"] for r in conn.execute("SELECT employee_id FROM inbox_assignees WHERE conversation_id = %s", (conv_id,))]


def update(user_id: str, conv_id: int, body: ConversationUpdate) -> ConversationDetail:
    with db.pool().connection() as conn, conn.transaction():
        r = _row(conn, conv_id, lock=True)
        if body.assignee_ids is not None:
            before = set(_assignee_ids(conn, conv_id))
            ids = list(dict.fromkeys(body.assignee_ids))
            found = conn.execute("SELECT count(*) AS n FROM employees WHERE id = ANY(%s)", (ids,)).fetchone()["n"]
            if found != len(ids):
                raise Invalid("Không tìm thấy nhân viên được giao")
            conn.execute("DELETE FROM inbox_assignees WHERE conversation_id = %s", (conv_id,))
            if ids:
                conn.execute(
                    "INSERT INTO inbox_assignees (conversation_id, employee_id) SELECT %s, unnest(%s::text[])",
                    (conv_id, ids),
                )
            # Báo cho người mới được giao, trừ người tự giao cho mình
            added = [e for e in ids if e not in before and e != user_id]
            notifications.notify(conn, added, "inbox_assigned", conv_id, f"Bạn được giao hội thoại {r['customer_name']}",
                                 r["last_message_preview"], f"/crm/inbox?c={conv_id}")
        if body.status is not None:
            conn.execute("UPDATE inbox_conversations SET status = %s WHERE id = %s", (body.status, conv_id))
        return _detail(conn, conv_id)


def ingest(channel: str, external_user_id: str, name: str, text: str, external_message_id: str | None, at: datetime) -> int:
    """Lưu một tin khách gửi đến. Tin trùng (webhook gửi lại) bị bỏ qua. Trả về id hội thoại."""
    text = text.strip()[:2000]
    if not text:
        raise Invalid("Tin nhắn trống")
    with db.pool().connection() as conn, conn.transaction():
        conv_id = conn.execute(
            """INSERT INTO inbox_conversations (channel, external_user_id, customer_name, last_message_at)
               VALUES (%s, %s, %s, %s)
               ON CONFLICT (channel, external_user_id) DO UPDATE SET channel = EXCLUDED.channel
               RETURNING id""",
            (channel, external_user_id[:128], name[:200], at),
        ).fetchone()["id"]
        inserted = conn.execute(
            """INSERT INTO inbox_messages (conversation_id, direction, body, external_message_id, created_at)
               VALUES (%s, 'in', %s, %s, %s) ON CONFLICT (conversation_id, external_message_id) DO NOTHING""",
            (conv_id, text, external_message_id, at),
        ).rowcount
        if inserted:
            # Khách nhắn lại thì mở lại hội thoại đã xử lý
            conn.execute(
                """UPDATE inbox_conversations SET unread = unread + 1, status = 'open',
                   last_message_at = GREATEST(last_message_at, %s), last_message_preview = %s WHERE id = %s""",
                (at, text[:200], conv_id),
            )
            notifications.notify(conn, _assignee_ids(conn, conv_id), "inbox_message", conv_id,
                                 f"Tin mới từ {name[:100]}", text, f"/crm/inbox?c={conv_id}")
    return conv_id


def simulate(channel: str, customer_name: str, body: str) -> ConversationDetail:
    if _token(channel) is not None:
        raise Conflict(f"Kênh {CHANNEL_NAMES[channel]} đã kết nối thật, không giả lập tin đến")
    ext = "sim-" + hashlib.sha256(customer_name.casefold().encode()).hexdigest()[:16]
    conv_id = ingest(channel, ext, customer_name, body, None, store.now())
    with db.pool().connection() as conn:
        return _detail(conn, conv_id)


# ---------- Webhook ----------


def _placeholder_name(channel: str, external_user_id: str) -> str:
    # shortcut: chưa gọi API lấy tên/ảnh khách, hiện tên tạm; nâng cấp khi đã có token thật
    return f"Khách {CHANNEL_NAMES[channel]} …{external_user_id[-4:]}"


def facebook_verify(mode: str | None, verify_token: str | None, challenge: str | None) -> str:
    expected = os.environ.get("FB_VERIFY_TOKEN")
    if not expected or mode != "subscribe" or not verify_token or challenge is None:
        raise Invalid("Xác minh webhook không hợp lệ")
    if not hmac.compare_digest(verify_token, expected):
        raise Invalid("Xác minh webhook không hợp lệ")
    return challenge


def facebook_webhook(raw: bytes, signature: str | None) -> int:
    secret = os.environ.get("FB_APP_SECRET")
    if not secret:
        raise NotFound  # kênh chưa cấu hình: không nhận tin từ bên ngoài
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not signature or not hmac.compare_digest(signature, expected):
        raise Invalid("Chữ ký webhook không hợp lệ")
    data = json.loads(raw)
    n = 0
    for entry in data.get("entry", []) if isinstance(data, dict) else []:
        for ev in entry.get("messaging", []):
            msg = ev.get("message") or {}
            sender = str((ev.get("sender") or {}).get("id", ""))
            if not sender or msg.get("is_echo") or not isinstance(msg.get("text"), str) or not msg["text"].strip():
                continue
            at = datetime.fromtimestamp(ev.get("timestamp", 0) / 1000, store.TZ) if ev.get("timestamp") else store.now()
            ingest("facebook", sender, _placeholder_name("facebook", sender), msg["text"], msg.get("mid"), at)
            n += 1
    return n


def zalo_webhook(raw: bytes, signature: str | None) -> int:
    app_id, secret = os.environ.get("ZALO_APP_ID"), os.environ.get("ZALO_OA_SECRET")
    if not app_id or not secret:
        raise NotFound
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise Invalid("Dữ liệu webhook không hợp lệ")
    # Zalo ký: sha256(app_id + body gốc + timestamp + OA secret), gửi ở header X-ZEvent-Signature: mac=<hex>
    mac = hashlib.sha256((app_id + raw.decode() + str(data.get("timestamp", "")) + secret).encode()).hexdigest()
    if not signature or not hmac.compare_digest(signature.removeprefix("mac="), mac):
        raise Invalid("Chữ ký webhook không hợp lệ")
    if data.get("event_name") != "user_send_text":
        return 0
    sender = str((data.get("sender") or {}).get("id", ""))
    msg = data.get("message") or {}
    if not sender or not isinstance(msg.get("text"), str) or not msg["text"].strip():
        return 0
    ts = data.get("timestamp")
    at = datetime.fromtimestamp(int(ts) / 1000, store.TZ) if str(ts or "").isdigit() else store.now()
    ingest("zalo", sender, _placeholder_name("zalo", sender), msg["text"], msg.get("msg_id"), at)
    return 1
