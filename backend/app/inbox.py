"""Hộp thư chung: gom tin nhắn Zalo OA, Fanpage Facebook và Zalo cá nhân (số chung công ty) về một nơi.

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
from datetime import datetime, timedelta

from app import db, notifications, rbac, store, zalo_personal
from app.agent import jobs, style
from app.schemas import (
    ChannelInfo,
    Conversation,
    ConversationDetail,
    ConversationUpdate,
    DraftOut,
    Employee,
    InboxMessage,
)

FB_GRAPH = "https://graph.facebook.com/v21.0/me/messages"
ZALO_CS = "https://openapi.zalo.me/v3.0/oa/message/cs"
CHANNEL_NAMES = {"zalo": "Zalo", "facebook": "Facebook", "zalo_personal": "Zalo cá nhân"}
ENV = {"zalo": "ZALO_OA_ACCESS_TOKEN", "facebook": "FB_PAGE_ACCESS_TOKEN", "zalo_personal": "ZALO_BRIDGE_URL"}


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
    return os.environ.get(ENV[channel]) or None


def channels() -> list[ChannelInfo]:
    return [ChannelInfo(channel=c, connected=_token(c) is not None) for c in ENV]


def _post_json(url: str, payload: dict, headers: dict[str, str]) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", **headers}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read(65536) or b"{}")
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise ChannelError(f"Không gửi được tin qua kênh: {e}") from e


def _send(channel: str, external_user_id: str, text: str) -> str | None:
    """Trả về id tin trên kênh nếu kênh cho biết (Zalo cá nhân dùng để bỏ trùng tin vọng lại)."""
    token = _token(channel)
    if token is None:
        return None  # giả lập
    if channel == "zalo_personal":
        try:
            return zalo_personal.send(external_user_id, text)
        except zalo_personal.BridgeError as e:
            raise ChannelError(str(e)) from e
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
    return None


# ---------- Đọc / ghi hội thoại ----------

SELECT = """
SELECT c.*, COALESCE((
  SELECT json_agg(json_build_object('id', e.id, 'full_name', e.full_name, 'avatar_url', e.avatar_url) ORDER BY e.full_name)
  FROM inbox_assignees a JOIN employees e ON e.id = a.employee_id WHERE a.conversation_id = c.id
), '[]') AS assignees,
EXISTS (SELECT 1 FROM inbox_drafts d WHERE d.conversation_id = c.id AND d.status = 'pending') AS has_draft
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
        has_draft=r["has_draft"],
        agent_enabled=r["agent_enabled"],
        is_group=r["is_group"],
    )


def _fact(f: dict) -> str:
    """Tóm tắt 1 lần tra cứu cho người duyệt: tool(tham số) → n kết quả / lỗi."""
    args = ", ".join(f"{k}={v}" for k, v in (f.get("args") or {}).items())
    res = f.get("result") or []
    ok = [x for x in res if "error" not in x]
    tail = f"{len(ok)} kết quả" if ok else (res[0].get("error", "không có kết quả") if res else "không có kết quả")
    return f"{f.get('tool')}({args}) → {tail}"


def _draft_out(d: dict) -> DraftOut:
    return DraftOut(
        id=d["id"], reply=d["reply"], topic=d["topic"], risk=d["risk"], reason=d["reason"],
        review_reason=d["review_reason"], facts=[_fact(f) for f in d["facts_used"]],
        created_at=_iso(d["created_at"]), expires_at=_iso(d["expires_at"]) if d["expires_at"] else None,
    )


def _row(conn, conv_id: int, lock: bool = False) -> dict:
    r = conn.execute(f"{SELECT} WHERE c.id = %s" + (" FOR UPDATE OF c" if lock else ""), (conv_id,)).fetchone()
    if r is None:
        raise NotFound
    return r


INBOX = "/crm/inbox"


def _visible(conn, p: rbac.Perms) -> tuple[str, list]:
    """Phạm vi CRM: của tôi = hội thoại giao cho tôi; phòng ban/chi nhánh = giao cho người trong đó hoặc chưa giao ai."""
    ids = rbac.visible_ids(conn, p, "crm")
    if ids is None:
        return "true", []
    cond = "EXISTS (SELECT 1 FROM inbox_assignees a WHERE a.conversation_id = c.id AND a.employee_id = ANY(%s))"
    if p.scope("crm") != "own":
        cond = f"({cond} OR NOT EXISTS (SELECT 1 FROM inbox_assignees a WHERE a.conversation_id = c.id))"
    return cond, [ids]


