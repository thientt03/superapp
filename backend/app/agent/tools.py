"""Các hàm tra cứu CHỈ ĐỌC mà agent được gọi. Không có hàm nào ghi dữ liệu.

TOOLS mô tả theo JSON Schema (định dạng function-calling chung), run() thực thi theo tên.
"""

import re
import unicodedata

from app import db

STATUS = {
    "confirmed": "đã xác nhận, chờ sản xuất",
    "producing": "đang gia công",
    "shipping": "đang giao",
    "delivered": "đã giao",
    "installed": "đã lắp đặt xong",
    "cancelled": "đã huỷ",
}
QUOTE_STATUS = {"draft": "đang soạn", "sent": "đã gửi khách", "accepted": "khách đã đồng ý", "rejected": "khách từ chối", "expired": "đã hết hạn"}


def fold(s: str) -> str:
    """Bỏ dấu tiếng Việt, chữ thường: khách hay gõ không dấu."""
    s = unicodedata.normalize("NFD", s.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", fold(s)) if len(w) > 1}


def _rank(query: str, rows: list[dict], text, top: int) -> list[dict]:
    q = _words(query)
    scored = [(len(q & _words(text(r))), r) for r in rows]
    return [r for s, r in sorted(scored, key=lambda x: -x[0]) if s > 0][:top]


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


# shortcut: tìm bằng cách đọc cả bảng rồi chấm điểm trong Python; đủ cho vài trăm dòng, nhiều hơn thì chuyển sang full-text search
def search_products(query: str) -> list[dict]:
    with db.pool().connection() as conn:
        rows = conn.execute(
            """SELECT p.*, COALESCE(json_agg(json_build_object('warehouse', s.warehouse, 'qty', s.qty))
                      FILTER (WHERE s.warehouse IS NOT NULL), '[]') AS stock
               FROM products p LEFT JOIN stock s ON s.product_code = p.code GROUP BY p.code"""
        ).fetchall()
    hits = _rank(query, rows, lambda r: f"{r['code']} {r['name']} {r['category']} {r['description']}", 5)
    return [
        {
            "code": r["code"], "name": r["name"], "unit": r["unit"],
            "price_vnd": r["price"], "price_note": "giá niêm yết, chưa gồm VAT",
            "description": r["description"],
            "stock": [{"warehouse": s["warehouse"], "qty": float(s["qty"])} for s in r["stock"]],
        }
        for r in hits
    ]


def search_faq(query: str) -> list[dict]:
    with db.pool().connection() as conn:
        rows = conn.execute("SELECT question, answer, tags FROM faqs").fetchall()
    return [{"question": r["question"], "answer": r["answer"]}
            for r in _rank(query, rows, lambda r: f"{r['question']} {r['tags']}", 3)]


def find_orders(code: str = "", phone: str = "") -> list[dict]:
    code, phone = code.strip().upper(), _digits(phone)
    if not code and len(phone) < 9:
        return [{"error": "Cần mã đơn (vd. SO-2026-0201) hoặc số điện thoại đặt hàng"}]
    with db.pool().connection() as conn:
        orders = conn.execute(
            "SELECT * FROM sales_orders WHERE code = %s OR (%s <> '' AND phone = %s) ORDER BY ordered_on DESC LIMIT 5",
            (code, phone, phone),
        ).fetchall()
        lines = conn.execute(
            """SELECT l.order_code, p.name, l.qty, p.unit FROM order_lines l JOIN products p ON p.code = l.product_code
               WHERE l.order_code = ANY(%s)""",
            ([o["code"] for o in orders],),
        ).fetchall()
    return [
        {
            "code": o["code"], "customer": o["customer_name"], "ordered_on": o["ordered_on"].isoformat(),
            "status": STATUS[o["status"]],
            "delivery_date": o["delivery_date"].isoformat() if o["delivery_date"] else None,
            "total_vnd": o["total"], "paid_vnd": o["paid"], "remaining_vnd": o["total"] - o["paid"],
            "items": [f"{l['name']} x {float(l['qty']):g} {l['unit']}" for l in lines if l["order_code"] == o["code"]],
        }
        for o in orders
    ] or [{"error": "Không tìm thấy đơn hàng"}]


def get_quotation(code: str = "", phone: str = "") -> list[dict]:
    code, phone = code.strip().upper(), _digits(phone)
    if not code and len(phone) < 9:
        return [{"error": "Cần mã báo giá (vd. BG-2026-045) hoặc số điện thoại"}]
    with db.pool().connection() as conn:
        rows = conn.execute(
            "SELECT * FROM quotations WHERE code = %s OR (%s <> '' AND phone = %s) ORDER BY issued_on DESC LIMIT 5",
            (code, phone, phone),
        ).fetchall()
    return [
        {
            "code": r["code"], "customer": r["customer_name"], "summary": r["summary"], "total_vnd": r["total"],
            "issued_on": r["issued_on"].isoformat(), "valid_until": r["valid_until"].isoformat(),
            "status": QUOTE_STATUS[r["status"]],
        }
        for r in rows
    ] or [{"error": "Không tìm thấy báo giá"}]


_str = {"type": "string"}
TOOLS = [
    {"name": "search_products", "description": "Tìm sản phẩm trong bảng giá theo tên/loại (gõ không dấu được). Trả về giá niêm yết và tồn kho từng kho.",
     "parameters": {"type": "object", "properties": {"query": {**_str, "description": "vd. 'vach kinh 10mm', 'cua kinh'"}}, "required": ["query"]}},
    {"name": "search_faq", "description": "Tra câu hỏi thường gặp: giờ làm việc, địa chỉ, khảo sát, thời gian lắp đặt, bảo hành, thanh toán, VAT, chiết khấu.",
     "parameters": {"type": "object", "properties": {"query": _str}, "required": ["query"]}},
    {"name": "find_orders", "description": "Tra đơn hàng theo mã đơn hoặc số điện thoại đặt hàng: trạng thái, ngày giao, tiền còn lại.",
     "parameters": {"type": "object", "properties": {"code": _str, "phone": _str}}},
    {"name": "get_quotation", "description": "Tra báo giá đã gửi theo mã báo giá hoặc số điện thoại.",
     "parameters": {"type": "object", "properties": {"code": _str, "phone": _str}}},
]
_FUNCS = {"search_products": search_products, "search_faq": search_faq, "find_orders": find_orders, "get_quotation": get_quotation}


def run(name: str, args: dict) -> list[dict]:
    """Chạy một tool theo yêu cầu của AI. Tham số lạ hoặc sai kiểu thì trả lỗi cho AI tự sửa, không ném ra ngoài."""
    fn = _FUNCS.get(name)
    if fn is None:
        return [{"error": f"Không có công cụ {name}"}]
    props = next(t for t in TOOLS if t["name"] == name)["parameters"]["properties"]
    if not isinstance(args, dict) or any(k not in props or not isinstance(v, str) for k, v in args.items()):
        return [{"error": "Tham số không hợp lệ"}]
    try:
        return fn(**args)
    except TypeError:
        return [{"error": "Thiếu tham số bắt buộc"}]
