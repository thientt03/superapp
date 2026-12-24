import json
import os

from datetime import date, datetime

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from typing import Literal

from fastapi import Query

from app import accounts, approvals, attendance, auth, db, inbox, maps, notifications, rbac, records, store, tasks, zalo_personal
from app.agent import llm, style
from app.schemas import (
    ZaloEvents,
    ZaloPersonalStatus,
    ApprovalApprove,
    ApprovalCreate,
    ApprovalPage,
    ApprovalRequest,
    ApprovalReject,
    ApprovalStatus,
    ApprovalType,
    ApprovalTypeList,
    Channel,
    ChannelInfo,
    Conversation,
    ConversationDetail,
    ConversationUpdate,
    DraftApprove,
    InboxStatus,
    NotificationFeed,
    StyleGuide,
    StyleImport,
    StyleImportResult,
    StyleInfo,
    AccountCreate,
    AccountOut,
    AccountUpdate,
    BranchIn,
    BranchOut,
    DepartmentIn,
    DepartmentOut,
    MatrixIn,
    MatrixOut,
    MyPermissions,
    RoleCreate,
    RoleOut,
    RoleUpdate,
    User,
    ReplyCreate,
    SimulateIncoming,
    AttendanceDay,
    CheckRequest,
    Dashboard,
    Employee,
    EmployeeDevice,
    Explanation,
    ExplanationCreate,
    ExplanationReview,
    ExplanationStatus,
    FlowUpdate,
    LoginRequest,
    Status,
    Task,
    TaskCreate,
    TaskPage,
    TaskUpdate,
    SiteAssignment,
    SiteAssignmentCreate,
    Token,
    WorkSite,
    WorkSiteCreate,
    WorkSiteUpdate,
)

app = FastAPI(title="SuperApp API")

origins = [
    o.strip()
    for o in os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    # ensure_ascii: input có surrogate lẻ ("\ud800") làm handler mặc định ném UnicodeEncodeError
    try:
        body = json.dumps({"detail": jsonable_encoder(exc.errors())}, ensure_ascii=True)
    except RecursionError:  # BM-03: body JSON lồng sâu, `input` trong lỗi làm encoder đệ quy quá giới hạn
        body = json.dumps({"detail": [{"type": "json_invalid", "loc": ["body"], "msg": "JSON decode error"}]})
    return Response(body, status_code=422, media_type="application/json")


def _unauthorized() -> HTTPException:
    return HTTPException(
        401,
        "Chưa đăng nhập hoặc phiên đã hết hạn",
        headers={"WWW-Authenticate": "Bearer"},
    )


def current_token(
    cred: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False)),
) -> str:
    if cred is None or auth.user_for_token(cred.credentials) is None:
        raise _unauthorized()
    return cred.credentials


def current_user(token: str = Depends(current_token)) -> str:
    user = auth.user_for_token(token)
    if user is None or not accounts.is_active(user):  # token hết hạn/logout giữa hai lần tra, hoặc tài khoản bị khoá
        raise _unauthorized()
    return user


def need(screen: str, action: str = "view"):
    """Dependency: người gọi phải có quyền (màn hình, hành động)."""
    def dep(user_id: str = Depends(current_user)) -> str:
        rbac.perms(user_id).require(screen, action)
        return user_id
    return dep


@app.exception_handler(rbac.Forbidden)
def _forbidden(request: Request, e: rbac.Forbidden):
    return JSONResponse({"detail": str(e)}, status_code=403)


NOT_FOUND = "Không tìm thấy công việc"
APPROVAL_NOT_FOUND = "Không tìm thấy yêu cầu phê duyệt"


@app.post("/api/auth/login", response_model=Token)
def login(body: LoginRequest, request: Request):
    ip = request.client.host if request.client else ""
    wait = auth.reserve_attempt(body.username, ip)
    if wait is not None:
        raise HTTPException(
            429,
            "Thử đăng nhập quá nhiều lần, vui lòng thử lại sau",
            headers={"Retry-After": str(wait)},
        )
    token = auth.login(body.username, body.password)
    if token is None:
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
    auth.clear_failures(body.username, ip)
    return Token(access_token=token)


