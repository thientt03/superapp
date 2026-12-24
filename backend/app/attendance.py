import base64
import binascii
import math
import os
import uuid
from datetime import date, datetime, time, timedelta
from pathlib import Path

import psycopg

from app import db, rbac, store
from app.schemas import (
    Attendance,
    AttendanceDay,
    AttendanceLog,
    CheckRequest,
    Employee,
    EmployeeDevice,
    Explanation,
    ExplanationCreate,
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
EXPLAIN_WINDOW_DAYS = 7  # giải trình được tối đa 7 ngày trước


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


TK, WS = "/hr/timekeeping", "/hr/work-sites"


def _need(conn, user_id: str, screen: str, action: str) -> rbac.Perms:
    p = rbac.load(conn, user_id)
    if not p.can(screen, action):
        raise Forbidden(f"Bạn không có quyền {rbac.ACTIONS[action].lower()} ở màn này")
    return p


def _scope_ids(conn, user_id: str, screen: str) -> list[str] | None:
    """Nhân viên xem được: có quyền xem màn thì theo phạm vi phân hệ Nhân sự, không thì chỉ bản thân."""
    p = rbac.load(conn, user_id)
    return rbac.visible_ids(conn, p, "hr") if p.can(screen) else [user_id]


def _sees(conn, user_id: str, emp_id: str, screen: str) -> bool:
    if emp_id == user_id:
        return True
    ids = _scope_ids(conn, user_id, screen)
    return ids is None or emp_id in ids


def _in_scope(conn, p: rbac.Perms, emp_id: str) -> None:
    ids = rbac.visible_ids(conn, p, "hr")
    if ids is not None and emp_id not in ids:
        raise Forbidden("Nhân viên này ngoài phạm vi dữ liệu của bạn")


# ---------- Điểm chấm công ----------

def list_sites() -> list[WorkSite]:
    with db.pool().connection() as conn:
        rows = conn.execute("SELECT * FROM work_sites ORDER BY active DESC, name, id").fetchall()
    return [WorkSite(**{k: r[k] for k in WorkSite.model_fields}) for r in rows]


def create_site(user_id: str, body: WorkSiteCreate) -> WorkSite:
    with db.pool().connection() as conn:
        _need(conn, user_id, WS, "create")
        r = conn.execute(
            "INSERT INTO work_sites (name, address, map_url, lat, lng, radius_m, active) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
            (body.name, body.address or None, body.map_url or None, body.lat, body.lng, body.radius_m, body.active),
        ).fetchone()
    return WorkSite(**{k: r[k] for k in WorkSite.model_fields})


def update_site(user_id: str, site_id: int, body: WorkSiteUpdate) -> WorkSite:
    fields = {k: getattr(body, k) for k in body.model_fields_set}
    for k in ("name", "lat", "lng", "radius_m", "active"):
        if k in fields and fields[k] is None:
            raise AttendanceError(f"Trường {k} không được để trống")
    with db.pool().connection() as conn:
        _need(conn, user_id, WS, "edit")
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


def _check_device(conn, user_id: str, body: CheckRequest) -> None:
    """Lần chấm đầu gắn tài khoản với điện thoại; máy khác bị chặn. Cùng transaction với lượt chấm
    nên lượt chấm lỗi (ngoài bán kính...) thì cũng không gắn máy."""
    conn.execute(
        "INSERT INTO employee_devices (employee_id, device_id, device_name) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
        (user_id, body.device_id, body.device),
    )
    bound = conn.execute(
        "SELECT device_id FROM employee_devices WHERE employee_id = %s", (user_id,)
    ).fetchone()["device_id"]
    if bound != body.device_id:
        raise AttendanceError("Tài khoản đã được gắn với một điện thoại khác. Liên hệ quản lý để đổi máy chấm công")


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
        _check_device(conn, user_id, body)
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


def _days(user_id: str | None, start: date, end: date, all_employees: bool, ids: list[str] | None = None) -> list[AttendanceDay]:
    sql = """
    SELECT l.id, l.employee_id, l.work_date, l.kind, l.at, l.distance_m, l.explanation_id,
           h.start_time, h.end_time,
           COALESCE(s.name, CASE x.location WHEN 'office' THEN 'Tại công ty' ELSE 'Ngoài công ty' END) AS site_name,
           e.full_name, e.avatar_url
    FROM attendance_logs l
    LEFT JOIN work_sites s ON s.id = l.site_id
    LEFT JOIN attendance_explanations x ON x.id = l.explanation_id
    JOIN employees e ON e.id = l.employee_id
    LEFT JOIN LATERAL (
        SELECT a.start_time, a.end_time FROM site_assignments a
        WHERE a.employee_id = l.employee_id AND a.site_id = l.site_id AND a.start_time IS NOT NULL
          AND a.date_from <= l.work_date AND (a.date_to IS NULL OR a.date_to >= l.work_date)
        ORDER BY a.id DESC LIMIT 1
    ) h ON true
    WHERE l.work_date BETWEEN %s AND %s
    """
    args: list = [start, end]
    if not all_employees:
        sql += " AND l.employee_id = %s"
        args.append(user_id)
    elif ids is not None:
        sql += " AND l.employee_id = ANY(%s)"
        args.append(ids)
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
                site_name=x["site_name"],
                distance_m=None if x["distance_m"] is None else round(x["distance_m"]),
                explained=x["explanation_id"] is not None,
            )
        tin = d["in"]["at"].astimezone(store.TZ).time() if d["in"] else None
        tout = d["out"]["at"].astimezone(store.TZ).time() if d["out"] else None
        r = d["r"]
        out.append(AttendanceDay(
            date=wd.isoformat(),
            employee=Employee(id=r["employee_id"], full_name=r["full_name"], avatar_url=r["avatar_url"]),
            check_in=log(d["in"]),
            check_out=log(d["out"]),
            # giờ vào theo phân công ở điểm chấm vào, giờ ra theo phân công ở điểm chấm ra; không có thì ca mặc định
            late_minutes=max(0, _minutes_between(d["in"]["start_time"] or SHIFT_START, tin)) if tin else 0,
            overtime_minutes=max(0, _minutes_between(d["out"]["end_time"] or SHIFT_END, tout)) if tout else 0,
        ))
    return out


