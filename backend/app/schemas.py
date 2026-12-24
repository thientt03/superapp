from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StringConstraints, model_validator


class User(BaseModel):
    id: str
    full_name: str
    avatar_url: str | None


class Attendance(BaseModel):
    shift_start: str
    checked_in_at: str | None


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


Channel = Literal["zalo", "facebook"]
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