@app.post("/api/auth/logout", status_code=204)
def logout(token: str = Depends(current_token)):
    auth.logout(token)
    return Response(status_code=204)


@app.get("/api/dashboard", response_model=Dashboard)
def dashboard(user_id: str = Depends(current_user)):
    d = store.get_dashboard(attendance.today(user_id))
    with db.pool().connection() as conn:
        u = conn.execute("SELECT id, full_name, avatar_url FROM employees WHERE id = %s", (user_id,)).fetchone()
    if u:
        d.user = User(**u)
    d.my_task = tasks.my_task(user_id)
    d.pending_approval_count = approvals.pending_count(user_id)
    d.notifications.unread_count = notifications.unread_count(user_id)
    return d


@app.get("/api/notifications", response_model=NotificationFeed)
def notification_feed(user_id: str = Depends(current_user)):
    return notifications.feed(user_id)


@app.post("/api/notifications/{notif_id}/read", status_code=204)
def notification_read(notif_id: int, user_id: str = Depends(current_user)):
    try:
        notifications.mark_read(user_id, notif_id)
    except notifications.NotFound:
        raise HTTPException(404, "Không tìm thấy thông báo")
    return Response(status_code=204)


@app.post("/api/notifications/read-all", status_code=204)
def notification_read_all(user_id: str = Depends(current_user)):
    notifications.mark_read(user_id)
    return Response(status_code=204)


def _att(fn, *args):
    try:
        return fn(*args)
    except attendance.AttendanceError as e:
        raise HTTPException(422, str(e))
    except attendance.AttendanceConflict as e:
        raise HTTPException(409, str(e))
    except attendance.Forbidden as e:
        raise HTTPException(403, str(e))
    except attendance.NotFound:
        raise HTTPException(404, "Không tìm thấy")


@app.post("/api/attendance/check-in", response_model=AttendanceDay)
def check_in(body: CheckRequest, user_id: str = Depends(current_user)):
    return _att(attendance.check, user_id, "in", body)


@app.post("/api/attendance/check-out", response_model=AttendanceDay)
def check_out(body: CheckRequest, user_id: str = Depends(current_user)):
    return _att(attendance.check, user_id, "out", body)


@app.get("/api/attendance/me", response_model=list[AttendanceDay])
def my_attendance(month: str | None = Query(None, max_length=7), user_id: str = Depends(current_user)):
    return _att(attendance.my_month, user_id, month)


@app.get("/api/attendance", response_model=list[AttendanceDay])
def all_attendance(
    date_from: date | None = None, date_to: date | None = None, user_id: str = Depends(current_user)
):
    return _att(attendance.list_all, user_id, date_from, date_to)


@app.get("/api/attendance/photos/{log_id}")
def attendance_photo(log_id: int, user_id: str = Depends(current_user)):
    path = _att(attendance.photo_path, user_id, log_id)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/maps/resolve", dependencies=[Depends(current_token)])
def resolve_maps_link(url: str = Query(..., max_length=2000)):
    try:
        return {"url": maps.resolve(url)}
    except maps.MapsLinkError as e:
        raise HTTPException(422, str(e))


@app.post("/api/attendance/explanations", response_model=Explanation, status_code=201)
def create_explanation(body: ExplanationCreate, user_id: str = Depends(current_user)):
    return _att(attendance.create_explanation, user_id, body)


@app.get("/api/attendance/explanations", response_model=list[Explanation])
def explanations(status: ExplanationStatus | None = None, mine: bool = False, user_id: str = Depends(current_user)):
    return _att(attendance.list_explanations, user_id, status, mine)


@app.post("/api/attendance/explanations/{ex_id}/approve", response_model=Explanation)
def approve_explanation(ex_id: int, body: ExplanationReview, user_id: str = Depends(current_user)):
    return _att(attendance.review_explanation, user_id, ex_id, True, body.note)


@app.post("/api/attendance/explanations/{ex_id}/reject", response_model=Explanation)
def reject_explanation(ex_id: int, body: ExplanationReview, user_id: str = Depends(current_user)):
    return _att(attendance.review_explanation, user_id, ex_id, False, body.note)


