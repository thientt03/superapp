"""Thông báo cho nhân viên. Hộp thư báo cho những người đang phụ trách hội thoại."""

from datetime import datetime

from app import db, store
from app.schemas import Notification, NotificationFeed


class NotFound(Exception):
    pass


def notify(conn, employee_ids: list[str], kind: str, ref_id: int, title: str, body: str, link: str) -> None:
    """Gọi trong transaction của nghiệp vụ. Đã có thông báo chưa đọc cùng bản ghi thì cập nhật nó, không thêm mới."""
    for emp in dict.fromkeys(employee_ids):
        conn.execute(
            """INSERT INTO notifications (employee_id, kind, ref_id, title, body, link, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (employee_id, kind, ref_id) WHERE read_at IS NULL
               DO UPDATE SET title = EXCLUDED.title, body = EXCLUDED.body, link = EXCLUDED.link, created_at = EXCLUDED.created_at""",
            (emp, kind, ref_id, title[:200], body[:300], link, store.now()),
        )


def _iso(t: datetime | None) -> str | None:
    return t.astimezone(store.TZ).isoformat() if t else None


def feed(employee_id: str, limit: int = 30) -> NotificationFeed:
    with db.pool().connection() as conn:
        rows = conn.execute(
            "SELECT * FROM notifications WHERE employee_id = %s ORDER BY created_at DESC, id DESC LIMIT %s",
            (employee_id, limit),
        ).fetchall()
        return NotificationFeed(
            unread_count=unread_count(employee_id, conn),
            items=[
                Notification(id=r["id"], kind=r["kind"], title=r["title"], body=r["body"], link=r["link"],
                             created_at=_iso(r["created_at"]), read=r["read_at"] is not None)
                for r in rows
            ],
        )


def unread_count(employee_id: str, conn=None) -> int:
    sql, args = "SELECT count(*) AS n FROM notifications WHERE employee_id = %s AND read_at IS NULL", (employee_id,)
    if conn is not None:
        return conn.execute(sql, args).fetchone()["n"]
    with db.pool().connection() as c:
        return c.execute(sql, args).fetchone()["n"]


def mark_read(employee_id: str, notif_id: int | None = None) -> None:
    """notif_id = None: đánh dấu đã đọc tất cả."""
    with db.pool().connection() as conn:
        if notif_id is None:
            conn.execute("UPDATE notifications SET read_at = now() WHERE employee_id = %s AND read_at IS NULL", (employee_id,))
        elif conn.execute(
            "UPDATE notifications SET read_at = COALESCE(read_at, now()) WHERE id = %s AND employee_id = %s", (notif_id, employee_id)
        ).rowcount == 0:
            raise NotFound