def guard(user_id: str, action: str = "view", conv_id: int | None = None, draft_id: int | None = None) -> None:
    """Kiểm quyền màn Hộp thư + hội thoại nằm trong phạm vi; ngoài phạm vi trả NotFound để không lộ dữ liệu."""
    with db.pool().connection() as conn:
        p = rbac.load(conn, user_id)
        if draft_id is not None:
            p.require(INBOX)
            d = conn.execute("SELECT conversation_id FROM inbox_drafts WHERE id = %s", (draft_id,)).fetchone()
            if d is None:
                raise NotFound
            conv_id = d["conversation_id"]
            # Người được giao hội thoại luôn duyệt được nháp của nó; người khác cần quyền Duyệt + phạm vi.
            if user_id in _assignee_ids(conn, conv_id):
                return
        p.require(INBOX, action)
        if conv_id is not None:
            cond, args = _visible(conn, p)
            if conn.execute(f"SELECT 1 FROM inbox_conversations c WHERE c.id = %s AND {cond}", (conv_id, *args)).fetchone() is None:
                raise NotFound


def list_conversations(user_id: str, channel: str | None, status: str | None, mine: bool, limit: int = 200,
                       before: tuple[datetime, int] | None = None) -> list[Conversation]:
    where, args = [], []
    if before:
        where.append("(c.last_message_at, c.id) < (%s, %s)")
        args += list(before)
    if channel:
        where.append("c.channel = %s")
        args.append(channel)
    if status:
        where.append("c.status = %s")
        args.append(status)
    if mine:
        where.append("EXISTS (SELECT 1 FROM inbox_assignees a WHERE a.conversation_id = c.id AND a.employee_id = %s)")
        args.append(user_id)
    with db.pool().connection() as conn:
        p = rbac.load(conn, user_id)
        p.require(INBOX)
        cond, extra = _visible(conn, p)
        where.append(cond)
        args += extra
        sql = SELECT + " WHERE " + " AND ".join(where) + " ORDER BY c.last_message_at DESC, c.id DESC LIMIT %s"
        return [Conversation(**_conv(r)) for r in conn.execute(sql, [*args, limit]).fetchall()]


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
                by_agent=m["by_agent"],
                sender_name=m["sender_name"],
            )
            for m in msgs
        ],
        draft=_draft_out(d) if (d := conn.execute(
            "SELECT * FROM inbox_drafts WHERE conversation_id = %s AND status = 'pending'", (conv_id,)
        ).fetchone()) else None,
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
    ext_id = _send(r["channel"], r["external_user_id"], body)
    with db.pool().connection() as conn, conn.transaction():
        now = store.now()
        _store_out(conn, conv_id, body, user_id, False, None, now, ext_id)
        _staff_replied(conn, conv_id, user_id, now)
        return _detail(conn, conv_id)


def _staff_replied(conn, conv_id: int, user_id: str | None, now: datetime) -> None:
    """Nhân viên tự trả lời (trên ERP hoặc từ điện thoại): bỏ nháp đang chờ và cho agent nghỉ ở hội thoại này một lúc."""
    conn.execute(
        "UPDATE inbox_drafts SET status = 'discarded', decided_by = %s, decided_at = %s WHERE conversation_id = %s AND status = 'pending'",
        (user_id, now, conv_id),
    )
    conn.execute(
        "UPDATE inbox_conversations SET agent_paused_until = %s WHERE id = %s",
        (now + timedelta(minutes=jobs.settings(conn)["pause_minutes"]), conv_id),
    )


def _store_out(conn, conv_id: int, body: str, sender_id: str | None, by_agent: bool, draft_id: int | None, now: datetime,
               ext_id: str | None = None) -> None:
    conn.execute(
        """INSERT INTO inbox_messages (conversation_id, direction, body, sender_id, by_agent, draft_id, created_at, external_message_id)
           VALUES (%s, 'out', %s, %s, %s, %s, %s, %s) ON CONFLICT (conversation_id, external_message_id) DO NOTHING""",
        (conv_id, body, sender_id, by_agent, draft_id, now, ext_id),
    )
    conn.execute(
        "UPDATE inbox_conversations SET unread = 0, last_message_at = %s, last_message_preview = %s WHERE id = %s",
        (now, body[:200], conv_id),
    )


# ---------- Nháp của agent ----------