@app.get("/api/attendance/explanations/{ex_id}/photos/{idx}")
def explanation_photo(ex_id: int, idx: int, user_id: str = Depends(current_user)):
    path = _att(attendance.explanation_photo_path, user_id, ex_id, idx)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/work-sites", response_model=list[WorkSite], dependencies=[Depends(current_token)])
def work_sites():
    return attendance.list_sites()


@app.post("/api/work-sites", response_model=WorkSite, status_code=201)
def create_work_site(body: WorkSiteCreate, user_id: str = Depends(current_user)):
    return _att(attendance.create_site, user_id, body)


@app.patch("/api/work-sites/{site_id}", response_model=WorkSite)
def update_work_site(site_id: int, body: WorkSiteUpdate, user_id: str = Depends(current_user)):
    if not body.model_fields_set:
        raise HTTPException(422, "Không có trường nào để cập nhật")
    return _att(attendance.update_site, user_id, site_id, body)


@app.get("/api/site-assignments", response_model=list[SiteAssignment])
def site_assignments(day: date | None = None, mine: bool = False, user_id: str = Depends(current_user)):
    return _att(attendance.list_assignments, user_id, day, mine)


@app.post("/api/site-assignments", response_model=SiteAssignment, status_code=201)
def create_site_assignment(body: SiteAssignmentCreate, user_id: str = Depends(current_user)):
    return _att(attendance.create_assignment, user_id, body)


@app.delete("/api/work-sites/{site_id}", status_code=204)
def delete_work_site(site_id: int, user_id: str = Depends(current_user)):
    _att(attendance.delete_site, user_id, site_id)
    return Response(status_code=204)


@app.get("/api/employee-devices", response_model=list[EmployeeDevice])
def employee_devices(user_id: str = Depends(current_user)):
    return _att(attendance.list_devices, user_id)


@app.delete("/api/employee-devices/{employee_id}", status_code=204)
def unbind_employee_device(employee_id: str, user_id: str = Depends(current_user)):
    _att(attendance.unbind_device, user_id, employee_id)
    return Response(status_code=204)


@app.delete("/api/site-assignments/{assignment_id}", status_code=204)
def delete_site_assignment(assignment_id: int, user_id: str = Depends(current_user)):
    _att(attendance.delete_assignment, user_id, assignment_id)
    return Response(status_code=204)


@app.get("/api/employees", response_model=list[Employee], dependencies=[Depends(current_token)])
def employees():
    return tasks.list_employees()


@app.get("/api/tasks", response_model=TaskPage, dependencies=[Depends(need("/tasks", "view"))])
def list_tasks(
    scope: Literal["assigned_to_me", "assigned_by_me"] = "assigned_to_me",
    status: Status | None = None,
    limit: int = Query(20, ge=1, le=50),
    cursor: str | None = None,
    user_id: str = Depends(current_user),
):
    try:
        return tasks.list_tasks(user_id, scope, status, limit, cursor)
    except tasks.InvalidCursor:
        raise HTTPException(422, "Cursor không hợp lệ")


@app.get("/api/tasks/{task_id}", response_model=Task, dependencies=[Depends(need("/tasks", "view"))])
def get_task(task_id: int, user_id: str = Depends(current_user)):
    try:
        return tasks.get_task(user_id, task_id)
    except tasks.TaskNotFound:
        raise HTTPException(404, NOT_FOUND)


@app.post("/api/tasks", response_model=Task, status_code=201, dependencies=[Depends(need("/tasks", "create"))])
def create_task(body: TaskCreate, user_id: str = Depends(current_user)):
    try:
        return tasks.create_task(user_id, body)
    except tasks.AssigneeNotFound:
        raise HTTPException(422, "Người được giao không tồn tại")


@app.patch("/api/tasks/{task_id}", response_model=Task, dependencies=[Depends(need("/tasks", "edit"))])
def update_task(task_id: int, body: TaskUpdate, user_id: str = Depends(current_user)):
    if not body.model_fields_set:
        raise HTTPException(422, "Không có trường nào để cập nhật")
    try:
        return tasks.update_task(user_id, task_id, body)
    except tasks.TaskNotFound:
        raise HTTPException(404, NOT_FOUND)
    except tasks.TaskForbidden as e:
        raise HTTPException(403, str(e))
    except tasks.AssigneeNotFound:
        raise HTTPException(422, "Người được giao không tồn tại")


