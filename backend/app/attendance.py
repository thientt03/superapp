import base64
import binascii
import math
import os
import uuid
from datetime import date, datetime, time, timedelta
from pathlib import Path

import psycopg

from app import db, store
from app.schemas import (
    Attendance,
    AttendanceDay,
    AttendanceLog,
    CheckRequest,
    Employee,
    SiteAssignment,
    SiteAssignmentCreate,
    WorkSite,
    WorkSiteCreate,
    WorkSiteUpdate,
)

# shortcut: một ca hành chính cố định cho mọi người; thêm bảng ca/phân ca khi cần nhiều ca
SHIFT_START = time(8, 0)
SHIFT_END = time(17, 0)
MAX_ACCURACY_M = 50
MAX_PHOTO_BYTES = 3 * 1024 * 1024
MAX_RANGE_DAYS = 62


class AttendanceError(Exception):
    """Lỗi nghiệp vụ trả 422 kèm thông báo cho người dùng."""


class AttendanceConflict(Exception):
    pass


class Forbidden(Exception):
    pass


class NotFound(Exception):
    pass


def photo_dir() -> Path:
    return Path(os.environ.get("PHOTO_DIR", Path(__file__).resolve().parent.parent / "data" / "photos"))


def distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Khoảng cách haversine (mét)."""
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _is_admin(conn, user_id: str) -> bool:
    r = conn.execute("SELECT is_admin FROM employees WHERE id = %s", (user_id,)).fetchone()
    return bool(r and r["is_admin"])


def _require_admin(conn, user_id: str) -> None:
    if not _is_admin(conn, user_id):
        raise Forbidden("Chỉ quản trị viên được thực hiện thao tác này")


# ---------- Điểm chấm công ----------

def list_sites() -> list[WorkSite]:
    with db.pool().connection() as conn:
        rows = conn.execute("SELECT * FROM work_sites ORDER BY active DESC, name, id").fetchall()
    return [WorkSite(**{k: r[k] for k in WorkSite.model_fields}) for r in rows]


def create_site(user_id: str, body: WorkSiteCreate) -> WorkSite:
    with db.pool().connection() as conn:
        _require_admin(conn, user_id)
        r = conn.execute(
            "INSERT INTO work_sites (name, address, lat, lng, radius_m, active) VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
            (body.name, body.address or None, body.lat, body.lng, body.radius_m, body.active),
        ).fetchone()
    return WorkSite(**{k: r[k] for k in WorkSite.model_fields})


def update_site(user_id: str, site_id: int, body: WorkSiteUpdate) -> WorkSite:
    fields = {k: getattr(body, k) for k in body.model_fields_set}
    for k in ("name", "lat", "lng", "radius_m", "active"):
        if k in fields and fields[k] is None:
            raise AttendanceError(f"Trường {k} không được để trống")
    with db.pool().connection() as conn:
        _require_admin(conn, user_id)
        sets = ", ".join(f"{k} = %s" for k in fields)  # tên cột lấy từ model, không từ input
        r = conn.execute(
            f"UPDATE work_sites SET {sets} WHERE id = %s RETURNING *", (*fields.values(), site_id)
        ).fetchone()
    if r is None:
        raise NotFound
    return WorkSite(**{k: r[k] for k in WorkSite.model_fields})


# ---------- Chấm công ----------

def _decode_photo(b64: str) -> bytes:
    try:
        data = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise AttendanceError("Ảnh không hợp lệ")
    if len(data) > MAX_PHOTO_BYTES:
        raise AttendanceError("Ảnh quá lớn (tối đa 3 MB)")
    if not data.startswith(b"\xff\xd8\xff"):
        raise AttendanceError("Ảnh phải ở định dạng JPEG")
    return data


ASSIGNED_TODAY = """
SELECT DISTINCT s.id, s.name, s.lat, s.lng, s.radius_m
FROM site_assignments a JOIN work_sites s ON s.id = a.site_id
WHERE a.employee_id = %s AND s.active
  AND a.date_from <= %s AND (a.date_to IS NULL OR a.date_to >= %s)