def deliver_draft(draft_id: int, text: str, status: str, user_id: str | None) -> None:
    """Gửi nháp đang ở trạng thái 'sending'. user_id None = agent tự gửi. Kênh lỗi thì nháp quay về 'pending'."""
    with db.pool().connection() as conn:
        r = conn.execute(
            """SELECT c.id, c.channel, c.external_user_id FROM inbox_drafts d JOIN inbox_conversations c ON c.id = d.conversation_id
               WHERE d.id = %s AND d.status = 'sending'""",
            (draft_id,),
        ).fetchone()
    if r is None:
        raise Conflict("Nháp không còn ở trạng thái gửi")
    try:
        ext_id = _send(r["channel"], r["external_user_id"], text)
    except ChannelError:
        with db.pool().connection() as conn:
            conn.execute("UPDATE inbox_drafts SET status = 'pending' WHERE id = %s AND status = 'sending'", (draft_id,))
        raise
    with db.pool().connection() as conn, conn.transaction():
        now = store.now()
        _store_out(conn, r["id"], text, user_id, user_id is None, draft_id, now, ext_id)
        d = conn.execute(
            "UPDATE inbox_drafts SET status = %s, final_text = %s, decided_by = %s, decided_at = %s WHERE id = %s RETURNING *",
            (status, text, user_id, now, draft_id),
        ).fetchone()
        if user_id is not None:  # người đã duyệt/sửa = câu trả lời đúng văn phong, agent học thêm
            style.learn_from_draft(conn, d, text)


def _take_pending(draft_id: int, new_status: str, user_id: str) -> dict:
    with db.pool().connection() as conn, conn.transaction():
        d = conn.execute("SELECT * FROM inbox_drafts WHERE id = %s FOR UPDATE", (draft_id,)).fetchone()
        if d is None:
            raise NotFound
        if d["status"] != "pending":
            raise Conflict("Nháp này đã được xử lý hoặc đã có tin mới hơn")
        conn.execute(
            "UPDATE inbox_drafts SET status = %s, decided_by = %s, decided_at = %s WHERE id = %s",
            (new_status, user_id, store.now(), draft_id),
        )
        return d


def approve_draft(user_id: str, draft_id: int, text: str | None) -> ConversationDetail:
    d = _take_pending(draft_id, "sending", user_id)
    final = (text or d["reply"]).strip()
    deliver_draft(draft_id, final, "approved" if final == d["reply"].strip() else "edited", user_id)
    with db.pool().connection() as conn:
        return _detail(conn, d["conversation_id"])


def reject_draft(user_id: str, draft_id: int) -> ConversationDetail:
    d = _take_pending(draft_id, "rejected", user_id)
    with db.pool().connection() as conn:
        return _detail(conn, d["conversation_id"])


def send_agent_text(conv_id: int, text: str, draft_id: int | None) -> None:
    """Agent gửi một câu cố định (vd. câu giữ chân khi quá hạn duyệt)."""
    with db.pool().connection() as conn:
        r = _row(conn, conv_id)
    ext_id = _send(r["channel"], r["external_user_id"], text)
    with db.pool().connection() as conn, conn.transaction():
        _store_out(conn, conv_id, text, None, True, draft_id, store.now(), ext_id)


def _assignee_ids(conn, conv_id: int) -> list[str]:
    return [r["employee_id"] for r in conn.execute("SELECT employee_id FROM inbox_assignees WHERE conversation_id = %s", (conv_id,))]


def draft_reviewers(conn, conv_id: int) -> list[str]:
    """Người nhận thông báo nháp: người được giao; chưa giao ai thì những người có quyền Duyệt thấy được hội thoại chưa giao."""
    ids = _assignee_ids(conn, conv_id)
    if ids:
        return ids
    cands = conn.execute(
        """SELECT DISTINCT ur.employee_id FROM user_roles ur JOIN roles r ON r.id = ur.role_id
           LEFT JOIN role_permissions rp ON rp.role_id = r.id AND rp.screen = %s AND rp.action = 'approve'
           WHERE r.is_system OR rp.role_id IS NOT NULL ORDER BY 1""", (INBOX,)).fetchall()
    out = []
    for c in cands:
        p = rbac.load(conn, c["employee_id"])
        if p.can(INBOX, "approve") and p.scope("crm") != "own":
            out.append(c["employee_id"])
    return out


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
        if body.agent_enabled is not None:
            conn.execute("UPDATE inbox_conversations SET agent_enabled = %s WHERE id = %s", (body.agent_enabled, conv_id))
        return _detail(conn, conv_id)