@app.delete("/api/tasks/{task_id}", status_code=204, dependencies=[Depends(need("/tasks", "delete"))])
def delete_task(task_id: int, user_id: str = Depends(current_user)):
    try:
        tasks.delete_task(user_id, task_id)
    except tasks.TaskNotFound:
        raise HTTPException(404, NOT_FOUND)
    except tasks.TaskForbidden as e:
        raise HTTPException(403, str(e))
    return Response(status_code=204)


@app.get("/api/approval-types", response_model=ApprovalTypeList)
def approval_types(user_id: str = Depends(current_user)):
    return approvals.list_types(user_id)


@app.put("/api/approval-types/{code}/steps", response_model=ApprovalType)
def update_approval_flow(code: str, body: FlowUpdate, user_id: str = Depends(current_user)):
    try:
        return approvals.update_flow(user_id, code, body.approver_ids, body.max_amounts)
    except approvals.ApprovalForbidden as e:
        raise HTTPException(403, str(e))
    except approvals.DocTypeNotFound:
        raise HTTPException(404, "Không tìm thấy loại chứng từ")
    except approvals.ApprovalInvalid as e:
        raise HTTPException(422, str(e))


@app.get("/api/approvals", response_model=ApprovalPage, dependencies=[Depends(need("/approvals", "view"))])
def list_approvals(
    scope: Literal["to_approve", "submitted"] = "to_approve",
    status: ApprovalStatus | None = None,
    limit: int = Query(20, ge=1, le=50),
    cursor: str | None = None,
    user_id: str = Depends(current_user),
):
    try:
        return approvals.list_requests(user_id, scope, status, limit, cursor)
    except approvals.InvalidCursor:
        raise HTTPException(422, "Cursor không hợp lệ")
    except approvals.ApprovalInvalid as e:
        raise HTTPException(422, str(e))


@app.get("/api/approvals/{request_id}", response_model=ApprovalRequest, dependencies=[Depends(need("/approvals", "view"))])
def get_approval(request_id: int, user_id: str = Depends(current_user)):
    try:
        return approvals.get_request(user_id, request_id)
    except approvals.ApprovalNotFound:
        raise HTTPException(404, APPROVAL_NOT_FOUND)


@app.post("/api/approvals", response_model=ApprovalRequest, status_code=201, dependencies=[Depends(need("/approvals", "create"))])
def create_approval(body: ApprovalCreate, user_id: str = Depends(current_user)):
    try:
        return approvals.create_request(user_id, body)
    except approvals.ApprovalInvalid as e:
        raise HTTPException(422, str(e))


def _act(fn, *args):
    try:
        return fn(*args)
    except approvals.ApprovalNotFound:
        raise HTTPException(404, APPROVAL_NOT_FOUND)
    except approvals.ApprovalConflict as e:
        raise HTTPException(409, str(e))
    except approvals.ApprovalForbidden as e:
        raise HTTPException(403, str(e))


@app.post("/api/approvals/{request_id}/approve", response_model=ApprovalRequest, dependencies=[Depends(need("/approvals", "approve"))])
def approve_approval(request_id: int, body: ApprovalApprove, user_id: str = Depends(current_user)):
    return _act(approvals.approve, user_id, request_id, body.comment)


@app.post("/api/approvals/{request_id}/reject", response_model=ApprovalRequest, dependencies=[Depends(need("/approvals", "approve"))])
def reject_approval(request_id: int, body: ApprovalReject, user_id: str = Depends(current_user)):
    return _act(approvals.reject, user_id, request_id, body.comment)


@app.post("/api/approvals/{request_id}/cancel", response_model=ApprovalRequest)
def cancel_approval(request_id: int, user_id: str = Depends(current_user)):
    return _act(approvals.cancel, user_id, request_id)


# ---------- Hộp thư chung Zalo + Facebook ----------


def _inbox(fn, *args):
    try:
        return fn(*args)
    except inbox.NotFound:
        raise HTTPException(404, "Không tìm thấy hội thoại")
    except inbox.Invalid as e:
        raise HTTPException(422, str(e))
    except inbox.Conflict as e:
        raise HTTPException(409, str(e))
    except inbox.ChannelError as e:
        raise HTTPException(502, str(e))