def today(user_id: str) -> Attendance:
    day = store.now().date()
    days = _days(user_id, day, day, all_employees=False)
    d = days[0] if days else None
    with db.pool().connection() as conn:
        sites = [s["name"] for s in _assigned_sites(conn, user_id, day)]
        h = conn.execute(
            "SELECT min(start_time) AS s, max(end_time) AS e FROM site_assignments WHERE employee_id = %s"
            " AND date_from <= %s AND (date_to IS NULL OR date_to >= %s)",
            (user_id, day, day),
        ).fetchone()
    return Attendance(
        shift_start=(h["s"] or SHIFT_START).strftime("%H:%M"),
        shift_end=(h["e"] or SHIFT_END).strftime("%H:%M"),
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
        _need(conn, user_id, TK, "view")
        ids = _scope_ids(conn, user_id, TK)
    return _days(None, start, end, all_employees=True, ids=ids)


def photo_path(user_id: str, log_id: int) -> Path:
    with db.pool().connection() as conn:
        r = conn.execute("SELECT employee_id, photo FROM attendance_logs WHERE id = %s", (log_id,)).fetchone()
        if r is None or r["photo"] is None or not _sees(conn, user_id, r["employee_id"], TK):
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
        start_time=r["start_time"].strftime("%H:%M") if r["start_time"] else None,
        end_time=r["end_time"].strftime("%H:%M") if r["end_time"] else None,
    )


ASSIGNMENT_SELECT = """
SELECT a.*, e.full_name, e.avatar_url, s.name AS site_name
FROM site_assignments a
JOIN employees e ON e.id = a.employee_id
JOIN work_sites s ON s.id = a.site_id
"""


