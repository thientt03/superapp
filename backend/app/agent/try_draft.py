"""Chạy thử agent với một hội thoại trong Hộp thư, KHÔNG gửi gì cho khách.

    LLM_API_KEY=sk-... DATABASE_URL=... .venv/bin/python -m app.agent.try_draft <id hội thoại>
    LLM_API_KEY=sk-... DATABASE_URL=... .venv/bin/python -m app.agent.try_draft --text "cho em hỏi giá vách kính 10mm"
"""

import argparse
import json
import sys

from app import db
from app.agent import llm, style


def _load(conv_id: int) -> tuple[list[dict], str, str]:
    with db.pool().connection() as conn:
        c = conn.execute("SELECT customer_name, channel FROM inbox_conversations WHERE id = %s", (conv_id,)).fetchone()
        if c is None:
            sys.exit(f"Không có hội thoại {conv_id}")
        msgs = conn.execute(
            "SELECT direction, body FROM inbox_messages WHERE conversation_id = %s ORDER BY created_at, id", (conv_id,)
        ).fetchall()
    return msgs, c["customer_name"], c["channel"]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("conv_id", nargs="?", type=int)
    p.add_argument("--text", help="Thử nhanh với một tin nhắn khách, không cần hội thoại trong DB")
    a = p.parse_args()
    if a.text:
        msgs, name, channel = [{"direction": "in", "body": a.text}], "Khách thử", "zalo"
    elif a.conv_id:
        msgs, name, channel = _load(a.conv_id)
    else:
        p.error("Cần id hội thoại hoặc --text")
    for m in msgs[-6:]:
        print(("KHÁCH  " if m["direction"] == "in" else "NV     ") + m["body"])
    try:
        asked = [m["body"] for m in msgs[-3:] if m["direction"] == "in"]
        guide, examples = style.context("\n".join(asked))
        print(f"(văn phong: {'có' if guide else 'chưa có'} bản mô tả, {len(examples)} ví dụ)")
        d = llm.draft(msgs, name, channel, guide, examples)
    except llm.LLMError as e:
        sys.exit(f"Lỗi: {e}")
    print("\n--- NHÁP CỦA AGENT ---")
    print(d.reply)
    print(f"\nchủ đề: {d.topic} | rủi ro: {d.risk}\nlý do: {d.reason}")
    for f in d.facts_used:
        print(f"tra cứu: {f['tool']} {json.dumps(f['args'], ensure_ascii=False)} -> {len(f['result'])} kết quả")


if __name__ == "__main__":
    main()