"""


def _assigned_sites(conn, user_id: str, day: date) -> list[dict]:
    return conn.execute(ASSIGNED_TODAY + " ORDER BY s.name", (user_id, day, day)).fetchall()


def _nearest_site(conn, user_id: str, day: date, lat: float, lng: float) -> tuple[dict, float]:
    sites = _assigned_sites(conn, user_id, day)
    if not sites:
        raise AttendanceError("Hôm nay bạn chưa được phân công điểm chấm công nào, liên hệ quản lý")
    best = min(sites, key=lambda s: distance_m(lat, lng, s["lat"], s["lng"]))
    return best, distance_m(lat, lng, best["lat"], best["lng"])


def check(user_id: str, kind: str, body: CheckRequest) -> AttendanceDay:
    if body.is_mocked:
        raise AttendanceError("Phát hiện vị trí giả lập, tắt ứng dụng giả GPS rồi thử lại")
    if body.accuracy_m > MAX_ACCURACY_M:
        raise AttendanceError(
            f"GPS chưa đủ chính xác (±{round(body.accuracy_m)} m), ra chỗ thoáng rồi thử lại"
        )
    photo = _decode_photo(body.photo)
    current = store.now()  # giờ server, không tin giờ điện thoại
    today = current.date()
    with db.pool().connection() as conn:
        site, dist = _nearest_site(conn, user_id, today, body.lat, body.lng)
        if dist > site["radius_m"]:
            raise AttendanceError(
                f"Bạn đang cách {site['name']} {round(dist)} m, ngoài bán kính cho phép {site['radius_m']} m"
            )
        done = {
            r["kind"]
            for r in conn.execute(
                "SELECT kind FROM attendance_logs WHERE employee_id = %s AND work_date = %s", (user_id, today)
            )
        }
        if kind in done:
            raise AttendanceConflict("Bạn đã chấm vào hôm nay" if kind == "in" else "Bạn đã chấm ra hôm nay")
        if kind == "out" and "in" not in done:
            raise AttendanceConflict("Bạn chưa chấm vào hôm nay")
        d = photo_dir()
        d.mkdir(parents=True, exist_ok=True)
        name = f"{uuid.uuid4().hex}.jpg"
        (d / name).write_bytes(photo)
        try:
            conn.execute(
                """INSERT INTO attendance_logs
                   (employee_id, work_date, kind, at, site_id, lat, lng, accuracy_m, distance_m, photo, device)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (user_id, today, kind, current, site["id"], body.lat, body.lng, body.accuracy_m, dist, name, body.device),
            )
        except psycopg.errors.UniqueViolation:  # hai request chấm cùng lúc
            (d / name).unlink(missing_ok=True)
            raise AttendanceConflict("Bạn đã chấm công rồi")
        except Exception:
            (d / name).unlink(missing_ok=True)
            raise
    return _days(user_id, today, today, all_employees=False)[0]


# ---------- Lịch sử ----------

def _minutes_between(a: time, b: time) -> int:
    return (b.hour * 60 + b.minute) - (a.hour * 60 + a.minute)


def _days(user_id: str | None, start: date, end: date, all_employees: bool) -> list[AttendanceDay]:
    sql = """
    SELECT l.id, l.employee_id, l.work_date, l.kind, l.at, l.distance_m, s.name AS site_name,
           e.full_name, e.avatar_url
    FROM attendance_logs l
    JOIN work_sites s ON s.id = l.site_id
    JOIN employees e ON e.id = l.employee_id
    WHERE l.work_date BETWEEN %s AND %s
    """
    args: list = [start, end]
    if not all_employees:
        sql += " AND l.employee_id = %s"
        args.append(user_id)
    sql += " ORDER BY l.work_date DESC, e.full_name, l.employee_id, l.kind"
    with db.pool().connection() as conn:
        rows = conn.execute(sql, args).fetchall()
    days: dict[tuple, dict] = {}
    for r in rows:
        key = (r["work_date"], r["employee_id"])
        day = days.setdefault(key, {"r": r, "in": None, "out": None})
        day[r["kind"]] = r
    out = []
    for (wd, _), d in days.items():
        def log(x):
            if x is None:
                return None
            return AttendanceLog(
                id=x["id"], at=x["at"].astimezone(store.TZ).strftime("%H:%M"),
                site_name=x["site_name"], distance_m=round(x["distance_m"]),
            )
        tin = d["in"]["at"].astimezone(store.TZ).time() if d["in"] else None
        tout = d["out"]["at"].astimezone(store.TZ).time() if d["out"] else None
        r = d["r"]
        out.append(AttendanceDay(
            date=wd.isoformat(),
            employee=Employee(id=r["employee_id"], full_name=r["full_name"], avatar_url=r["avatar_url"]),
            check_in=log(d["in"]),
            check_out=log(d["out"]),
            late_minutes=max(0, _minutes_between(SHIFT_START, tin)) if tin else 0,
            overtime_minutes=max(0, _minutes_between(SHIFT_END, tout)) if tout else 0,
        ))
    return out