def list_assignments(user_id: str, day: date | None, mine: bool = False) -> list[SiteAssignment]:
    """Admin thấy mọi phân công, nhân viên chỉ thấy của mình. day: chỉ lấy phân công còn hiệu lực ngày đó."""
    sql, args = ASSIGNMENT_SELECT + " WHERE true", []
    with db.pool().connection() as conn:
        ids = [user_id] if mine else _scope_ids(conn, user_id, WS)
        if ids is not None:
            sql += " AND a.employee_id = ANY(%s)"
            args.append(ids)
        if day is not None:
            sql += " AND a.date_from <= %s AND (a.date_to IS NULL OR a.date_to >= %s)"
            args += [day, day]
        rows = conn.execute(sql + " ORDER BY a.date_from DESC, e.full_name, a.id", args).fetchall()
    return [_assignment(r) for r in rows]


def create_assignment(user_id: str, body: SiteAssignmentCreate) -> SiteAssignment:
    with db.pool().connection() as conn:
        p = _need(conn, user_id, WS, "create")
        if conn.execute("SELECT 1 FROM employees WHERE id = %s", (body.employee_id,)).fetchone() is None:
            raise AttendanceError("Nhân viên không tồn tại")
        _in_scope(conn, p, body.employee_id)
        if conn.execute("SELECT 1 FROM work_sites WHERE id = %s", (body.site_id,)).fetchone() is None:
            raise AttendanceError("Điểm chấm công không tồn tại")
        new_id = conn.execute(
            "INSERT INTO site_assignments (employee_id, site_id, date_from, date_to, start_time, end_time)"
            " VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
            (body.employee_id, body.site_id, body.date_from, body.date_to, body.start_time, body.end_time),
        ).fetchone()["id"]
        r = conn.execute(ASSIGNMENT_SELECT + " WHERE a.id = %s", (new_id,)).fetchone()
    return _assignment(r)


def delete_site(user_id: str, site_id: int) -> None:
    with db.pool().connection() as conn:  # một transaction: xoá phân công + điểm cùng lúc
        _need(conn, user_id, WS, "delete")
        if conn.execute("SELECT 1 FROM work_sites WHERE id = %s FOR UPDATE", (site_id,)).fetchone() is None:
            raise NotFound
        # Giữ lịch sử chấm công: điểm đã có lượt chấm thì chỉ cho ngừng, không cho xoá
        if conn.execute("SELECT 1 FROM attendance_logs WHERE site_id = %s LIMIT 1", (site_id,)).fetchone():
            raise AttendanceConflict("Điểm này đã có lượt chấm công, không thể xoá. Hãy sửa và bỏ chọn \"Đang sử dụng\" để ngừng")
        conn.execute("DELETE FROM site_assignments WHERE site_id = %s", (site_id,))
        conn.execute("DELETE FROM work_sites WHERE id = %s", (site_id,))


def list_devices(user_id: str) -> list[EmployeeDevice]:
    with db.pool().connection() as conn:
        p = _need(conn, user_id, WS, "view")
        ids = rbac.visible_ids(conn, p, "hr")
        rows = conn.execute(
            "SELECT d.*, e.full_name, e.avatar_url FROM employee_devices d JOIN employees e ON e.id = d.employee_id"
            " WHERE %s::text[] IS NULL OR d.employee_id = ANY(%s) ORDER BY e.full_name",
            (ids, ids),
        ).fetchall()
    return [
        EmployeeDevice(
            employee=Employee(id=r["employee_id"], full_name=r["full_name"], avatar_url=r["avatar_url"]),
            device_name=r["device_name"], bound_at=r["bound_at"],
        )
        for r in rows
    ]


def unbind_device(user_id: str, employee_id: str) -> None:
    with db.pool().connection() as conn:
        _in_scope(conn, _need(conn, user_id, WS, "edit"), employee_id)
        if conn.execute("DELETE FROM employee_devices WHERE employee_id = %s", (employee_id,)).rowcount == 0:
            raise NotFound