@app.get("/api/inbox/channels", response_model=list[ChannelInfo], dependencies=[Depends(current_token)])
def inbox_channels():
    return inbox.channels()


@app.get("/api/inbox/conversations", response_model=list[Conversation])
def inbox_conversations(
    channel: Channel | None = None,
    status: InboxStatus | None = None,
    mine: bool = False,
    limit: int = Query(50, ge=1, le=200),
    before_at: datetime | None = None,
    before_id: int | None = None,
    user_id: str = Depends(current_user),
):
    """Phân trang theo mốc: trang sau truyền last_message_at và id của hội thoại cuối trang trước."""
    if (before_at is None) != (before_id is None):
        raise HTTPException(422, "Cần cả before_at và before_id")
    return inbox.list_conversations(user_id, channel, status, mine, limit, (before_at, before_id) if before_at else None)


@app.get("/api/inbox/conversations/{conv_id}", response_model=ConversationDetail)
def inbox_conversation(conv_id: int, user_id: str = Depends(current_user)):
    _inbox(inbox.guard, user_id, "view", conv_id)
    return _inbox(inbox.get_conversation, conv_id)


@app.post("/api/inbox/conversations/{conv_id}/messages", response_model=ConversationDetail, status_code=201)
def inbox_reply(conv_id: int, body: ReplyCreate, user_id: str = Depends(current_user)):
    _inbox(inbox.guard, user_id, "edit", conv_id)
    return _inbox(inbox.reply, user_id, conv_id, body.body)


@app.patch("/api/inbox/conversations/{conv_id}", response_model=ConversationDetail, dependencies=[Depends(current_token)])
def inbox_update(conv_id: int, body: ConversationUpdate, user_id: str = Depends(current_user)):
    _inbox(inbox.guard, user_id, "edit", conv_id)
    return _inbox(inbox.update, user_id, conv_id, body)


@app.post("/api/inbox/drafts/{draft_id}/approve", response_model=ConversationDetail)
def inbox_draft_approve(draft_id: int, body: DraftApprove, user_id: str = Depends(current_user)):
    _inbox(inbox.guard, user_id, "approve", None, draft_id)
    return _inbox(inbox.approve_draft, user_id, draft_id, body.body)


@app.post("/api/inbox/drafts/{draft_id}/reject", response_model=ConversationDetail)
def inbox_draft_reject(draft_id: int, user_id: str = Depends(current_user)):
    _inbox(inbox.guard, user_id, "approve", None, draft_id)
    return _inbox(inbox.reject_draft, user_id, draft_id)


# ---------- Agent: học văn phong (chỉ admin) ----------


def _style(fn, *args):
    try:
        return fn(*args)
    except style.Invalid as e:
        raise HTTPException(422, str(e))
    except llm.LLMError as e:
        raise HTTPException(502, str(e))


@app.get("/api/agent/style", response_model=StyleInfo, dependencies=[Depends(need("/settings/agent"))])
def agent_style():
    return style.info()


@app.post("/api/agent/style/import", response_model=StyleImportResult, dependencies=[Depends(need("/settings/agent", "edit"))])
def agent_style_import(body: StyleImport):
    return _style(style.import_history, body.format, body.content, body.staff_names, body.dry_run)


@app.put("/api/agent/style/guide", response_model=StyleInfo, dependencies=[Depends(need("/settings/agent", "edit"))])
def agent_style_guide(body: StyleGuide):
    style.save_guide(body.style_guide)
    return style.info()


@app.post("/api/agent/style/guide/draft", response_model=StyleGuide, dependencies=[Depends(need("/settings/agent", "edit"))])
def agent_style_guide_draft():
    return StyleGuide(style_guide=_style(style.draft_guide))


@app.delete("/api/agent/style/examples", response_model=StyleInfo, dependencies=[Depends(need("/settings/agent", "edit"))])
def agent_style_clear():
    style.clear_imported()
    return style.info()


@app.post("/api/inbox/simulate", response_model=ConversationDetail, status_code=201, dependencies=[Depends(need("/crm/inbox", "edit"))])
def inbox_simulate(body: SimulateIncoming):
    return _inbox(inbox.simulate, body.channel, body.customer_name, body.body)


