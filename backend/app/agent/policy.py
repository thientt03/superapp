"""Quyết định tự gửi hay chờ duyệt. Hàm thuần, không gọi DB/AI: AI tự tin đến đâu cũng không vượt được luật này."""

from typing import Literal

from app.agent.llm import Draft

# Chủ đề có số liệu: phải tra được dữ liệu thật mới được tự gửi
NEEDS_FACTS = {"hoi_gia", "ton_kho", "don_hang", "bao_gia"}
# Luôn cần người, kể cả khi lỡ được bật trong cấu hình
ALWAYS_REVIEW = {"khieu_nai", "hoan_tien", "giam_gia", "khac"}


def decide(d: Draft, auto_topics: list[str], auto_sent_last_hour: int, max_auto_per_hour: int) -> tuple[Literal["auto", "review"], str]:
    """Trả về (quyết định, lý do phải duyệt)."""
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