def delete_assignment(user_id: str, assignment_id: int) -> None:
    with db.pool().connection() as conn:
        p = _need(conn, user_id, WS, "delete")
        a = conn.execute("SELECT employee_id FROM site_assignments WHERE id = %s", (assignment_id,)).fetchone()
        if a is None:
            raise NotFound
        _in_scope(conn, p, a["employee_id"])
        conn.execute("DELETE FROM site_assignments WHERE id = %s", (assignment_id,))


# ---------- Giải trình công ----------

KIND_LABEL = {"in": "giờ vào", "out": "giờ ra"}

EXPLANATION_SELECT = """
SELECT x.*, e.full_name, e.avatar_url, s.name AS site_name, r.full_name AS reviewer_name
FROM attendance_explanations x
JOIN employees e ON e.id = x.employee_id
LEFT JOIN work_sites s ON s.id = x.site_id
LEFT JOIN employees r ON r.id = x.reviewer_id
"""


def _explanation(r: dict) -> Explanation:
    return Explanation(
        id=r["id"],
        employee=Employee(id=r["employee_id"], full_name=r["full_name"], avatar_url=r["avatar_url"]),
        work_date=r["work_date"].isoformat(), kind=r["kind"],
        check_in=r["check_in"].strftime("%H:%M") if r["check_in"] else None,
        check_out=r["check_out"].strftime("%H:%M") if r["check_out"] else None,
        location=r["location"], site_id=r["site_id"], site_name=r["site_name"], reason=r["reason"], photo_count=len(r["photos"]),
        status=r["status"], review_note=r["review_note"], reviewer_name=r["reviewer_name"],
        reviewed_at=r["reviewed_at"], created_at=r["created_at"],
    )


def _get_explanation(conn, ex_id: int) -> Explanation:
    return _explanation(conn.execute(EXPLANATION_SELECT + " WHERE x.id = %s", (ex_id,)).fetchone())


def _kinds(kind: str) -> list[str]:
    return ["in", "out"] if kind == "both" else [kind]


def _existing_kinds(conn, employee_id: str, day: date) -> set[str]:
    return {
        r["kind"]
        for r in conn.execute(
            "SELECT kind FROM attendance_logs WHERE employee_id = %s AND work_date = %s", (employee_id, day)
        )
    }


def _check_explanation_logs(kind: str, done: set[str]) -> None:
    for k in _kinds(kind):
        if k in done:
            raise AttendanceConflict(f"Ngày này đã có {KIND_LABEL[k]}, không cần giải trình")
    if kind == "out" and "in" not in done:
        raise AttendanceConflict("Ngày này chưa có giờ vào, hãy chọn giải trình cả ngày")