# ---------- Zalo cá nhân: số chung công ty qua zalo-bridge ----------


@app.get("/api/zalo-personal", response_model=ZaloPersonalStatus, dependencies=[Depends(need("/settings/agent"))])
def zalo_personal_status():
    with db.pool().connection() as conn:
        return zalo_personal.status(conn)


@app.post("/api/zalo-personal/{cmd}", response_model=ZaloPersonalStatus, dependencies=[Depends(need("/settings/agent", "edit"))])
def zalo_personal_command(cmd: Literal["login", "logout", "sync"], days: int = Query(30, ge=1, le=365)):
    try:
        zalo_personal.command(cmd, days)
    except zalo_personal.BridgeError as e:
        raise HTTPException(502, str(e))
    return zalo_personal_status()


@app.post("/api/bridge/zalo-personal/events")
def zalo_personal_events(body: ZaloEvents, x_bridge_secret: str | None = Header(None)):
    try:
        zalo_personal.check_secret(x_bridge_secret)
    except zalo_personal.Unauthorized:
        raise HTTPException(401, "Sai mã bí mật của zalo-bridge")
    _inbox(inbox.personal_events, body.events)
    return {"ok": True}


# ---------- Phân quyền, tài khoản, tổ chức ----------


def _rbac(fn, *args):
    try:
        return fn(*args)
    except rbac.NotFound:
        raise HTTPException(404, "Không tìm thấy")
    except rbac.Invalid as e:
        raise HTTPException(422, str(e))
    except rbac.Conflict as e:
        raise HTTPException(409, str(e))


@app.get("/api/me/permissions", response_model=MyPermissions)
def my_permissions(user_id: str = Depends(current_user)):
    return rbac.perms(user_id).out()


@app.get("/api/permissions/catalog", dependencies=[Depends(need("/settings/roles"))])
def permission_catalog():
    return rbac.catalog()


@app.get("/api/roles", response_model=list[RoleOut], dependencies=[Depends(need("/settings/roles"))])
def roles_list():
    return rbac.list_roles()


@app.post("/api/roles", response_model=RoleOut, status_code=201)
def roles_create(body: RoleCreate, user_id: str = Depends(need("/settings/roles", "create"))):
    return _rbac(rbac.create_role, user_id, body.id, body.name, body.description)


@app.patch("/api/roles/{role_id}", response_model=RoleOut)
def roles_update(role_id: str, body: RoleUpdate, user_id: str = Depends(need("/settings/roles", "edit"))):
    return _rbac(rbac.update_role, user_id, role_id, body.name, body.description)


@app.delete("/api/roles/{role_id}", status_code=204)
def roles_delete(role_id: str, user_id: str = Depends(need("/settings/roles", "delete"))):
    _rbac(rbac.delete_role, user_id, role_id)
    return Response(status_code=204)


@app.get("/api/roles/{role_id}/permissions", response_model=MatrixOut, dependencies=[Depends(need("/settings/roles"))])
def roles_matrix(role_id: str):
    return _rbac(rbac.get_matrix, role_id)


@app.put("/api/roles/{role_id}/permissions", response_model=MatrixOut)
def roles_matrix_save(role_id: str, body: MatrixIn, user_id: str = Depends(need("/settings/roles", "edit"))):
    return _rbac(rbac.save_matrix, user_id, role_id, body.screens, body.scopes, body.flags)


@app.get("/api/org/branches", response_model=list[BranchOut], dependencies=[Depends(current_token)])
def org_branches():
    return accounts.branches()


@app.get("/api/org/departments", response_model=list[DepartmentOut], dependencies=[Depends(current_token)])
def org_departments():
    return accounts.departments()


@app.post("/api/org/branches", response_model=BranchOut, status_code=201, dependencies=[Depends(need("/settings/branches", "create"))])
def org_branch_create(body: BranchIn):
    return _rbac(accounts.save_branch, None, body)


@app.patch("/api/org/branches/{code}", response_model=BranchOut, dependencies=[Depends(need("/settings/branches", "edit"))])
def org_branch_update(code: str, body: BranchIn):
    return _rbac(accounts.save_branch, code, body)


