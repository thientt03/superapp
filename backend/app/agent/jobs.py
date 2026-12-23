"""Hàng đợi job của agent, nằm trên Postgres (không cần Redis).

Mỗi hội thoại 1 dòng. Tin mới: đưa về 'queued', dời run_at thêm DEBOUNCE để gom các tin nhắn liên tiếp,
tăng seq. Worker lấy job bằng FOR UPDATE SKIP LOCKED nên chạy nhiều worker cũng không trùng việc.
Worker chỉ đóng job khi seq không đổi; có tin mới trong lúc soạn thì job vẫn 'queued' để soạn lại.
"""

import os
from datetime import datetime, timedelta

from app import db

MAX_ATTEMPTS = 3
LOCK = timedelta(minutes=5)  # worker chết giữa chừng thì sau 5 phút job được lấy lại


def debounce() -> timedelta:
    return timedelta(seconds=float(os.environ.get("AGENT_DEBOUNCE_SECONDS", "15")))


def settings(conn) -> dict:
    return conn.execute("SELECT * FROM agent_settings WHERE id = 1").fetchone()


def enqueue(conn, conv_id: int, now: datetime) -> None:
    """Gọi trong transaction lưu tin khách."""
    conn.execute(
        """INSERT INTO agent_jobs (conversation_id, status, run_at, updated_at) VALUES (%s, 'queued', %s, %s)
           ON CONFLICT (conversation_id) DO UPDATE SET status = 'queued', run_at = EXCLUDED.run_at, seq = agent_jobs.seq + 1,
             attempts = 0, last_error = '', updated_at = EXCLUDED.updated_at""",
        (conv_id, now + debounce(), now),
    )


def claim(now: datetime) -> dict | None:
    with db.pool().connection() as conn:
        return conn.execute(
            """UPDATE agent_jobs SET status = 'running', taken_seq = seq, attempts = attempts + 1,
                 locked_until = %(lock)s, updated_at = %(now)s
               WHERE conversation_id = (
                 SELECT conversation_id FROM agent_jobs
                 WHERE (status = 'queued' AND run_at <= %(now)s) OR (status = 'running' AND locked_until < %(now)s)
                 ORDER BY run_at LIMIT 1 FOR UPDATE SKIP LOCKED)
               RETURNING *""",
            {"now": now, "lock": now + LOCK},
        ).fetchone()


def finish(job: dict, status: str, error: str, now: datetime) -> None:
    """status: done | skipped | failed. Có tin mới trong lúc chạy (seq đổi) thì giữ nguyên 'queued'."""
    with db.pool().connection() as conn:
        conn.execute(
            """UPDATE agent_jobs SET status = %s, last_error = %s, locked_until = NULL, updated_at = %s
               WHERE conversation_id = %s AND status = 'running' AND seq = %s""",
            (status, error[:500], now, job["conversation_id"], job["taken_seq"]),
        )


def retry(job: dict, error: str, now: datetime) -> None:
    """Lỗi tạm thời (LLM quá tải, mạng): thử lại sau 30s, 60s; quá MAX_ATTEMPTS thì 'failed'."""
    if job["attempts"] >= MAX_ATTEMPTS:
        return finish(job, "failed", error, now)
    with db.pool().connection() as conn:
        conn.execute(
            """UPDATE agent_jobs SET status = 'queued', run_at = %s, last_error = %s, locked_until = NULL, updated_at = %s
               WHERE conversation_id = %s AND status = 'running' AND seq = %s""",
            (now + timedelta(seconds=30 * 2 ** (job["attempts"] - 1)), error[:500], now, job["conversation_id"], job["taken_seq"]),
        )