def create_explanation(user_id: str, body: ExplanationCreate) -> Explanation:
    now = store.now()
    today = now.date()
    if body.work_date > today:
        raise AttendanceError("Không giải trình cho ngày trong tương lai")
    if (today - body.work_date).days > EXPLAIN_WINDOW_DAYS:
        raise AttendanceError(f"Chỉ giải trình được trong vòng {EXPLAIN_WINDOW_DAYS} ngày")
    tin = time.fromisoformat(body.check_in) if body.check_in else None
    tout = time.fromisoformat(body.check_out) if body.check_out else None
    if body.kind != "out" and tin is None:
        raise AttendanceError("Nhập giờ vào")
    if body.kind != "in" and tout is None:
        raise AttendanceError("Nhập giờ ra")
    if body.kind == "in":
        tout = None
    if body.kind == "out":
        tin = None
    if tin and tout and tout <= tin:
        raise AttendanceError("Giờ ra phải sau giờ vào")
    if body.work_date == today and any(t and t > now.time() for t in (tin, tout)):
        raise AttendanceError("Giờ khai không được ở tương lai")
    site_id = body.site_id if body.location == "field" else None
    if body.location == "field" and not body.photos:
        raise AttendanceError("Làm việc ngoài công ty phải có ít nhất 1 ảnh bằng chứng")
    photos = [_decode_photo(p) for p in body.photos]

    d = photo_dir()
    d.mkdir(parents=True, exist_ok=True)
    names = [f"{uuid.uuid4().hex}.jpg" for _ in photos]
    try:
        with db.pool().connection() as conn:
            if site_id is not None and site_id not in {s["id"] for s in _assigned_sites(conn, user_id, body.work_date)}:
                raise AttendanceError("Bạn không được phân công điểm này vào ngày đã chọn")
            _check_explanation_logs(body.kind, _existing_kinds(conn, user_id, body.work_date))
            for n, data in zip(names, photos):
                (d / n).write_bytes(data)
            try:
                new_id = conn.execute(
                    """INSERT INTO attendance_explanations
                       (employee_id, work_date, kind, check_in, check_out, location, site_id, reason, photos)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                    (user_id, body.work_date, body.kind, tin, tout, body.location, site_id, body.reason, names),
                ).fetchone()["id"]
            except psycopg.errors.UniqueViolation:
                raise AttendanceConflict("Ngày này đã có một giải trình đang chờ duyệt")
            return _get_explanation(conn, new_id)
    except Exception:
        for n in names:
            (d / n).unlink(missing_ok=True)
        raise


def list_explanations(user_id: str, status: str | None, mine: bool = False) -> list[Explanation]:
    """Admin thấy mọi giải trình, nhân viên chỉ thấy của mình."""
    sql, args = EXPLANATION_SELECT + " WHERE true", []
    with db.pool().connection() as conn:
        ids = [user_id] if mine else _scope_ids(conn, user_id, TK)
        if ids is not None:
            sql += " AND x.employee_id = ANY(%s)"
            args.append(ids)
        if status:
            sql += " AND x.status = %s"
            args.append(status)
        # shortcut: 200 bản ghi mới nhất, chưa phân trang; thêm cursor khi danh sách dài
        rows = conn.execute(sql + " ORDER BY x.created_at DESC, x.id DESC LIMIT 200", args).fetchall()
    return [_explanation(r) for r in rows]


def review_explanation(user_id: str, ex_id: int, approve: bool, note: str | None) -> Explanation:
    if not approve and not note:
        raise AttendanceError("Nhập lý do từ chối")
    with db.pool().connection() as conn:
        p = _need(conn, user_id, TK, "approve")
        x = conn.execute("SELECT * FROM attendance_explanations WHERE id = %s FOR UPDATE", (ex_id,)).fetchone()
        if x is None:
            raise NotFound
        _in_scope(conn, p, x["employee_id"])
        if x["status"] != "pending":
            raise AttendanceConflict("Giải trình này đã được xử lý")
        if approve:
            # KTV có thể đã chấm được trong lúc chờ duyệt
            _check_explanation_logs(x["kind"], _existing_kinds(conn, x["employee_id"], x["work_date"]))
            for k in _kinds(x["kind"]):
                t = x["check_in"] if k == "in" else x["check_out"]
                conn.execute(
                    """INSERT INTO attendance_logs (employee_id, work_date, kind, at, site_id, device, explanation_id)
                       VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                    (x["employee_id"], x["work_date"], k, datetime.combine(x["work_date"], t, store.TZ),
                     x["site_id"], "Giải trình", ex_id),
                )
        conn.execute(
            "UPDATE attendance_explanations SET status = %s, reviewer_id = %s, review_note = %s, reviewed_at = now() WHERE id = %s",
            ("approved" if approve else "rejected", user_id, note or None, ex_id),
        )
        return _get_explanation(conn, ex_id)


def explanation_photo_path(user_id: str, ex_id: int, idx: int) -> Path:
    with db.pool().connection() as conn:
        r = conn.execute("SELECT employee_id, photos FROM attendance_explanations WHERE id = %s", (ex_id,)).fetchone()
        if r is None or not _sees(conn, user_id, r["employee_id"], TK):
            raise NotFound
    if not 0 <= idx < len(r["photos"]):
        raise NotFound
    p = photo_dir() / r["photos"][idx]
    if not p.is_file():
        raise NotFound
    return p