@app.delete("/api/org/branches/{code}", status_code=204, dependencies=[Depends(need("/settings/branches", "delete"))])
def org_branch_delete(code: str):
    _rbac(accounts.delete_branch, code)
    return Response(status_code=204)


@app.post("/api/org/departments", response_model=DepartmentOut, status_code=201, dependencies=[Depends(need("/settings/departments", "create"))])
def org_department_create(body: DepartmentIn):
    return _rbac(accounts.save_department, None, body)


@app.patch("/api/org/departments/{code}", response_model=DepartmentOut, dependencies=[Depends(need("/settings/departments", "edit"))])
def org_department_update(code: str, body: DepartmentIn):
    return _rbac(accounts.save_department, code, body)


@app.delete("/api/org/departments/{code}", status_code=204, dependencies=[Depends(need("/settings/departments", "delete"))])
def org_department_delete(code: str):
    _rbac(accounts.delete_department, code)
    return Response(status_code=204)


# ---------- Dữ liệu nghiệp vụ các phân hệ (quyền kiểm trong records) ----------


@app.get("/api/records/{collection}")
def records_list(collection: str, user_id: str = Depends(current_user)):
    return _rbac(records.list_records, user_id, collection)


@app.post("/api/records/{collection}", status_code=201)
def records_create(collection: str, body: dict, user_id: str = Depends(current_user)):
    return _rbac(records.create, user_id, collection, body)


@app.patch("/api/records/{collection}/{rid}")
def records_update(collection: str, rid: str, body: dict, user_id: str = Depends(current_user)):
    return _rbac(records.update, user_id, collection, rid, body)


@app.delete("/api/records/{collection}/{rid}", status_code=204)
def records_delete(collection: str, rid: str, user_id: str = Depends(current_user)):
    _rbac(records.delete, user_id, collection, rid)
    return Response(status_code=204)


@app.get("/api/accounts", response_model=list[AccountOut], dependencies=[Depends(need("/settings/users"))])
def accounts_list():
    return accounts.list_accounts()


@app.post("/api/accounts", response_model=AccountOut, status_code=201, dependencies=[Depends(need("/settings/users", "create"))])
def accounts_create(body: AccountCreate):
    return _rbac(accounts.create_account, body)


@app.patch("/api/accounts/{emp_id}", response_model=AccountOut, dependencies=[Depends(need("/settings/users", "edit"))])
def accounts_update(emp_id: str, body: AccountUpdate):
    return _rbac(accounts.update_account, emp_id, body)


@app.delete("/api/accounts/{emp_id}", status_code=204, dependencies=[Depends(need("/settings/users", "delete"))])
def accounts_delete(emp_id: str):
    _rbac(accounts.delete_account, emp_id)
    return Response(status_code=204)


MAX_WEBHOOK_BYTES = 256 * 1024


async def _webhook_body(request: Request) -> bytes:
    raw = await request.body()
    if len(raw) > MAX_WEBHOOK_BYTES:
        raise HTTPException(413, "Dữ liệu quá lớn")
    return raw


def _hook(fn, raw: bytes, signature: str | None):
    try:
        _inbox(fn, raw, signature)
    except (ValueError, TypeError, AttributeError):  # JSON/kiểu dữ liệu sai (đã qua kiểm chữ ký)
        raise HTTPException(400, "Dữ liệu webhook không hợp lệ")
    return {"ok": True}


@app.get("/api/webhooks/facebook")
def facebook_verify(request: Request):
    q = request.query_params
    try:
        challenge = inbox.facebook_verify(q.get("hub.mode"), q.get("hub.verify_token"), q.get("hub.challenge"))
    except inbox.Invalid:
        raise HTTPException(403, "Xác minh webhook không hợp lệ")
    return Response(challenge, media_type="text/plain")


@app.post("/api/webhooks/facebook")
async def facebook_webhook(request: Request):
    raw = await _webhook_body(request)
    return _hook(inbox.facebook_webhook, raw, request.headers.get("x-hub-signature-256"))


@app.post("/api/webhooks/zalo")
async def zalo_webhook(request: Request):
    raw = await _webhook_body(request)
    return _hook(inbox.zalo_webhook, raw, request.headers.get("x-zevent-signature"))
