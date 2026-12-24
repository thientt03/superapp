"""Học văn phong nhân viên CSKH, không fine-tune mô hình.

Hội thoại cũ được tách thành cặp (khách hỏi → nhân viên trả lời), che SĐT/email rồi lưu vào style_examples.
Lúc soạn, agent nhận: bản mô tả văn phong (style_guide) + vài cặp giống tin khách nhất (few-shot).
Nháp được duyệt/sửa cũng thành ví dụ mới, nên agent giống nhân viên dần theo thời gian.
"""

import json
import random
import re

from app import db
from app.agent import llm, tools

MAX_PAIRS = 5000      # mỗi lần nhập
EXAMPLES_K = 5        # số ví dụ đưa vào mỗi lần soạn
SEP = re.compile(r"^\s*(-{3,}|={3,})\s*$")
# "Tên: nội dung", cho phép trước đó có giờ/ngày hoặc [..]: "[10:21] Lan: ...", "10:21 23/12 - Lan: ..."
LINE = re.compile(
    r"^\s*(?:\[[^\]]{1,30}\]\s*|\d{1,2}[:h]\d{2}(?::\d{2})?(?:\s+\d{1,2}/\d{1,2}(?:/\d{2,4})?)?\s*[-–]?\s*)?"
    r"(?P<name>[^:\n]{1,40}?)\s*:\s+(?P<text>\S.*)$"
)


class Invalid(Exception):
    pass


# ---------- Che thông tin cá nhân ----------

def redact(s: str) -> str:
    s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[email]", s)
    s = re.sub(r"(?<!\d)(?:\+?84|0)(?:[\s.]?\d){8,10}(?!\d)", "[sđt]", s)
    return re.sub(r"\d{8,}", "[số]", s)


# ---------- Đọc dữ liệu xuất ra ----------

def parse_text(raw: str, staff: set[str]) -> list[list[tuple[bool, str]]]:
    """Văn bản dán: mỗi tin "Tên: nội dung", dòng không có tên là nối tiếp tin trước, "---" ngăn cách hội thoại.
    Chỉ coi là tên người nói nếu là nhân viên, xuất hiện >= 2 lần, hoặc mở đầu một hội thoại
    (tránh nhầm dòng "Giá 10mm: 650k" trong tin của nhân viên thành người nói mới)."""
    lines = raw.replace("\r\n", "\n").split("\n")
    counts: dict[str, int] = {}
    for ln in lines:
        if m := LINE.match(ln):
            k = tools.fold(m["name"].strip())
            counts[k] = counts.get(k, 0) + 1
    convs, cur = [], []
    for ln in lines:
        if SEP.match(ln):
            convs.append(cur)
            cur = []
            continue
        m = LINE.match(ln)
        name = tools.fold(m["name"].strip()) if m else ""
        if m and (name in staff or counts.get(name, 0) >= 2 or not cur):
            cur.append((name in staff, m["text"].strip()))
        elif ln.strip() and cur:
            cur[-1] = (cur[-1][0], cur[-1][1] + "\n" + ln.strip())
    convs.append(cur)
    return [c for c in convs if c]


def _fix_fb(s: str) -> str:
    """File xuất Facebook ghi UTF-8 thành từng byte latin-1 ("NgÃ y" → "Ngày")."""
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def parse_facebook(raw: str, staff: set[str]) -> list[list[tuple[bool, str]]]:
    """File message_*.json trong bản "Tải thông tin của bạn" của Facebook/Messenger (1 file = 1 hội thoại)."""
    try:
        data = json.loads(raw)
        msgs = sorted(data["messages"], key=lambda m: m.get("timestamp_ms", 0))
    except (ValueError, KeyError, TypeError) as e:
        raise Invalid("Không đọc được file JSON của Facebook (cần file message_1.json)") from e
    conv = [
        (tools.fold(_fix_fb(m.get("sender_name", ""))) in staff, _fix_fb(m["content"]).strip())
        for m in msgs
        if isinstance(m.get("content"), str) and m["content"].strip()
    ]
    return [conv] if conv else []


def pairs(convs: list[list[tuple[bool, str]]]) -> list[tuple[str, str]]:
    """Gộp các tin liên tiếp cùng một bên; mỗi lượt khách ngay trước lượt nhân viên thành 1 cặp."""
    out = []
    for conv in convs:
        turns: list[list] = []
        for is_staff, text in conv:
            if turns and turns[-1][0] == is_staff:
                turns[-1][1] += "\n" + text
            else:
                turns.append([is_staff, text])
        for a, b in zip(turns, turns[1:]):
            if not a[0] and b[0]:
                out.append((redact(a[1])[:2000], redact(b[1])[:2000]))
    return out


# ---------- Lưu / lấy ví dụ ----------

def import_history(fmt: str, content: str, staff_names: list[str], dry_run: bool) -> dict:
    staff = {tools.fold(n.strip()) for n in staff_names if n.strip()}
    if not staff:
        raise Invalid("Cần tên nhân viên CSKH như hiển thị trong hội thoại")
    convs = parse_facebook(content, staff) if fmt == "facebook" else parse_text(content, staff)
    ps = pairs(convs)
    if not ps:
        raise Invalid("Không tìm thấy cặp khách hỏi → nhân viên trả lời nào. Kiểm tra tên nhân viên và định dạng.")
    if len(ps) > MAX_PAIRS:
        raise Invalid(f"Quá nhiều ({len(ps)} cặp), chia nhỏ dưới {MAX_PAIRS} cặp mỗi lần")
    added = 0
    if not dry_run:
        with db.pool().connection() as conn, conn.transaction():
            for c, r in ps:
                added += conn.execute(
                    "INSERT INTO style_examples (customer_text, reply, source) VALUES (%s, %s, 'import') ON CONFLICT DO NOTHING",
                    (c, r),
                ).rowcount
    return {
        "conversations": len(convs), "pairs": len(ps), "added": added,
        "duplicates": 0 if dry_run else len(ps) - added,
        "samples": [{"customer_text": c, "reply": r} for c, r in ps[:3]],
    }


