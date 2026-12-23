from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from threading import Lock, Thread
from uuid import uuid4
from datetime import datetime, timezone, timedelta
from typing import Literal
from backend.auth import register_user
from backend.auth import add_course_member, change_password, create_session, create_user, delete_course_memberships, delete_session, delete_user, ensure_demo_admin, get_learning_statistics, get_learning_trend, get_mastered_knowledge_ids, get_session, is_course_member, list_audit_logs, list_course_members, list_users, login_user, record_learning_event, remove_course_member, reset_password, set_knowledge_mastery, update_course_member_progress, update_user, write_audit_log

from backend.database import check_neo4j_connection, clear_chapter_extraction, count_approved_knowledge_points, course_chapter_exists, course_exists, course_is_published, create_course, create_course_chapter, create_knowledge_point, create_knowledge_relation, delete_course, delete_course_chapter, delete_course_document, delete_knowledge_point, delete_knowledge_relation, get_course_chapters, get_course_chunks, get_course_documents, get_course_graph, get_course_snapshot, get_course_statistics, get_courses, get_chunk_source, get_document_course_id, get_document_record, get_knowledge_point_course_id, get_knowledge_points, get_knowledge_relations, get_relation_course_id, knowledge_point_belongs_to_course, recommend_learning_path, restore_course_snapshot, set_course_published, update_graph_layout, update_course, update_course_chapter, update_knowledge_point, update_knowledge_relation
from backend.documents import delete_saved_document, get_saved_document_path, save_and_extract_document
from backend.ai_extraction import answer_course_question, extract_course_knowledge, summarize_knowledge_detail
from backend.mongo_store import delete_course_data, delete_course_details, delete_knowledge_detail, get_course_version, get_knowledge_detail, list_course_versions, save_course_version, update_knowledge_detail
from backend.report_export import build_xlsx

_extraction_jobs: dict[str, dict] = {}
_extraction_jobs_lock = Lock()

def _run_extraction_job(job_id: str, course_id: str, chapter_id: str | None) -> None:
    def report_progress(completed: int, total: int) -> None:
        with _extraction_jobs_lock:
            job = _extraction_jobs.get(job_id)
            if job and job["status"] == "running":
                job["progress"] = 20 + int(70 * completed / total)

    try:
        before = get_course_statistics(course_id, chapter_id)
        with _extraction_jobs_lock: _extraction_jobs[job_id].update({"status": "running", "progress": 20, "before": before})
        result = extract_course_knowledge(course_id, chapter_id, progress_callback=report_progress)
        with _extraction_jobs_lock:
            if _extraction_jobs.get(job_id, {}).get("status") == "cancelled":
                return
        if result.get("mode") in {"failed", "unavailable"}:
            with _extraction_jobs_lock:
                _extraction_jobs[job_id].update({"status": "failed", "progress": 100, "result": result,
                                                 "error": result.get("warning", "抽取未完成")})
            return
        after = get_course_statistics(course_id, chapter_id)
        difference = {key: int(after.get(key, 0) or 0) - int(before.get(key, 0) or 0) for key in ("knowledge_points", "relations", "candidate_points")}
        with _extraction_jobs_lock: _extraction_jobs[job_id].update({"status": "completed", "progress": 100, "result": result, "after": after, "difference": difference})
    except Exception as exc:
        with _extraction_jobs_lock: _extraction_jobs[job_id].update({"status": "failed", "progress": 100, "error": str(exc)})



@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_demo_admin()
    yield


