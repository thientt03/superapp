from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StringConstraints, field_validator, model_validator


class User(BaseModel):
    id: str
    full_name: str
    avatar_url: str | None


class Attendance(BaseModel):
    shift_start: str
    shift_end: str
    checked_in_at: str | None
    checked_out_at: str | None
    sites_today: list[str] = []


class Event(BaseModel):
    id: str
    title: str
    start_time: str
    end_time: str | None
    location: str | None


class PinnedApp(BaseModel):
    id: str
    name: str


class Notifications(BaseModel):
    unread_count: int


class Notification(BaseModel):
    id: int
    kind: str
    title: str
    body: str
    link: str
    created_at: str
    read: bool


class NotificationFeed(BaseModel):
    unread_count: int
    items: list[Notification]


class Employee(BaseModel):
    id: str
    full_name: str
    avatar_url: str | None


Status = Literal["todo", "in_progress", "done"]
Priority = Literal["low", "medium", "high"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00]*$")]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000, pattern=r"^[^\x00]*$")]
AssigneeId = Annotated[str, StringConstraints(max_length=64, pattern=r"^[^\x00]*$")]


DocTypeCode = Annotated[str, StringConstraints(max_length=64, pattern=r"^[^\x00]*$")]
RefNo = Annotated[str, StringConstraints(strip_whitespace=True, max_length=50, pattern=r"^[^\x00]*$")]
Comment = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000, pattern=r"^[^\x00]*$")]
RejectReason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000, pattern=r"^[^\x00]*$")
]
Amount = Annotated[StrictInt, Field(gt=0, le=999_999_999_999)]
ApprovalStatus = Literal["pending", "approved", "rejected", "cancelled"]


class Task(BaseModel):
    id: int
    title: str
    description: str | None
    status: Status
    priority: Priority
    due_date: str | None
    is_overdue: bool
    can_edit: bool
    assigner: Employee
    assignee: Employee
    created_at: str
    updated_at: str


class TaskPage(BaseModel):
    items: list[Task]
    next_cursor: str | None


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title
    description: Description | None = None
    assignee_id: AssigneeId
    due_date: date | None = None
    priority: Priority = "medium"


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title | None = None
    description: Description | None = None
    assignee_id: AssigneeId | None = None
    due_date: date | None = None
    priority: Priority | None = None
    status: Status | None = None

    @model_validator(mode="after")
    def _no_null(self):
        for f in ("title", "assignee_id", "priority", "status"):
            if f in self.model_fields_set and getattr(self, f) is None:
                raise ValueError(f"{f} không được null")
        return self


class FlowStep(BaseModel):
    level: int
    approver: Employee
    max_amount: int | None = None  # duyệt đến số tiền này; None = không giới hạn


class ApprovalType(BaseModel):
    code: str
    name: str
    has_amount: bool
    has_date_range: bool
    steps: list[FlowStep]


class ApprovalTypeList(BaseModel):
    can_edit: bool
    items: list[ApprovalType]


class FlowUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approver_ids: list[AssigneeId] = Field(max_length=5)
    # hạn mức từng cấp (cùng thứ tự approver_ids); bỏ trống thì giữ hạn mức cũ theo cấp
    max_amounts: list[Annotated[int, Field(gt=0, le=10**15)] | None] | None = None


class ApprovalStep(BaseModel):
    level: int
    approver: Employee
    decision: Literal["approved", "rejected"] | None
    comment: str | None
    decided_at: str | None


class ApprovalRequest(BaseModel):
    id: int
    doc_type: str
    doc_type_name: str
    title: str
    description: str | None
    ref_no: str | None
    amount: int | None
    start_date: str | None
    end_date: str | None
    status: ApprovalStatus
    current_level: int | None
    requester: Employee
    steps: list[ApprovalStep]
    can_approve: bool
    can_cancel: bool
    created_at: str
    updated_at: str