def today(user_id: str) -> Attendance:
    day = store.now().date()
    days = _days(user_id, day, day, all_employees=False)
    d = days[0] if days else None
    with db.pool().connection() as conn:
        sites = [s["name"] for s in _assigned_sites(conn, user_id, day)]
    return Attendance(
        shift_start=SHIFT_START.strftime("%H:%M"),
        shift_end=SHIFT_END.strftime("%H:%M"),
        checked_in_at=d.check_in.at if d and d.check_in else None,
        checked_out_at=d.check_out.at if d and d.check_out else None,
        sites_today=sites,
    )


def my_month(user_id: str, month: str | None) -> list[AttendanceDay]:
    if month is None:
        first = store.now().date().replace(day=1)
    else:
        try:
            first = datetime.strptime(month, "%Y-%m").date()
        except ValueError:
            raise AttendanceError("Tháng phải có dạng YYYY-MM")
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return _days(user_id, first, last, all_employees=False)


def list_all(user_id: str, start: date | None, end: date | None) -> list[AttendanceDay]:
    start = start or store.now().date()
    end = end or start
    if end < start or (end - start).days >= MAX_RANGE_DAYS:
        raise AttendanceError(f"Khoảng ngày không hợp lệ (tối đa {MAX_RANGE_DAYS} ngày)")
    with db.pool().connection() as conn:
        _require_admin(conn, user_id)
    return _days(None, start, end, all_employees=True)


def photo_path(user_id: str, log_id: int) -> Path:
    with db.pool().connection() as conn:
        r = conn.execute("SELECT employee_id, photo FROM attendance_logs WHERE id = %s", (log_id,)).fetchone()
        if r is None or (r["employee_id"] != user_id and not _is_admin(conn, user_id)):
            raise NotFound
    p = photo_dir() / r["photo"]
    if not p.is_file():
        raise NotFound
    return p


# ---------- Phân công ----------

def _assignment(r: dict) -> SiteAssignment:
    return SiteAssignment(
        id=r["id"],
        employee=Employee(id=r["employee_id"], full_name=r["full_name"], avatar_url=r["avatar_url"]),
        site_id=r["site_id"], site_name=r["site_name"],
        date_from=r["date_from"].isoformat(),
        date_to=r["date_to"].isoformat() if r["date_to"] else None,
    )


ASSIGNMENT_SELECT = """
SELECT a.*, e.full_name, e.avatar_url, s.name AS site_name
FROM site_assignments a
JOIN employees e ON e.id = a.employee_id
JOIN work_sites s ON s.id = a.site_id
"""


def list_assignments(user_id: str, day: date | None) -> list[SiteAssignment]:
    """Admin thấy mọi phân công, nhân viên chỉ thấy của mình. day: chỉ lấy phân công còn hiệu lực ngày đó."""
    sql, args = ASSIGNMENT_SELECT + " WHERE true", []
    with db.pool().connection() as conn:
        if not _is_admin(conn, user_id):
            sql += " AND a.employee_id = %s"
            args.append(user_id)
        if day is not None:
            sql += " AND a.date_from <= %s AND (a.date_to IS NULL OR a.date_to >= %s)"
            args += [day, day]
        rows = conn.execute(sql + " ORDER BY a.date_from DESC, e.full_name, a.id", args).fetchall()
    return [_assignment(r) for r in rows]


def create_assignment(user_id: str, body: SiteAssignmentCreate) -> SiteAssignment:
    with db.pool().connection() as conn:
        _require_admin(conn, user_id)
        if conn.execute("SELECT 1 FROM employees WHERE id = %s", (body.employee_id,)).fetchone() is None:
            raise AttendanceError("Nhân viên không tồn tại")
        if conn.execute("SELECT 1 FROM work_sites WHERE id = %s", (body.site_id,)).fetchone() is None:
            raise AttendanceError("Điểm chấm công không tồn tại")
        new_id = conn.execute(
            "INSERT INTO site_assignments (employee_id, site_id, date_from, date_to) VALUES (%s,%s,%s,%s) RETURNING id",
            (body.employee_id, body.site_id, body.date_from, body.date_to),
        ).fetchone()["id"]
        r = conn.execute(ASSIGNMENT_SELECT + " WHERE a.id = %s", (new_id,)).fetchone()
    return _assignment(r)


def delete_assignment(user_id: str, assignment_id: int) -> None:
    with db.pool().connection() as conn:
        _require_admin(conn, user_id)
        if conn.execute("DELETE FROM site_assignments WHERE id = %s", (assignment_id,)).rowcount == 0:
            raise NotFound