app = FastAPI(
    title="学有谱 · 学习诊断与个性化补学平台",
    description="A10赛题项目后端接口",
    version="0.1.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def audit_mutating_requests(request, call_next):
    response = await call_next(request)
    if request.method in {"POST", "PUT", "DELETE"} and not request.url.path.startswith("/api/auth/"):
        authorization = request.headers.get("authorization", "")
        token = authorization.removeprefix("Bearer ").strip()
        user = get_session(token)
        if user:
            write_audit_log(
                user["id"],
                f"{request.method} {request.url.path}",
                "http",
                request.url.path,
                {"status_code": response.status_code},
            )
    return response


class KnowledgePointPayload(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: str = Field(default="概念", min_length=1, max_length=50)
    status: str = "candidate"


class BatchReviewPayload(BaseModel):
    knowledge_ids: list[str] = Field(min_length=1, max_length=500)
    status: str = Field(pattern=r"^(candidate|approved|rejected)$")


class QuestionPayload(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    chapter_id: str | None = None


class GraphPositionPayload(BaseModel):
    knowledge_id: str
    x: float
    y: float


class GraphLayoutPayload(BaseModel):
    positions: list[GraphPositionPayload] = Field(default_factory=list)


class RelationPayload(BaseModel):
    source_id: str
    target_id: str
    relation_type: str


class RelationUpdatePayload(BaseModel):
    relation_type: str


class CoursePayload(BaseModel):
    course_id: str = Field(min_length=2, max_length=60, pattern=r"^[a-z0-9-]+$")
    name: str = Field(min_length=1, max_length=100)
    description: str = ""


class LoginPayload(BaseModel):
    username: str
    password: str
    role: Literal["student", "teacher", "admin"] | None = None


class RegistrationPayload(BaseModel):
    model_config = {"extra": "forbid"}
    role: Literal["student", "teacher"]
    identity_number: str = Field(default="", max_length=40, pattern=r"^[A-Za-z0-9_-]*$")
    phone: str = Field(pattern=r"^1[3-9][0-9]{9}$")
    password: str = Field(min_length=8, max_length=128)


class PasswordPayload(BaseModel):
    current_password: str = ""
    new_password: str = Field(min_length=8, max_length=128)


class UserPayload(BaseModel):
    username: str = ""
    password: str = ""
    display_name: str
    role: str
    status: str = "active"


class MasteryPayload(BaseModel):
    mastered: bool


class CourseMemberPayload(BaseModel):
    user_id: int
    course_id: str = Field(min_length=2, max_length=60)


class ChapterPayload(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    order: int = Field(default=0, ge=0, le=10000)


class KnowledgeDetailPayload(BaseModel):
    summary: str = ""
    explanation: str = ""
    key_points: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)


@app.get("/")
def read_root() -> dict[str, str]:
    return {"message": "学有谱后端已启动"}


@app.post("/api/auth/login")
def auth_login(payload: LoginPayload) -> dict:
    return authenticate_login(payload, False)


@app.post("/api/auth/admin/login")
def admin_login(payload: LoginPayload) -> dict:
    return authenticate_login(payload, True)


def authenticate_login(payload: LoginPayload, admin: bool) -> dict:
    user = login_user(payload.username, payload.password)
    if not user or (user["role"] == "admin") != admin or (payload.role and payload.role != user["role"]):
        raise HTTPException(status_code=401, detail="账号、密码错误，账号已禁用或登录入口不匹配")
    token = create_session(user)
    write_audit_log(user["id"], "登录", "user", str(user["id"]))
    return {"user": user, "token": token}


@app.post("/api/auth/register", status_code=201)
def auth_register(payload: RegistrationPayload) -> dict:
    if payload.role == "student" and not payload.identity_number:
        raise HTTPException(400, "请填写学号")
    try:
        return register_user(payload.role, payload.identity_number, payload.phone, payload.password)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except IntegrityError as exc:
        raise HTTPException(409, "学号、教师编号或手机号已被使用，请直接登录或联系管理员") from exc


@app.post("/api/auth/logout")
def auth_logout(authorization: str | None = Header(default=None)) -> dict[str, bool]:
    token = authorization.removeprefix("Bearer ").strip() if authorization else None
    user = get_session(token)
    delete_session(token)
    if user:
        write_audit_log(user["id"], "退出登录", "user", str(user["id"]))
    return {"logged_out": True}


def current_user(authorization: str | None = Header(default=None)) -> dict:
    token = authorization.removeprefix("Bearer ").strip() if authorization else None
    user = get_session(token)
    if not user:
        raise HTTPException(status_code=401, detail="请先登录")
    return user


@app.post("/api/auth/password")
def auth_change_password(payload: PasswordPayload, user: dict = Depends(current_user)) -> dict[str, bool]:
    if not change_password(user["id"], payload.current_password, payload.new_password):
        raise HTTPException(status_code=400, detail="当前密码不正确")
    write_audit_log(user["id"], "修改密码", "user", str(user["id"]))
    return {"updated": True}

def require_roles(*roles: str):
    def checker(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(status_code=403, detail="当前身份无权访问此功能")
        return user
    return checker


def ensure_course_access(course_id: str, user: dict, roles: set[str]) -> None:
    if user["role"] not in roles:
        raise HTTPException(status_code=403, detail="当前身份无权访问此课程")
    if user["role"] != "admin" and not is_course_member(user["id"], course_id):
        raise HTTPException(status_code=403, detail="你不是当前课程成员")
    if user["role"] == "student" and not course_is_published(course_id):
        raise HTTPException(status_code=403, detail="课程尚未发布，请等待教师发布")


@app.get("/api/admin/users")
def admin_users(_: dict = Depends(require_roles("admin"))) -> dict[str, list[dict]]:
    return {"items": list_users()}


@app.get("/api/admin/audit-logs")
def admin_audit_logs(limit: int = 200, _: dict = Depends(require_roles("admin"))) -> dict[str, list[dict]]:
    return {"items": list_audit_logs(limit)}


@app.post("/api/admin/users")
def admin_create_user(payload: UserPayload, _: dict = Depends(require_roles("admin"))) -> dict:
    if payload.role not in {"admin", "teacher", "student"} or not payload.username or not payload.password:
        raise HTTPException(status_code=400, detail="用户信息不完整")
    try:
        return create_user(payload.username, payload.password, payload.display_name, payload.role)
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="用户名已存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.put("/api/admin/users/{user_id}")
def admin_update_user(user_id: int, payload: UserPayload, actor: dict = Depends(require_roles("admin"))) -> dict[str, bool]:
    if payload.role not in {"admin", "teacher", "student"} or payload.status not in {"active", "disabled"}:
        raise HTTPException(status_code=400, detail="身份或状态无效")
    if user_id == actor["id"] and (payload.role != "admin" or payload.status != "active"):
        raise HTTPException(status_code=403, detail="不能禁用或修改当前管理员身份")
    try:
        return {"updated": update_user(user_id, payload.role, payload.status, payload.display_name)}
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@app.put("/api/admin/users/{user_id}/password")
def admin_reset_password(user_id: int, payload: PasswordPayload, _: dict = Depends(require_roles("admin"))) -> dict[str, bool]:
    if not reset_password(user_id, payload.new_password):
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"updated": True}


@app.delete("/api/admin/users/{user_id}")
def admin_delete_user(user_id: int, actor: dict = Depends(require_roles("admin"))) -> dict[str, bool]:
    if user_id == actor["id"]:
        raise HTTPException(status_code=403, detail="不能删除当前管理员账号")
    return {"deleted": delete_user(user_id)}


@app.get("/api/admin/course-members")
def admin_course_members(course_id: str, _: dict = Depends(require_roles("admin"))) -> dict[str, list[dict]]:
    return {"items": list_course_members(course_id)}


@app.post("/api/admin/course-members")
def admin_add_course_member(payload: CourseMemberPayload, _: dict = Depends(require_roles("admin"))) -> dict[str, bool]:
    if not course_exists(payload.course_id):
        raise HTTPException(status_code=404, detail="课程不存在")
    try:
        if not add_course_member(payload.user_id, payload.course_id):
            raise HTTPException(status_code=409, detail="该用户已经是课程成员")
    except Exception as exc:
        raise HTTPException(status_code=400, detail="用户不存在或课程成员信息无效") from exc
    return {"created": True}


@app.delete("/api/admin/course-members/{course_id}/{user_id}")
def admin_remove_course_member(course_id: str, user_id: int, _: dict = Depends(require_roles("admin"))) -> dict[str, bool]:
    return {"deleted": remove_course_member(user_id, course_id)}


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/neo4j")
def neo4j_health_check() -> dict[str, str]:
    result = check_neo4j_connection()
    return {"status": "ok", "neo4j": result}


@app.get("/api/courses/{course_id}/graph")
def read_course_graph(course_id: str, chapter_id: str | None = None, user: dict = Depends(require_roles("admin", "teacher", "student"))) -> dict[str, list[dict]]:
    ensure_course_access(course_id, user, {"admin", "teacher", "student"})
    if chapter_id and not course_chapter_exists(course_id, chapter_id):
        raise HTTPException(status_code=404, detail="章节不存在或不属于当前课程")
    return get_course_graph(course_id, user["role"] == "student", chapter_id)


@app.put("/api/courses/{course_id}/graph/layout")
def save_graph_layout(course_id: str, payload: GraphLayoutPayload, user: dict = Depends(require_roles("admin", "teacher"))) -> dict[str, int]:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    updated = update_graph_layout(course_id, [item.model_dump() for item in payload.positions])
    return {"updated": updated}


@app.get("/api/courses/{course_id}/statistics")
def read_course_statistics(course_id: str, chapter_id: str | None = None, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    if chapter_id and not course_chapter_exists(course_id, chapter_id):
        raise HTTPException(status_code=404, detail="章节不存在或不属于当前课程")
    statistics = get_course_statistics(course_id, chapter_id)
    members = list_course_members(course_id)
    students = [member for member in members if member["role"] == "student"]
    statistics["student_count"] = len(students)
    statistics["average_progress"] = round(sum(float(member["progress"] or 0) for member in students) / len(students), 2) if students else 0
    return statistics


@app.get("/api/courses/{course_id}/progress-details")
def read_course_progress_details(course_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    point_names = {item["knowledge_id"]: item["name"] for item in get_knowledge_points(course_id, True)}
    students = []
    for member in list_course_members(course_id):
        if member["role"] != "student":
            continue
        mastered_ids = get_mastered_knowledge_ids(member["user_id"], course_id)
        students.append({**member, "mastered_count": len(mastered_ids),
                         "mastered_points": [point_names[item] for item in mastered_ids if item in point_names]})
    return {"items": students, "total_points": len(point_names)}


@app.get("/api/courses/{course_id}/chunks")
def read_course_chunks(course_id: str, chapter_id: str | None = None, user: dict = Depends(require_roles("admin", "teacher"))) -> dict[str, list[dict]]:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    if chapter_id and not course_chapter_exists(course_id, chapter_id):
        raise HTTPException(status_code=404, detail="章节不存在或不属于当前课程")
    return {"items": get_course_chunks(course_id, chapter_id)}


@app.get("/api/courses")
def read_courses(user: dict = Depends(require_roles("admin", "teacher", "student"))) -> dict[str, list[dict]]:
    return {"items": get_courses(user["id"], user["role"])}


@app.post("/api/courses")
def add_course(payload: CoursePayload, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    if course_exists(payload.course_id):
        raise HTTPException(status_code=409, detail="课程 ID 已存在，请使用新的课程 ID")
    course = create_course(payload.course_id, payload.name, payload.description)
    if user["role"] == "teacher":
        add_course_member(user["id"], payload.course_id)
    return course


@app.put("/api/courses/{course_id}")
def edit_course(course_id: str, payload: CoursePayload, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    if payload.course_id != course_id:
        raise HTTPException(status_code=400, detail="课程 ID 不允许修改")
    result = update_course(course_id, payload.name, payload.description)
    if not result:
        raise HTTPException(status_code=404, detail="课程不存在")
    return result


@app.put("/api/courses/{course_id}/publish")
def publish_course(course_id: str, payload: dict, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    published = bool(payload.get("published", True))
    result = set_course_published(course_id, published)
    if not result:
        raise HTTPException(status_code=404, detail="课程不存在")
    if published:
        save_course_version(course_id, get_course_snapshot(course_id), user.get("id"))
    return result


@app.get("/api/courses/{course_id}/versions")
def read_course_versions(course_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    return {"items": list_course_versions(course_id)}


@app.post("/api/courses/{course_id}/versions/{version_id}/restore")
def restore_course_version(course_id: str, version_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    version = get_course_version(course_id, version_id)
    if not version:
        raise HTTPException(status_code=404, detail="发布版本不存在")
    save_course_version(course_id, get_course_snapshot(course_id), user.get("id"))
    return restore_course_snapshot(course_id, version["snapshot"])


@app.delete("/api/courses/{course_id}")
def remove_course(course_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict[str, bool]:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    if not course_exists(course_id):
        raise HTTPException(status_code=404, detail="课程不存在")
    try:
        delete_course_data(course_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    saved_files = delete_course(course_id)
    if saved_files is None:
        raise HTTPException(status_code=404, detail="课程不存在")
    for saved_file in saved_files:
        delete_saved_document(saved_file)
    delete_course_memberships(course_id)
    return {"deleted": True}


@app.get("/api/courses/{course_id}/chapters")
def read_course_chapters(course_id: str, user: dict = Depends(require_roles("admin", "teacher", "student"))) -> dict[str, list[dict]]:
    ensure_course_access(course_id, user, {"admin", "teacher", "student"})
    return {"items": get_course_chapters(course_id)}


@app.post("/api/courses/{course_id}/chapters")
def add_course_chapter(course_id: str, payload: ChapterPayload, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    return create_course_chapter(course_id, payload.name, payload.order)


@app.put("/api/courses/{course_id}/chapters/{chapter_id}")
def edit_course_chapter(course_id: str, chapter_id: str, payload: ChapterPayload, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    result = update_course_chapter(course_id, chapter_id, payload.name, payload.order)
    if not result:
        raise HTTPException(status_code=404, detail="章节不存在或不属于当前课程")
    return result


@app.delete("/api/courses/{course_id}/chapters/{chapter_id}")
def remove_course_chapter(course_id: str, chapter_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict[str, bool]:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    if not delete_course_chapter(course_id, chapter_id):
        raise HTTPException(status_code=404, detail="章节不存在或不属于当前课程")
    return {"deleted": True}


@app.get("/api/courses/{course_id}/learning-path")
def learning_path(course_id: str, chapter_id: str | None = None, user: dict = Depends(require_roles("student"))) -> dict:
    ensure_course_access(course_id, user, {"student"})
    if chapter_id and not course_chapter_exists(course_id, chapter_id):
        raise HTTPException(status_code=404, detail="章节不存在或不属于当前课程")
    course_mastered = get_mastered_knowledge_ids(user["id"], course_id)
    visible_ids = {item["knowledge_id"] for item in get_knowledge_points(course_id, True, chapter_id)}
    visible_mastered = [knowledge_id for knowledge_id in course_mastered if knowledge_id in visible_ids]
    return {"items": recommend_learning_path(course_id, course_mastered, chapter_id), "mastered": visible_mastered,
            "course_mastered": course_mastered, "chapter_total": len(visible_ids), "chapter_id": chapter_id}


@app.get("/api/courses/{course_id}/chapter-progress")
def read_chapter_progress(course_id: str, user: dict = Depends(require_roles("student"))) -> dict:
    ensure_course_access(course_id, user, {"student"})
    mastered = set(get_mastered_knowledge_ids(user["id"], course_id))
    items = []
    for chapter in get_course_chapters(course_id):
        points = get_knowledge_points(course_id, True, chapter["chapter_id"])
        mastered_count = sum(1 for point in points if point["knowledge_id"] in mastered)
        items.append({**chapter, "total": len(points), "mastered": mastered_count,
                      "progress": round(mastered_count / len(points) * 100, 2) if points else 0})
    return {"items": items}


@app.put("/api/courses/{course_id}/progress/{knowledge_id}")
def update_learning_progress(course_id: str, knowledge_id: str, payload: MasteryPayload, user: dict = Depends(require_roles("student"))) -> dict:
    ensure_course_access(course_id, user, {"student"})
    if not knowledge_point_belongs_to_course(course_id, knowledge_id):
        raise HTTPException(status_code=404, detail="知识点不属于当前课程")
    visible_points = {item["knowledge_id"] for item in get_knowledge_points(course_id, True)}
    if knowledge_id not in visible_points:
        raise HTTPException(status_code=400, detail="只有已审核知识点可以记录学习进度")
    set_knowledge_mastery(user["id"], course_id, knowledge_id, payload.mastered)
    record_learning_event(user["id"], course_id, "mastery", knowledge_id, {"mastered": payload.mastered})
    mastered = get_mastered_knowledge_ids(user["id"], course_id)
    total = count_approved_knowledge_points(course_id)
    update_course_member_progress(user["id"], course_id, round(len(mastered) / total * 100, 2) if total else 0)
    return {"knowledge_id": knowledge_id, "mastered": payload.mastered, "mastered_ids": mastered}


@app.post("/api/courses/{course_id}/extract-knowledge")
def run_knowledge_extraction(course_id: str, chapter_id: str | None = None, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    if chapter_id and not course_chapter_exists(course_id, chapter_id):
        raise HTTPException(status_code=404, detail="章节不存在或不属于当前课程")
    with _extraction_jobs_lock:
        for existing in _extraction_jobs.values():
            if existing.get("course_id") == course_id and existing.get("chapter_id") == chapter_id and existing.get("status") in {"queued", "running"}:
                return existing
        job_id = f"extract-{uuid4().hex[:12]}"
        _extraction_jobs[job_id] = {"job_id": job_id, "course_id": course_id, "chapter_id": chapter_id, "status": "queued", "progress": 0}
    Thread(target=_run_extraction_job, args=(job_id, course_id, chapter_id), daemon=True).start()
    return _extraction_jobs[job_id]


@app.get("/api/extraction-jobs/{job_id}")
def read_extraction_job(job_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    with _extraction_jobs_lock:
        job = dict(_extraction_jobs.get(job_id) or {})
    if not job:
        raise HTTPException(status_code=404, detail="抽取任务不存在")
    ensure_course_access(job["course_id"], user, {"admin", "teacher"})
    return job


@app.delete("/api/extraction-jobs/{job_id}")
def cancel_extraction_job(job_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    with _extraction_jobs_lock:
        job = _extraction_jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="抽取任务不存在")
        snapshot = dict(job)
    ensure_course_access(snapshot["course_id"], user, {"admin", "teacher"})
    with _extraction_jobs_lock:
        job = _extraction_jobs.get(job_id)
        if job.get("status") not in {"queued", "running"}:
            return dict(job)
        job["status"] = "cancelled"
        job["progress"] = job.get("progress", 0)
        return dict(job)


@app.get("/api/courses/{course_id}/knowledge-points")
def read_knowledge_points(course_id: str, chapter_id: str | None = None, user: dict = Depends(require_roles("admin", "teacher", "student"))) -> dict[str, list[dict]]:
    ensure_course_access(course_id, user, {"admin", "teacher", "student"})
    if chapter_id and not course_chapter_exists(course_id, chapter_id):
        raise HTTPException(status_code=404, detail="章节不存在")
    return {"items": get_knowledge_points(course_id, user["role"] == "student", chapter_id)}


@app.get("/api/knowledge-points/{knowledge_id}/detail")
def read_knowledge_point_detail(knowledge_id: str, user: dict = Depends(require_roles("admin", "teacher", "student"))) -> dict:
    owner_course_id = get_knowledge_point_course_id(knowledge_id)
    if not owner_course_id:
        raise HTTPException(status_code=404, detail="知识点不存在")
    ensure_course_access(owner_course_id, user, {"admin", "teacher", "student"})
    if user["role"] == "student":
        visible_points = {item["knowledge_id"] for item in get_knowledge_points(owner_course_id, True)}
        if knowledge_id not in visible_points:
            raise HTTPException(status_code=404, detail="知识点不存在")
    if user["role"] == "student":
        record_learning_event(user["id"], owner_course_id, "view_knowledge", knowledge_id)
    detail = get_knowledge_detail(owner_course_id, knowledge_id)
    if detail is None:
        return {
            "knowledge_id": knowledge_id,
            "summary": "该知识点暂时没有详细内容，请教师重新执行知识抽取。",
            "explanation": "",
            "key_points": [],
            "examples": [],
            "source_chunks": [],
            "storage": "neo4j-only",
        }
    detail["storage"] = "mongodb"
    return detail


@app.put("/api/knowledge-points/{knowledge_id}/detail")
def edit_knowledge_point_detail(knowledge_id: str, payload: KnowledgeDetailPayload, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    owner_course_id = get_knowledge_point_course_id(knowledge_id)
    if not owner_course_id:
        raise HTTPException(status_code=404, detail="知识点不存在")
    ensure_course_access(owner_course_id, user, {"admin", "teacher"})
    existing = get_knowledge_detail(owner_course_id, knowledge_id) or {}
    detail = {
        **existing,
        "summary": payload.summary.strip(),
        "explanation": payload.explanation.strip(),
        "key_points": [item.strip() for item in payload.key_points if item.strip()],
        "examples": [item.strip() for item in payload.examples if item.strip()],
    }
    if not update_knowledge_detail(owner_course_id, knowledge_id, detail):
        raise HTTPException(status_code=503, detail="详细内容保存失败，请检查 MongoDB")
    detail["knowledge_id"] = knowledge_id
    detail["storage"] = "mongodb"
    return detail


@app.post("/api/knowledge-points/{knowledge_id}/detail/summarize")
def summarize_knowledge_point_detail(knowledge_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    owner_course_id = get_knowledge_point_course_id(knowledge_id)
    if not owner_course_id:
        raise HTTPException(status_code=404, detail="知识点不存在")
    ensure_course_access(owner_course_id, user, {"admin", "teacher"})
    try:
        return summarize_knowledge_detail(owner_course_id, knowledge_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/courses/{course_id}/knowledge-points")
def add_knowledge_point(course_id: str, payload: KnowledgePointPayload, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    return create_knowledge_point(course_id, payload.name, payload.type)


@app.put("/api/knowledge-points/{knowledge_id}")
def edit_knowledge_point(knowledge_id: str, payload: KnowledgePointPayload, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    owner_course_id = get_knowledge_point_course_id(knowledge_id)
    if not owner_course_id:
        raise HTTPException(status_code=404, detail="知识点不存在")
    ensure_course_access(owner_course_id, user, {"admin", "teacher"})
    if payload.status not in {"candidate", "approved", "rejected"}:
        raise HTTPException(status_code=400, detail="无效的审核状态")
    result = update_knowledge_point(knowledge_id, payload.name, payload.type, payload.status)
    if not result:
        raise HTTPException(status_code=404, detail="知识点不存在")
    return result


@app.put("/api/courses/{course_id}/knowledge-points/batch-review")
def batch_review_knowledge_points(course_id: str, payload: BatchReviewPayload, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    changed = 0
    for knowledge_id in dict.fromkeys(payload.knowledge_ids):
        if knowledge_point_belongs_to_course(course_id, knowledge_id):
            if update_knowledge_point(knowledge_id, None, None, payload.status):
                changed += 1
    return {"updated": changed, "status": payload.status}


@app.delete("/api/knowledge-points/{knowledge_id}")
def remove_knowledge_point(knowledge_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict[str, bool]:
    owner_course_id = get_knowledge_point_course_id(knowledge_id)
    if not owner_course_id:
        raise HTTPException(status_code=404, detail="知识点不存在")
    ensure_course_access(owner_course_id, user, {"admin", "teacher"})
    if not delete_knowledge_point(knowledge_id):
        raise HTTPException(status_code=404, detail="知识点不存在")
    delete_knowledge_detail(owner_course_id, knowledge_id)
    return {"deleted": True}


@app.post("/api/courses/{course_id}/ask")
def ask_question(course_id: str, payload: QuestionPayload, user: dict = Depends(require_roles("student", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"student", "teacher"})
    try:
        if payload.chapter_id and not course_chapter_exists(course_id, payload.chapter_id):
            raise HTTPException(status_code=404, detail="章节不存在或不属于当前课程")
        result = answer_course_question(course_id, payload.question, payload.chapter_id)
        if user["role"] == "student":
            record_learning_event(user["id"], course_id, "ask_question", metadata={"chapter_id": payload.chapter_id})
        return result
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/courses/{course_id}/learning-statistics")
def read_learning_statistics(course_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    return {"items": get_learning_statistics(course_id), "trend": get_learning_trend(course_id)}


@app.get("/api/courses/{course_id}/report")
def read_course_report(course_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    return {
        "course_id": course_id,
        "statistics": get_course_statistics(course_id),
        "learning_statistics": get_learning_statistics(course_id),
        "learning_trend": get_learning_trend(course_id),
        "chapters": get_course_chapters(course_id),
        "knowledge_points": get_knowledge_points(course_id, False),
        "relations": get_knowledge_relations(course_id, False),
    }


@app.get("/api/courses/{course_id}/report.xlsx")
def download_course_report_xlsx(course_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> Response:
    report = read_course_report(course_id, user)
    statistics = report["statistics"]
    rows = [
        ["课程ID", course_id],
        ["知识点数量", statistics.get("knowledge_points", 0)],
        ["已通过知识点", statistics.get("approved_points", 0)],
        ["待审核知识点", statistics.get("candidate_points", 0)],
        ["关系数量", statistics.get("relations", 0)],
    ]
    rows.extend([student.get("display_name", ""), f"查看{student.get('viewed_points', 0)}个知识点，提问{student.get('question_count', 0)}次，活动{student.get('event_count', 0)}次"] for student in report["learning_statistics"])
    return Response(
        build_xlsx(rows),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="course-report.xlsx"'},
    )


@app.get("/api/courses/{course_id}/relations")
def read_relations(course_id: str, chapter_id: str | None = None, user: dict = Depends(require_roles("admin", "teacher", "student"))) -> dict[str, list[dict]]:
    ensure_course_access(course_id, user, {"admin", "teacher", "student"})
    if chapter_id and not course_chapter_exists(course_id, chapter_id):
        raise HTTPException(status_code=404, detail="章节不存在或不属于当前课程")
    return {"items": get_knowledge_relations(course_id, user["role"] == "student", chapter_id)}


@app.post("/api/courses/{course_id}/relations")
def add_relation(course_id: str, payload: RelationPayload, user: dict = Depends(require_roles("admin", "teacher"))) -> dict[str, bool]:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    created = create_knowledge_relation(course_id, payload.source_id, payload.target_id, payload.relation_type)
    if not created:
        raise HTTPException(status_code=400, detail="关系类型无效，或起点/终点不属于当前课程")
    return {"created": True}


@app.delete("/api/relations/{relation_id}")
def remove_relation(relation_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict[str, bool]:
    owner_course_id = get_relation_course_id(relation_id)
    if not owner_course_id:
        raise HTTPException(status_code=404, detail="关系不存在")
    ensure_course_access(owner_course_id, user, {"admin", "teacher"})
    return {"deleted": delete_knowledge_relation(relation_id, owner_course_id)}


@app.put("/api/relations/{relation_id}")
def edit_relation(relation_id: str, payload: RelationUpdatePayload, user: dict = Depends(require_roles("admin", "teacher"))) -> dict[str, bool]:
    owner_course_id = get_relation_course_id(relation_id)
    if not owner_course_id:
        raise HTTPException(status_code=404, detail="关系不存在")
    ensure_course_access(owner_course_id, user, {"admin", "teacher"})
    if not update_knowledge_relation(relation_id, owner_course_id, payload.relation_type):
        raise HTTPException(status_code=400, detail="关系类型无效或关系不属于当前课程")
    return {"updated": True}


@app.post("/api/documents/upload")
async def upload_document(course_id: str = "course-ai-intro", chapter_id: str | None = None, file: UploadFile = File(...), user: dict = Depends(require_roles("admin", "teacher"))) -> dict[str, int | str]:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    if chapter_id and not course_chapter_exists(course_id, chapter_id):
        raise HTTPException(status_code=404, detail="章节不存在或不属于当前课程")
    try:
        return await save_and_extract_document(file, course_id, chapter_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/courses/{course_id}/documents")
def read_course_documents(course_id: str, chapter_id: str | None = None, user: dict = Depends(require_roles("admin", "teacher"))) -> dict[str, list[dict]]:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    if chapter_id and not course_chapter_exists(course_id, chapter_id):
        raise HTTPException(status_code=404, detail="章节不存在或不属于当前课程")
    return {"items": get_course_documents(course_id, chapter_id)}


@app.get("/api/chunks/{chunk_id}/source")
def read_chunk_source(chunk_id: str, user: dict = Depends(require_roles("student", "teacher", "admin"))) -> dict:
    source = get_chunk_source(chunk_id)
    if not source:
        raise HTTPException(status_code=404, detail="来源片段不存在")
    ensure_course_access(source["course_id"], user, {"student", "teacher", "admin"})
    source.pop("saved_as", None)
    return source


@app.get("/api/documents/{document_id}/file")
def read_document_file(document_id: str, user: dict = Depends(require_roles("student", "teacher", "admin"))):
    document = get_document_record(document_id)
    if not document:
        raise HTTPException(status_code=404, detail="资料不存在")
    ensure_course_access(document["course_id"], user, {"student", "teacher", "admin"})
    path = get_saved_document_path(document.get("saved_as"))
    if not path:
        raise HTTPException(status_code=404, detail="原始资料文件不存在")
    return FileResponse(path, filename=document["title"], media_type="application/octet-stream")


@app.delete("/api/courses/{course_id}/chapters/{chapter_id}/extraction")
def remove_chapter_extraction(course_id: str, chapter_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    ensure_course_access(course_id, user, {"admin", "teacher"})
    if not course_chapter_exists(course_id, chapter_id):
        raise HTTPException(status_code=404, detail="章节不存在或不属于当前课程")
    return clear_chapter_extraction(course_id, chapter_id)


@app.delete("/api/documents/{document_id}")
def remove_document(document_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict[str, bool]:
    owner_course_id = get_document_course_id(document_id)
    if not owner_course_id:
        raise HTTPException(status_code=404, detail="资料不存在")
    ensure_course_access(owner_course_id, user, {"admin", "teacher"})
    document = delete_course_document(document_id, owner_course_id)
    if not document:
        raise HTTPException(status_code=404, detail="资料不存在")
    delete_saved_document(document.get("saved_as"))
    return {"deleted": True}



# Diagnostics never change self-reported mastery automatically.
class DiagnosticQuestionPayload(BaseModel):
    purpose: str = Field(default="practice", pattern="^(practice|pre|post)$")
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    knowledge_id: str = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=1, max_length=2000)
    options: list[str] = Field(min_length=2, max_length=6)
    correct_index: int = Field(ge=0, le=5)
    explanation: str = Field(min_length=1, max_length=3000)


class DiagnosticAnswerPayload(BaseModel):
    selected_index: int = Field(ge=0, le=5)


class ImportQuestionPayload(DiagnosticQuestionPayload):
    explanation: str = Field(default="", max_length=3000)
    source_filename: str = Field(default="", max_length=200)
    source_pages: list[int] = Field(default_factory=list, max_length=100)
    source_excerpt: str = Field(default="", max_length=6000)


class QuestionBatchPayload(BaseModel):
    items: list[ImportQuestionPayload] = Field(min_length=1, max_length=200)


@app.post("/api/courses/{course_id}/diagnostics/preview")
async def preview_diagnostic_questions(course_id: str, file: UploadFile = File(...), user: dict = Depends(require_roles("teacher", "admin"))) -> dict:
    from starlette.concurrency import run_in_threadpool
    from backend.question_import import read_question_file, parse_questions, normalize_prompt
    from backend.diagnostics import collection
    ensure_course_access(course_id, user, {"teacher", "admin"})
    try:
        content = await file.read(20 * 1024 * 1024 + 1)
        pages, warnings = await run_in_threadpool(read_question_file, file.filename or '', content)
        points = get_knowledge_points(course_id, True)
        rows = await run_in_threadpool(parse_questions, pages, points)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, "文件无法解析，请检查文件是否损坏或改用PDF/TXT") from exc
    finally:
        await file.close()
    if not rows:
        raise HTTPException(400, "未识别到单选题，请使用“1.题干、A.选项、B.选项、答案：A”的格式")
    existing = {normalize_prompt(q['prompt']) for q in collection('diagnostic_questions').find({'course_id': course_id}, {'prompt': 1})}
    seen = set(existing)
    for row in rows:
        key = normalize_prompt(row['prompt'])
        row['duplicate'] = key in seen
        if row['duplicate']:
            row['warnings'].append('疑似重复题，默认不选中')
        seen.add(key)
    return {"items": rows, "warnings": warnings, "filename": (file.filename or '')[:200]}


@app.post("/api/courses/{course_id}/diagnostics/import")
def import_diagnostic_questions(course_id: str, payload: QuestionBatchPayload, user: dict = Depends(require_roles("teacher", "admin"))) -> dict:
    import hashlib
    from backend.diagnostics import collection
    from backend.question_import import normalize_prompt
    ensure_course_access(course_id, user, {"teacher", "admin"})
    points = {p['knowledge_id']: p for p in get_knowledge_points(course_id, True)}
    # Validate the entire selection before making the first write.
    prepared = []
    for index, item in enumerate(payload.items, 1):
        options = [o.strip() for o in item.options]
        if (item.knowledge_id not in points or not item.prompt.strip() or any(not o for o in options)
                or len(set(options)) != len(options) or item.correct_index >= len(options)
                or any(page < 1 or page > 100 for page in item.source_pages)):
            raise HTTPException(400, f"第{index}道所选题目的知识点、题干、选项或答案无效，请核对")
        row = {**item.model_dump(), 'prompt': item.prompt.strip(), 'options': options,
               'explanation': item.explanation.strip() or '原文件未提供解析。',
               'course_id': course_id, 'knowledge_name': points[item.knowledge_id]['name'],
               'created_by': user['id'], 'created_at': datetime.now(timezone.utc)}
        prepared.append(row)
    store = collection('diagnostic_questions')
    seen = {normalize_prompt(q['prompt']) for q in store.find({'course_id': course_id}, {'prompt': 1})}
    imported = skipped = 0
    try:
        for row in prepared:
            key = normalize_prompt(row['prompt'])
            if key in seen:
                skipped += 1
                continue
            digest = hashlib.sha256(f'{course_id}\0{key}'.encode()).hexdigest()
            row['question_id'] = 'import-' + digest
            result = store.update_one({'_id': 'question-import-' + digest}, {'$setOnInsert': row}, upsert=True)
            if result.upserted_id is not None:
                imported += 1
            else:
                skipped += 1
            seen.add(key)
    except Exception as exc:
        raise HTTPException(503, "保存中断，部分题目可能已导入；请重试，已导入的题目会跳过") from exc
    return {'imported': imported, 'skipped': skipped}


@app.get("/api/courses/{course_id}/diagnostics")
def read_diagnostics(course_id: str, user: dict = Depends(require_roles("admin", "teacher", "student"))) -> dict:
    from backend.diagnostics import collection, public_question
    ensure_course_access(course_id, user, {"admin", "teacher", "student"})
    approved = {p["knowledge_id"] for p in get_knowledge_points(course_id, True)}
    questions = collection("diagnostic_questions").find({"course_id": course_id}).sort("created_at", 1)
    return {"items": [public_question(q, user["role"] != "student") for q in questions
                      if user["role"] != "student" or (q["knowledge_id"] in approved and q.get("purpose", "practice") == "practice")]}


@app.post("/api/courses/{course_id}/diagnostics")
def create_diagnostic(course_id: str, payload: DiagnosticQuestionPayload, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    from backend.diagnostics import collection, public_question
    ensure_course_access(course_id, user, {"admin", "teacher"})
    points = {p["knowledge_id"]: p for p in get_knowledge_points(course_id, True)}
    if payload.knowledge_id not in points:
        raise HTTPException(400, "请选择当前课程中已审核的知识点")
    options = [option.strip() for option in payload.options]
    if not payload.prompt.strip() or not payload.explanation.strip() or any(not o for o in options) or len(set(options)) != len(options) or payload.correct_index >= len(options):
        raise HTTPException(400, "题干、解析和选项不能为空，选项不能重复，正确答案必须在选项范围内")
    question = {**payload.model_dump(), "options": options, "question_id": str(uuid4()), "course_id": course_id,
                "knowledge_name": points[payload.knowledge_id]["name"], "created_by": user["id"], "created_at": datetime.now(timezone.utc)}
    collection("diagnostic_questions").insert_one(question)
    return public_question(question, True)


@app.delete("/api/courses/{course_id}/diagnostics/{question_id}")
def delete_diagnostic(course_id: str, question_id: str, user: dict = Depends(require_roles("admin", "teacher"))) -> dict:
    from backend.diagnostics import collection
    ensure_course_access(course_id, user, {"admin", "teacher"})
    result = collection("diagnostic_questions").delete_one({"course_id": course_id, "question_id": question_id})
    if not result.deleted_count:
        raise HTTPException(404, "题目不存在")
    return {"deleted": True}


@app.post("/api/courses/{course_id}/diagnostics/{question_id}/answer")
def answer_diagnostic(course_id: str, question_id: str, payload: DiagnosticAnswerPayload, user: dict = Depends(require_roles("student"))) -> dict:
    from backend.diagnostics import collection, grade
    from datetime import datetime, timezone, timedelta
    ensure_course_access(course_id, user, {"student"})
    question = collection("diagnostic_questions").find_one({"course_id": course_id, "question_id": question_id})
    approved = {p["knowledge_id"] for p in get_knowledge_points(course_id, True)}
    if not question or question["knowledge_id"] not in approved or question.get("purpose", "practice") != "practice":
        raise HTTPException(404, "题目不存在或关联知识点尚未审核")
    result = grade(question, payload.selected_index)
    collection("diagnostic_attempts").insert_one({**result, "course_id": course_id, "user_id": user["id"],
        "prompt": question["prompt"], "options": question["options"], "created_at": datetime.now(timezone.utc)})
    return result


@app.get("/api/courses/{course_id}/diagnostic-results")
def diagnostic_results(course_id: str, user: dict = Depends(require_roles("student", "teacher", "admin"))) -> dict:
    from backend.diagnostics import collection
    ensure_course_access(course_id, user, {"student", "teacher", "admin"})
    query = {"course_id": course_id}
    if user["role"] == "student":
        query["user_id"] = user["id"]
    rows = list(collection("diagnostic_attempts").find(query, {"_id": 0}).sort("created_at", -1).limit(200))
    for row in rows:
        row["created_at"] = row["created_at"].isoformat()
    return {"items": rows}


@app.get("/api/courses/{course_id}/diagnostic-insights")
def diagnostic_insights(course_id: str, user: dict = Depends(require_roles("student"))) -> dict:
    from backend.diagnostics import collection, diagnose
    ensure_course_access(course_id, user, {"student"})
    attempts = list(collection("diagnostic_attempts").find({"course_id": course_id, "user_id": user["id"]}).sort([("created_at", -1), ("_id", -1)]))
    from backend.diagnostics import current_evidence
    assessment = collection("learning_assessments").find_one({"course_id": course_id, "user_id": user["id"]})
    attempts = current_evidence(attempts, assessment)
    return diagnose(get_knowledge_points(course_id, True), get_knowledge_relations(course_id, True), attempts)


def assessment_summary(row):
    return {"pre": row.get("pre"), "post": row.get("post"),
            "gain": round(row["post"]["score"] - row["pre"]["score"], 1) if row.get("post") else None}


@app.get("/api/courses/{course_id}/assessment-export")
def export_assessments(course_id: str, user: dict = Depends(require_roles("teacher", "admin"))):
    from backend.diagnostics import collection
    import csv
    import hashlib
    import io
    import json
    ensure_course_access(course_id, user, {"teacher", "admin"})
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["匿名序号（仅本次导出）", "题卷指纹", "前测分数", "后测分数", "变化（百分点）", "前测开始至提交秒数", "前测提交至后测提交秒数"])
    for index, row in enumerate(collection("learning_assessments").find({"course_id": course_id}), 1):
        # Fingerprint includes the frozen question content, not just mutable bank IDs.
        fingerprint = hashlib.sha256(json.dumps(row["forms"], sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]
        summary = assessment_summary(row)
        writer.writerow([index, fingerprint, (row.get("pre") or {}).get("score", ""),
                         (row.get("post") or {}).get("score", ""), summary["gain"] if summary["gain"] is not None else "",
                         (row.get("pre") or {}).get("elapsed_seconds", ""), (row.get("post") or {}).get("elapsed_seconds", "")])
    return Response(content="\ufeff" + stream.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="assessment-results.csv"'})


@app.get("/api/courses/{course_id}/assessment")
def read_assessment(course_id: str, user: dict = Depends(require_roles("student", "teacher", "admin"))) -> dict:
    from backend.diagnostics import collection
    ensure_course_access(course_id, user, {"student", "teacher", "admin"})
    query = {"course_id": course_id}
    if user["role"] == "student":
        query["user_id"] = user["id"]
    rows = list(collection("learning_assessments").find(query))
    if user["role"] != "student":
        # Aggregates only: paired scores describe change, not causal effectiveness.
        paired = [assessment_summary(r) for r in rows if r.get("post")]
        return {"started": len(rows), "paired": len(paired),
                "average_gain": round(sum(r["gain"] for r in paired) / len(paired), 1) if paired else None}
    if not rows:
        return {"stage": "not_started"}
    row = rows[0]
    stage = "complete" if row.get("post") else ("post" if row.get("pre") else "pre")
    from backend.diagnostics import public_question
    return {"stage": stage, **assessment_summary(row),
            "questions": [public_question(q) for q in row["forms"][stage]] if stage != "complete" else []}


@app.post("/api/courses/{course_id}/assessment/start")
def start_assessment(course_id: str, user: dict = Depends(require_roles("student"))) -> dict:
    from backend.diagnostics import collection, matched_forms
    ensure_course_access(course_id, user, {"student"})
    store = collection("learning_assessments")
    identity = {"course_id": course_id, "user_id": user["id"]}
    if not store.find_one(identity):
        approved = {p["knowledge_id"] for p in get_knowledge_points(course_id, True)}
        questions = [q for q in collection("diagnostic_questions").find({"course_id": course_id}).sort("question_id", 1) if q["knowledge_id"] in approved]
        forms = matched_forms(questions)
        for form in forms.values():
            for question in form:
                question.pop("_id", None)
        # Unique Mongo _id and setOnInsert make concurrent starts idempotent.
        import json
        key = json.dumps([course_id, user["id"]], ensure_ascii=False)
        store.update_one({"_id": key}, {"$setOnInsert": {**identity, "forms": forms, "started_at": datetime.now(timezone.utc)}}, upsert=True)
    return read_assessment(course_id, user)


class AssessmentAnswersPayload(BaseModel):
    stage: str = Field(pattern="^(pre|post)$")
    answers: dict[str, int] = Field(max_length=500)


@app.post("/api/courses/{course_id}/assessment/submit")
def submit_assessment(course_id: str, payload: AssessmentAnswersPayload, user: dict = Depends(require_roles("student"))) -> dict:
    from backend.diagnostics import collection, grade
    ensure_course_access(course_id, user, {"student"})
    store = collection("learning_assessments")
    row = store.find_one({"course_id": course_id, "user_id": user["id"]})
    if not row or row.get(payload.stage) or (payload.stage == "post" and not row.get("pre")):
        raise HTTPException(409, "请按前测、补学、后测的顺序操作，每阶段只能提交一次")
    questions = row["forms"][payload.stage]
    if set(payload.answers) != {q["question_id"] for q in questions}:
        raise HTTPException(400, "请完成本次测验全部题目")
    results = [grade(q, payload.answers[q["question_id"]]) for q in questions]
    score = round(100 * sum(r["correct"] for r in results) / len(results), 1)
    now = datetime.now(timezone.utc)
    start = row["started_at"] if payload.stage == "pre" else row["pre"]["submitted_at"]
    result = {"score": score, "total": len(results), "correct": sum(r["correct"] for r in results),
              "submitted_at": now, "elapsed_seconds": max(0, int((now - start.replace(tzinfo=timezone.utc)).total_seconds()))}
    updated = store.update_one({"_id": row["_id"], payload.stage: {"$exists": False}},
                               {"$set": {payload.stage: result, payload.stage + "_answers": payload.answers}})
    if not updated.modified_count:
        raise HTTPException(409, "该阶段已提交，请刷新查看结果")
    return read_assessment(course_id, user)


@app.get("/api/courses/{course_id}/submission-review")
def course_submission_review(course_id: str, user: dict = Depends(require_roles("teacher", "admin"))) -> dict:
    from backend.diagnostics import collection, matched_forms
    from backend.submission_review import graph_quality, classroom_summary
    ensure_course_access(course_id, user, {"teacher", "admin"})
    if not course_exists(course_id):
        raise HTTPException(404, "课程不存在")
    points = get_knowledge_points(course_id, False)
    approved = [p for p in points if p.get("status") == "approved"]
    approved_ids = {p["knowledge_id"] for p in approved}
    members = list_course_members(course_id)
    student_ids = [m["user_id"] for m in members if m["role"] == "student" and m.get("status", "active") == "active"]
    query = {"course_id": course_id, "user_id": {"$in": student_ids}}
    practice = list(collection("diagnostic_attempts").find(query).sort([("created_at", -1), ("_id", -1)]))
    assessments = list(collection("learning_assessments").find(query))
    questions = [q for q in collection("diagnostic_questions").find({"course_id": course_id}) if q["knowledge_id"] in approved_ids]
    try:
        forms = matched_forms(questions)
        readiness = {"ready": True, "message": f"可开始新测验，每份{len(forms['pre'])}题；实际难度仍需教师复核"}
    except HTTPException as exc:
        readiness = {"ready": False, "message": str(exc.detail)}
    return {"quality": graph_quality(points, get_knowledge_relations(course_id, False)),
            "classroom": classroom_summary(approved, members, practice, assessments), "assessment_readiness": readiness}


@app.get("/api/courses/{course_id}/submission-report")
def download_submission_report(course_id: str, user: dict = Depends(require_roles("teacher", "admin"))):
    from backend.submission_review import review_html
    review = course_submission_review(course_id, user)
    content = review_html(course_id, review, datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S UTC+8"))
    return Response(content=content, media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="xueyoupu-submission-report.html"'})