class ApprovalPage(BaseModel):
    items: list[ApprovalRequest]
    next_cursor: str | None


class ApprovalCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_type: DocTypeCode
    title: Title
    description: Description | None = None
    ref_no: RefNo | None = None
    amount: Amount | None = None
    start_date: date | None = None
    end_date: date | None = None


class ApprovalApprove(BaseModel):
    model_config = ConfigDict(extra="forbid")
    comment: Comment | None = None


class ApprovalReject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    comment: RejectReason


class Dashboard(BaseModel):
    user: User
    attendance: Attendance
    events_today: list[Event]
    pinned_apps: list[PinnedApp]
    notifications: Notifications
    my_task: Task | None = None
    pending_approval_count: int = 0


class LoginRequest(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


Channel = Literal["zalo", "facebook", "zalo_personal"]
InboxStatus = Literal["open", "done"]
MessageBody = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]*$")]
CustomerName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00]*$")]


class ChannelInfo(BaseModel):
    channel: Channel
    connected: bool  # False: chưa có token, chạy chế độ giả lập


class InboxMessage(BaseModel):
    id: int
    direction: Literal["in", "out"]
    body: str
    sender: Employee | None
    created_at: str
    by_agent: bool = False
    sender_name: str | None = None  # người gửi trong nhóm; tin đi: gửi thẳng từ điện thoại công ty


class Conversation(BaseModel):
    id: int
    channel: Channel
    customer_name: str
    customer_avatar: str | None
    assignees: list[Employee]
    status: InboxStatus
    unread: int
    last_message_at: str
    last_message_preview: str
    has_draft: bool = False
    agent_enabled: bool = True
    is_group: bool = False


class DraftOut(BaseModel):
    id: int
    reply: str
    topic: str
    risk: Literal["low", "medium", "high"]
    reason: str
    review_reason: str
    facts: list[str]
    created_at: str
    expires_at: str | None


class ConversationDetail(Conversation):
    messages: list[InboxMessage]
    draft: DraftOut | None = None


class DraftApprove(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: MessageBody | None = None  # gửi kèm nội dung = đã sửa nháp


class ReplyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: MessageBody


class ConversationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assignee_ids: list[AssigneeId] | None = Field(default=None, max_length=50)  # gửi [] để bỏ giao hết
    status: InboxStatus | None = None
    agent_enabled: StrictBool | None = None


class StyleInfo(BaseModel):
    style_guide: str
    imported: int
    approved: int


class StyleImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["text", "facebook"]
    content: str = Field(min_length=1, max_length=5_000_000)
    staff_names: list[Annotated[str, StringConstraints(min_length=1, max_length=100)]] = Field(min_length=1, max_length=10)
    dry_run: StrictBool = False


class StylePair(BaseModel):
    customer_text: str
    reply: str


class StyleImportResult(BaseModel):
    conversations: int
    pairs: int
    added: int
    duplicates: int
    samples: list[StylePair]


class StyleGuide(BaseModel):
    model_config = ConfigDict(extra="forbid")
    style_guide: str = Field(max_length=4000)


class SimulateIncoming(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: Channel
    customer_name: CustomerName
    body: MessageBody
Coord = Annotated[float, Field(allow_inf_nan=False)]


class WorkSite(BaseModel):
    id: int
    name: str
    address: str | None
    map_url: str | None = None
    lat: float
    lng: float
    radius_m: int
    active: bool


class WorkSiteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    map_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000, pattern=r"^https://")] | None = None
    lat: Annotated[Coord, Field(ge=-90, le=90)]
    lng: Annotated[Coord, Field(ge=-180, le=180)]
    radius_m: Annotated[int, Field(ge=20, le=5000)] = 200
    active: bool = True


class WorkSiteUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    map_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000, pattern=r"^https://")] | None = None
    lat: Annotated[Coord, Field(ge=-90, le=90)] | None = None
    lng: Annotated[Coord, Field(ge=-180, le=180)] | None = None
    radius_m: Annotated[int, Field(ge=20, le=5000)] | None = None
    active: bool | None = None


class CheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lat: Annotated[Coord, Field(ge=-90, le=90)]
    lng: Annotated[Coord, Field(ge=-180, le=180)]
    accuracy_m: Annotated[Coord, Field(ge=0, le=100_000)]
    is_mocked: bool = False
    photo: Annotated[str, Field(min_length=1, max_length=4_200_000)]  # JPEG base64, tối đa ~3 MB
    device: Annotated[str, Field(max_length=200)] | None = None
    # mã ngẫu nhiên app tạo 1 lần và giữ trong Keychain/Keystore
    device_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{16,128}$")]


class AttendanceLog(BaseModel):
    id: int
    at: str
    site_name: str
    distance_m: int | None  # None: ghi từ giải trình, không có GPS
    explained: bool = False


class AttendanceDay(BaseModel):
    date: str
    employee: Employee
    check_in: AttendanceLog | None
    check_out: AttendanceLog | None
    late_minutes: int
    overtime_minutes: int


ExplanationKind = Literal["in", "out", "both"]
ExplanationLocation = Literal["office", "field"]
ExplanationStatus = Literal["pending", "approved", "rejected"]
HHMM = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class ExplanationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    work_date: date
    kind: ExplanationKind
    check_in: HHMM | None = None
    check_out: HHMM | None = None
    location: ExplanationLocation
    site_id: int | None = None  # chỉ dùng khi ngoài công ty
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=1000)]
    photos: Annotated[list[Annotated[str, Field(min_length=1, max_length=4_200_000)]], Field(max_length=3)] = []


class ExplanationReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class Explanation(BaseModel):
    id: int
    employee: Employee
    work_date: str
    kind: ExplanationKind
    check_in: str | None
    check_out: str | None
    location: ExplanationLocation
    site_id: int | None
    site_name: str | None
    reason: str
    photo_count: int
    status: ExplanationStatus
    review_note: str | None
    reviewer_name: str | None
    reviewed_at: datetime | None
    created_at: datetime


class EmployeeDevice(BaseModel):
    employee: Employee
    device_name: str | None
    bound_at: datetime


class SiteAssignment(BaseModel):
    id: int
    employee: Employee
    site_id: int
    site_name: str
    date_from: str
    date_to: str | None
    start_time: str | None = None  # "HH:MM"; None = ca mặc định
    end_time: str | None = None


class SiteAssignmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    employee_id: Annotated[str, Field(min_length=1, max_length=64)]
    site_id: int
    date_from: date
    date_to: date | None = None
    start_time: HHMM | None = None
    end_time: HHMM | None = None

    @model_validator(mode="after")
    def _range(self):
        if self.date_to is not None and self.date_to < self.date_from:
            raise ValueError("Ngày kết thúc phải sau ngày bắt đầu")
        if (self.start_time is None) != (self.end_time is None):
            raise ValueError("Nhập cả giờ vào và giờ ra, hoặc để trống cả hai")
        if self.start_time is not None and self.end_time <= self.start_time:
            raise ValueError("Giờ ra phải sau giờ vào")
        return self


# ---------- Phân quyền & tài khoản ----------

RoleId = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^ROLE-[A-Z0-9-]{1,40}$")]
EmpId = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class RoleOut(BaseModel):
    id: str
    name: str
    description: str
    is_system: bool
    user_count: int


class RoleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: RoleId | None = None
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""


class RoleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class MatrixIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    screens: dict[Annotated[str, StringConstraints(max_length=100)], list[Literal["view", "create", "edit", "delete", "approve", "export"]]] = Field(max_length=200)
    scopes: dict[str, Literal["own", "department", "branch", "all"]] = Field(default_factory=dict, max_length=20)
    flags: list[str] = Field(default_factory=list, max_length=20)