def learn_from_draft(conn, draft: dict, final_text: str) -> None:
    """Nháp đã duyệt/sửa thành ví dụ: lấy các tin khách liền trước tin mà nháp trả lời."""
    rows = conn.execute(
        """SELECT direction, body FROM inbox_messages WHERE conversation_id = %s AND id <= %s
           ORDER BY created_at DESC, id DESC LIMIT 10""",
        (draft["conversation_id"], draft["answers_message_id"]),
    ).fetchall()
    asked = []
    for r in rows:
        if r["direction"] != "in":
            break
        asked.append(r["body"])
    if asked:
        conn.execute(
            "INSERT INTO style_examples (customer_text, reply, source) VALUES (%s, %s, 'approved') ON CONFLICT DO NOTHING",
            (redact("\n".join(reversed(asked)))[:2000], redact(final_text)[:2000]),
        )


def learn_conversation(conn, conv_id: int) -> int:
    """Hội thoại thật trên kênh (lịch sử Zalo cá nhân, tin gửi từ điện thoại): mỗi cặp khách hỏi → người trả lời thành ví dụ.
    Bỏ tin agent tự gửi để agent không tự học lại chính mình."""
    rows = conn.execute(
        """SELECT direction, body FROM (SELECT direction, body, created_at, id FROM inbox_messages
             WHERE conversation_id = %s AND NOT by_agent ORDER BY created_at DESC, id DESC LIMIT 500) x
           ORDER BY created_at, id""",
        (conv_id,),
    ).fetchall()
    added = 0
    for c, r in pairs([[(m["direction"] == "out", m["body"]) for m in rows]]):
        added += conn.execute(
            "INSERT INTO style_examples (customer_text, reply, source) VALUES (%s, %s, 'import') ON CONFLICT DO NOTHING", (c, r)
        ).rowcount
    return added


# shortcut: chấm điểm trùng từ trên 3000 ví dụ mới nhất trong Python; nhiều hơn thì chuyển sang pg_trgm/full-text
def similar(query: str, k: int = EXAMPLES_K) -> list[dict]:
    with db.pool().connection() as conn:
        rows = conn.execute(
            "SELECT customer_text, reply, source FROM style_examples ORDER BY id DESC LIMIT 3000"
        ).fetchall()
    q = tools._words(query)
    scored = sorted(
        ((len(q & tools._words(r["customer_text"])) + (0.5 if r["source"] == "approved" else 0), i, r) for i, r in enumerate(rows)),
        key=lambda x: (-x[0], x[1]),
    )
    picked = [r for s, _, r in scored if s >= 1][:k]
    # Ít ví dụ giống thì thêm vài cặp mới nhất để agent vẫn thấy giọng văn
    for r in rows:
        if len(picked) >= min(3, k):
            break
        if r not in picked:
            picked.append(r)
    return [{"customer_text": r["customer_text"], "reply": r["reply"]} for r in picked]


def context(query: str) -> tuple[str, list[dict]]:
    with db.pool().connection() as conn:
        guide = conn.execute("SELECT style_guide FROM agent_settings WHERE id = 1").fetchone()["style_guide"]
    return guide, similar(query)


def info() -> dict:
    with db.pool().connection() as conn:
        guide = conn.execute("SELECT style_guide FROM agent_settings WHERE id = 1").fetchone()["style_guide"]
        counts = {r["source"]: r["n"] for r in conn.execute("SELECT source, count(*) AS n FROM style_examples GROUP BY source")}
    return {"style_guide": guide, "imported": counts.get("import", 0), "approved": counts.get("approved", 0)}


def save_guide(text: str) -> None:
    with db.pool().connection() as conn:
        conn.execute("UPDATE agent_settings SET style_guide = %s WHERE id = 1", (text.strip(),))


def clear_imported() -> int:
    with db.pool().connection() as conn:
        return conn.execute("DELETE FROM style_examples WHERE source = 'import'").rowcount


GUIDE_PROMPT = """Bạn là chuyên gia đào tạo nhân viên chăm sóc khách hàng. Dưới đây là các cặp tin nhắn thật: khách hỏi và nhân viên trả lời.
Hãy viết BẢN MÔ TẢ VĂN PHONG của nhân viên để một người mới bắt chước được, gồm các gạch đầu dòng ngắn về:
xưng hô (em/anh/chị/mình/bạn...), độ dài câu, mức trang trọng, cách chào và kết, từ đệm hay dùng (dạ, ạ, nhé, nha...), emoji,
cách báo giá, cách xử lý khi chưa có thông tin, cách xin số điện thoại/địa chỉ, những điều nhân viên KHÔNG làm.
Chỉ mô tả cách viết, không chép số liệu, giá hay tên khách. Trả lời bằng tiếng Việt, tối đa 15 gạch đầu dòng, không dùng markdown đậm."""


def draft_guide() -> str:
    with db.pool().connection() as conn:
        rows = conn.execute("SELECT customer_text, reply FROM style_examples ORDER BY id DESC LIMIT 2000").fetchall()
    if len(rows) < 5:
        raise Invalid("Cần ít nhất 5 cặp hội thoại để AI phân tích văn phong")
    sample = random.sample(rows, min(60, len(rows)))
    text = "\n\n".join(f"Khách: {r['customer_text']}\nNhân viên: {r['reply']}" for r in sample)
    return llm.complete(GUIDE_PROMPT, text)[:4000]
