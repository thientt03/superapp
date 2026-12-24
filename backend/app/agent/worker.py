"""Worker nền của agent CSKH. Chạy:  python -m app.agent.worker

Vòng lặp: xử lý nháp quá hạn duyệt, rồi lấy job đến hạn → soạn nháp → policy quyết định → tự gửi hoặc chờ duyệt.
Dùng chung code và DB với ERP; chạy được nhiều tiến trình cùng lúc.
"""

import json
import logging
import time
from datetime import datetime, timedelta

from app import db, inbox, notifications, store, zalo_personal
from app.agent import jobs, llm, policy, style

log = logging.getLogger("agent.worker")
IDLE_SLEEP = 2.0


def _notify_draft(conn, conv: dict, title: str, body: str) -> None:
    notifications.notify(conn, inbox.draft_reviewers(conn, conv["id"]), "inbox_draft", conv["id"],
                         f"{title}: {conv['customer_name']}", body, f"/crm/inbox?c={conv['id']}")


def handle(job: dict, now: datetime) -> tuple[str, str]:
    """Xử lý 1 job. Trả về (trạng thái job, ghi chú). LLMError được ném ra để thử lại."""
    conv_id = job["conversation_id"]
    with db.pool().connection() as conn:
        s = jobs.settings(conn)
        conv = conn.execute("SELECT * FROM inbox_conversations WHERE id = %s", (conv_id,)).fetchone()
        msgs = conn.execute(
            """SELECT * FROM (SELECT id, direction, body FROM inbox_messages WHERE conversation_id = %s
               ORDER BY created_at DESC, id DESC LIMIT 30) x ORDER BY id""",
            (conv_id,),
        ).fetchall()
    if conv is None:
        return "skipped", "Hội thoại đã bị xoá"
    if not s["enabled"] or not conv["agent_enabled"]:
        return "skipped", "Agent đang tắt"
    if conv["agent_paused_until"] and conv["agent_paused_until"] > now:
        return "skipped", "Nhân viên vừa trả lời, agent tạm nghỉ"
    if not msgs or msgs[-1]["direction"] != "in":
        return "skipped", "Tin cuối không phải của khách"
    if not llm.configured():
        return "skipped", "Chưa cấu hình LLM_API_KEY"

    last_id = msgs[-1]["id"]
    asked = []  # các tin khách liền cuối, dùng để tìm ví dụ văn phong giống nhất
    for m in reversed(msgs):
        if m["direction"] != "in":
            break
        asked.insert(0, m["body"])
    guide, examples = style.context("\n".join(asked))
    d = llm.draft(msgs, conv["customer_name"], conv["channel"], guide, examples)  # chậm: gọi ngoài transaction

    with db.pool().connection() as conn, conn.transaction():
        conn.execute("SELECT 1 FROM inbox_conversations WHERE id = %s FOR UPDATE", (conv_id,))
        latest = conn.execute(
            "SELECT id FROM inbox_messages WHERE conversation_id = %s ORDER BY created_at DESC, id DESC LIMIT 1", (conv_id,)
        ).fetchone()
        if latest is None or latest["id"] != last_id:
            return "done", "Có tin mới trong lúc soạn, bỏ nháp"  # tin khách mới đã xếp job khác; nhân viên trả lời thì thôi
        sent_hour = conn.execute(
            "SELECT count(*) AS n FROM inbox_drafts WHERE conversation_id = %s AND status = 'auto_sent' AND created_at > %s",
            (conv_id, now - timedelta(hours=1)),
        ).fetchone()["n"]
        # nháp cũ còn treo (vd. worker trước chết giữa chừng) nhường chỗ cho nháp mới
        conn.execute("UPDATE inbox_drafts SET status = 'superseded', decided_at = %s WHERE conversation_id = %s AND status = 'pending'", (now, conv_id))
        decision, why = policy.decide(d, sent_hour, s["max_auto_per_hour"])
        if decision == "auto" and conv["channel"] == "zalo_personal":
            q = zalo_personal.quality(conn)
            if q["auto_blocked"]:
                decision, why = "review", q["auto_blocked"]
        draft_id = conn.execute(
            """INSERT INTO inbox_drafts (conversation_id, answers_message_id, reply, topic, risk, reason, review_reason,
                 facts_used, status, created_at, expires_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (conv_id, last_id, d.reply, d.topic, d.risk, d.reason, why, json.dumps(d.facts_used, ensure_ascii=False),
             "sending" if decision == "auto" else "pending", now,
             None if decision == "auto" else now + timedelta(minutes=s["review_minutes"])),
        ).fetchone()["id"]
        if decision == "review":
            _notify_draft(conn, conv, "Nháp chờ duyệt", d.reply)
            return "done", f"Chờ duyệt: {why}"

    try:
        inbox.deliver_draft(draft_id, d.reply, "auto_sent", None)
        return "done", "Đã tự gửi"
    except (inbox.ChannelError, inbox.Conflict) as e:
        # Tự gửi lỗi thì chuyển thành nháp chờ duyệt để người gửi lại
        with db.pool().connection() as conn, conn.transaction():
            conn.execute(
                "UPDATE inbox_drafts SET status = 'pending', review_reason = %s, expires_at = %s WHERE id = %s AND status IN ('pending','sending')",
                (f"Tự gửi lỗi: {e}"[:300], now + timedelta(minutes=s["review_minutes"]), draft_id),
            )
            _notify_draft(conn, conv, "Agent gửi lỗi, cần duyệt", d.reply)
        return "done", f"Tự gửi lỗi: {e}"


def process_one(now: datetime | None = None) -> bool:
    """Lấy và xử lý 1 job đến hạn. Trả về False nếu không có job nào."""
    now = now or store.now()
    job = jobs.claim(now)
    if job is None:
        return False
    try:
        status, note = handle(job, now)
        jobs.finish(job, status, note if status != "done" else "", now)
        log.info("hội thoại %s: %s %s", job["conversation_id"], status, note)
    except llm.LLMError as e:
        jobs.retry(job, str(e), now)
        log.warning("hội thoại %s: lỗi LLM (lần %s): %s", job["conversation_id"], job["attempts"], e)
    except Exception as e:  # không để 1 hội thoại lỗi làm chết worker
        log.exception("hội thoại %s: lỗi không mong đợi", job["conversation_id"])
        jobs.retry(job, f"{type(e).__name__}: {e}", now)
    return True


def expire_due(now: datetime | None = None) -> int:
    """Nháp quá hạn chưa ai duyệt: đánh dấu expired, báo người phụ trách, gửi câu giữ chân 1 lần."""
    now = now or store.now()
    with db.pool().connection() as conn, conn.transaction():
        hold = jobs.settings(conn)["hold_text"].strip()
        rows = conn.execute(
            """UPDATE inbox_drafts d SET status = 'expired', decided_at = %s
               WHERE d.id IN (SELECT id FROM inbox_drafts WHERE status = 'pending' AND expires_at <= %s FOR UPDATE SKIP LOCKED)
               RETURNING d.id, d.conversation_id, d.answers_message_id""",
            (now, now),
        ).fetchall()
        todo = []
        for r in rows:
            conv = conn.execute("SELECT id, customer_name FROM inbox_conversations WHERE id = %s", (r["conversation_id"],)).fetchone()
            _notify_draft(conn, conv, "Quá hạn chưa ai duyệt", "Khách đang chờ, vui lòng trả lời")
            last = conn.execute(
                "SELECT id FROM inbox_messages WHERE conversation_id = %s ORDER BY created_at DESC, id DESC LIMIT 1", (conv["id"],)
            ).fetchone()
            if hold and last and last["id"] == r["answers_message_id"]:  # chưa ai trả lời thì mới giữ chân
                todo.append(r)
    for r in todo:
        try:
            inbox.send_agent_text(r["conversation_id"], hold, r["id"])
        except inbox.ChannelError as e:
            log.warning("hội thoại %s: không gửi được câu giữ chân: %s", r["conversation_id"], e)
    return len(rows)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    log.info("agent worker chạy (LLM %s)", "đã cấu hình" if llm.configured() else "CHƯA cấu hình LLM_API_KEY: job sẽ bị bỏ qua")
    while True:
        try:
            expire_due()
            while process_one():
                pass
        except Exception:
            log.exception("lỗi vòng lặp, thử lại sau")
        time.sleep(IDLE_SLEEP)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