class AuditEntry(BaseModel):
    action: str
    detail: dict
    at: datetime
    actor_name: str | None


class MatrixOut(BaseModel):
    role: RoleOut
    screens: dict[str, list[str]]
    scopes: dict[str, str]
    flags: list[str]
    audit: list[AuditEntry]


class MyPermissions(BaseModel):
    admin: bool
    screens: dict[str, list[str]]
    scopes: dict[str, str]
    flags: list[str]


class BranchOut(BaseModel):
    id: str
    code: str
    name: str
    address: str
    manager: str


OrgCode = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_-]{0,30}$")]  # "" = tự sinh (tạo) hoặc giữ mã (sửa)
OrgName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class BranchIn(BaseModel):
    code: OrgCode | None = None
    name: OrgName | None = None
    address: str | None = Field(None, max_length=500)
    manager: str | None = Field(None, max_length=50)


class DepartmentOut(BaseModel):
    id: str
    code: str
    name: str
    branch_code: str
    branch_name: str
    parent_code: str | None
    branch: str
    parent: str
    head: str
    status: Literal["active", "inactive"]


class DepartmentIn(BaseModel):
    code: OrgCode | None = None
    name: OrgName | None = None
    branch: OrgCode | None = None
    parent: str | None = Field(None, max_length=30)  # "" = không có phòng ban cha
    head: str | None = Field(None, max_length=50)
    status: Literal["active", "inactive"] | None = None


Username = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9._-]{3,50}$")]
Password = Annotated[str, Field(min_length=6, max_length=128)]


class AccountOut(BaseModel):
    id: str
    full_name: str
    username: str
    active: bool
    department_code: str | None
    department_name: str | None
    branch_code: str | None
    branch_name: str | None
    role_ids: list[str]


class AccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: EmpId | None = None
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    username: Username
    password: Password
    department_code: str | None = None
    role_ids: list[RoleId] = Field(default_factory=list, max_length=20)
    active: StrictBool = True


class AccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    username: Username | None = None
    password: Password | None = None  # để trống = giữ mật khẩu cũ
    department_code: str | None = None
    role_ids: list[RoleId] | None = Field(default=None, max_length=20)
    active: StrictBool | None = None


# ---------- Zalo cá nhân (zalo-bridge) ----------

ZaloId = Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z_-]{1,64}$")]
ZaloText = Annotated[str, StringConstraints(max_length=4000, pattern=r"^[^\x00]*$")]


class ZaloEvent(BaseModel):
    thread_id: ZaloId
    is_group: bool = False
    thread_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00]*$")]
    sender_name: Annotated[str, StringConstraints(max_length=200, pattern=r"^[^\x00]*$")] | None = None
    is_self: bool = False   # tin do chính số công ty gửi (từ điện thoại hoặc Zalo khác)
    history: bool = False   # tin cũ kéo về làm ngữ cảnh, không báo, không soạn nháp
    text: ZaloText
    msg_id: ZaloId
    ts: Annotated[int, Field(gt=0, lt=10**14)]  # mili giây

    @field_validator("text")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Tin nhắn trống")
        return v


class ZaloEvents(BaseModel):
    events: Annotated[list[ZaloEvent], Field(max_length=500)]


class ZaloQuality(BaseModel):
    reviewed: int
    exact: int
    edited: int
    rejected: int
    window: int
    auto_blocked: str


class ZaloSync(BaseModel):
    # requesting | waiting_confirm (chờ bấm đồng ý trên điện thoại) | running | done | error
    status: str
    days: int
    conversations: int = 0
    messages: int = 0
    error: str | None = None


class ZaloPersonalStatus(BaseModel):
    configured: bool
    # off: chưa cấu hình | bridge_down | logged_out | qr | connecting | connected | kicked | error
    state: str
    account_name: str | None
    qr: str | None  # ảnh QR dạng data:image/png;base64
    error: str | None
    sync: ZaloSync | None = None
    quality: ZaloQuality
