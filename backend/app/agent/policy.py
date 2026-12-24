"""Quyết định tự gửi hay chờ duyệt. Hàm thuần, không gọi DB/AI: AI tự tin đến đâu cũng không vượt được luật này."""

from typing import Literal, get_args

from app.agent.llm import Draft, Topic

# Chủ đề agent được TỰ GỬI không cần duyệt. Chỉ sửa ở đây (không có cấu hình trong DB/giao diện).
# Mã chủ đề xem llm.Topic. Để trống = mọi nháp đều chờ người duyệt.
AUTO_TOPICS: frozenset[str] = frozenset({"chao_hoi", "gio_lam_viec", "dia_chi"})

# Chủ đề có số liệu: phải tra được dữ liệu thật mới được tự gửi
NEEDS_FACTS = {"hoi_gia", "ton_kho", "don_hang", "bao_gia"}
# Luôn cần người, kể cả khi lỡ được bật trong cấu hình
ALWAYS_REVIEW = {"khieu_nai", "hoan_tien", "giam_gia", "khac"}

assert AUTO_TOPICS <= set(get_args(Topic)), "AUTO_TOPICS có mã chủ đề không tồn tại"
assert not AUTO_TOPICS & ALWAYS_REVIEW, "Chủ đề luôn cần duyệt không được đưa vào AUTO_TOPICS"


# Zalo cá nhân là số thật của công ty, bị khoá thì mất kênh: tự gửi chỉ khi bật ở đây VÀ nháp đã đủ tốt.
# "Đủ tốt" = trong PERSONAL_WINDOW nháp người đã xử lý gần nhất, có ít nhất PERSONAL_MIN_EXACT được duyệt nguyên văn.
PERSONAL_AUTO = False
PERSONAL_WINDOW = 50
PERSONAL_MIN_EXACT = 0.9


def personal_gate(exact: int, reviewed: int, enabled: bool | None = None) -> str:
    """Lý do chưa cho tự gửi trên Zalo cá nhân; rỗng = được (vẫn phải qua decide)."""
    if not (PERSONAL_AUTO if enabled is None else enabled):
        return "Zalo cá nhân chưa bật tự gửi: mọi nháp chờ người duyệt"
    if reviewed < PERSONAL_WINDOW:
        return f"Zalo cá nhân: mới có {reviewed}/{PERSONAL_WINDOW} nháp được người xử lý"
    if exact < PERSONAL_MIN_EXACT * reviewed:
        return f"Zalo cá nhân: {round(100 * exact / reviewed)}% nháp được duyệt nguyên văn, cần từ {round(100 * PERSONAL_MIN_EXACT)}%"
    return ""


def decide(d: Draft, auto_sent_last_hour: int, max_auto_per_hour: int, auto_topics: frozenset[str] | None = None) -> tuple[Literal["auto", "review"], str]:
    """Trả về (quyết định, lý do phải duyệt). auto_topics chỉ để test; mặc định dùng AUTO_TOPICS."""
    auto_topics = AUTO_TOPICS if auto_topics is None else auto_topics
    if d.topic in ALWAYS_REVIEW:
        return "review", "Chủ đề luôn cần người duyệt"
    if d.topic not in auto_topics:
        return "review", "Chủ đề chưa được bật tự gửi"
    if d.risk != "low":
        return "review", f"AI đánh giá rủi ro {'cao' if d.risk == 'high' else 'trung bình'}"
    if d.topic in NEEDS_FACTS and not any(
        f["result"] and not any("error" in x for x in f["result"]) for f in d.facts_used
    ):
        return "review", "Không tra được dữ liệu để đối chiếu"
    if auto_sent_last_hour >= max_auto_per_hour:
        return "review", "Đã chạm giới hạn tự gửi trong 1 giờ"
    return "auto", ""