def _upsert_conversation(conn, channel: str, external_user_id: str, name: str, at: datetime, is_group: bool = False,
                         status: str = "open") -> int:
    # Nhóm chat ồn, agent mặc định tắt; người phụ trách tự bật nếu muốn
    return conn.execute(
        """INSERT INTO inbox_conversations (channel, external_user_id, customer_name, last_message_at, is_group, agent_enabled, status)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (channel, external_user_id) DO UPDATE SET channel = EXCLUDED.channel
           RETURNING id""",
        (channel, external_user_id[:128], name[:200], at, is_group, not is_group, status),
    ).fetchone()["id"]


def ingest(channel: str, external_user_id: str, name: str, text: str, external_message_id: str | None, at: datetime,
           is_group: bool = False, sender_name: str | None = None) -> int:
    """Lưu một tin khách gửi đến. Tin trùng (webhook gửi lại) bị bỏ qua. Trả về id hội thoại."""
    text = text.strip()[:2000]
    if not text:
        raise Invalid("Tin nhắn trống")
    with db.pool().connection() as conn, conn.transaction():
        conv_id = _upsert_conversation(conn, channel, external_user_id, name, at, is_group)
        inserted = conn.execute(
            """INSERT INTO inbox_messages (conversation_id, direction, body, external_message_id, created_at, sender_name)
               VALUES (%s, 'in', %s, %s, %s, %s) ON CONFLICT (conversation_id, external_message_id) DO NOTHING""",
            (conv_id, text, external_message_id, at, sender_name and sender_name[:200]),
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
            # Nháp cũ trả lời tin trước đó không còn đúng: bỏ, để agent soạn lại cho cả tin mới
            conn.execute(
                "UPDATE inbox_drafts SET status = 'superseded', decided_at = %s WHERE conversation_id = %s AND status = 'pending'",
                (store.now(), conv_id),
            )
            jobs.enqueue(conn, conv_id, store.now())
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


# ---------- Zalo cá nhân (tin từ zalo-bridge) ----------


def personal_events(events: list) -> None:
    """Tin khách mới đi luồng ingest như mọi kênh (chưa đọc, báo, agent soạn nháp).
    Tin cũ chỉ lưu làm ngữ cảnh (không chưa đọc, không báo, không nháp); tin công ty gửi thẳng từ điện thoại tính là nhân viên đã trả lời.
    Hội thoại 1-1 có tin người thật trả lời thì agent học thêm văn phong. Tin trùng (bridge gửi lại) bị bỏ qua."""
    ch, learn = "zalo_personal", set()
    for ev in events:
        key = ("g:" if ev.is_group else "") + ev.thread_id
        at = datetime.fromtimestamp(ev.ts / 1000, store.TZ)
        text = ev.text.strip()[:2000]
        if not ev.history and not ev.is_self:
            ingest(ch, key, ev.thread_name, text, ev.msg_id, at, ev.is_group, ev.sender_name if ev.is_group else None)
            continue
        with db.pool().connection() as conn, conn.transaction():
            # Hội thoại đồng bộ về để "Đang mở" như danh sách chat trên Zalo; tin cũ không soạn nháp, không đếm chưa đọc
            conv_id = _upsert_conversation(conn, ch, key, ev.thread_name, at, ev.is_group)
            # Đồng bộ lại: tin đã có thì sửa nội dung (vd. ảnh trước đây thiếu link), không tính là tin mới
            row = conn.execute(
                """INSERT INTO inbox_messages (conversation_id, direction, body, external_message_id, created_at, sender_name)
                   VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (conversation_id, external_message_id) DO UPDATE SET body = EXCLUDED.body
                   WHERE %s AND inbox_messages.sender_id IS NULL AND inbox_messages.body IS DISTINCT FROM EXCLUDED.body
                   RETURNING (xmax = 0) AS inserted""",
                (conv_id, "out" if ev.is_self else "in", text, ev.msg_id, at,
                 ev.sender_name[:200] if (ev.is_group or ev.is_self) and ev.sender_name else None, ev.history),
            ).fetchone()
            if row is None or not row["inserted"]:
                continue
            conn.execute(
                """UPDATE inbox_conversations SET last_message_preview = CASE WHEN %s >= last_message_at THEN %s ELSE last_message_preview END,
                   last_message_at = GREATEST(last_message_at, %s) WHERE id = %s""",
                (at, text[:200], at, conv_id),
            )
            if ev.is_self and not ev.history:
                _staff_replied(conn, conv_id, None, store.now())
            if not ev.is_group:  # tin cũ có thể về lệch lô: lượt khách và lượt trả lời ở hai lô khác nhau
                learn.add(conv_id)
    if learn:
        with db.pool().connection() as conn, conn.transaction():
            for conv_id in learn:
                style.learn_conversation(conn, conv_id)
