from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from threading import Lock, Thread
from uuid import uuid4
from backend.auth import add_course_member, change_password, create_session, create_user, delete_course_memberships, delete_session, delete_user, ensure_default_admin, get_learning_statistics, get_learning_trend, get_mastered_knowledge_ids, get_session, is_course_member, list_audit_logs, list_course_members, list_users, login_user, record_learning_event, remove_course_member, reset_password, set_knowledge_mastery, update_course_member_progress, update_user, write_audit_log

from backend.database import check_neo4j_connection, clear_chapter_extraction, count_approved_knowledge_points, course_chapter_exists, course_exists, course_is_published, create_course, create_course_chapter, create_knowledge_point, create_knowledge_relation, delete_course, delete_course_chapter, delete_course_document, delete_knowledge_point, delete_knowledge_relation, get_course_chapters, get_course_chunks, get_course_documents, get_course_graph, get_course_snapshot, get_course_statistics, get_courses, get_chunk_source, get_document_course_id, get_document_record, get_knowledge_point_course_id, get_knowledge_points, get_knowledge_relations, get_relation_course_id, knowledge_point_belongs_to_course, recommend_learning_path, restore_course_snapshot, set_course_published, update_graph_layout, update_course, update_course_chapter, update_knowledge_point, update_knowledge_relation
from backend.documents import delete_saved_document, get_saved_document_path, save_and_extract_document
from backend.ai_extraction import answer_course_question, extract_course_knowledge, summarize_knowledge_detail
from backend.mongo_store import delete_course_details, delete_knowledge_detail, get_course_version, get_knowledge_detail, list_course_versions, save_course_version, update_knowledge_detail

_extraction_jobs: dict[str, dict] = {}
_extraction_jobs_lock = Lock()

def _run_extraction_job(job_id: str, course_id: str, chapter_id: str | None) -> None:
    try:
        before = get_course_statistics(course_id, chapter_id)
        with _extraction_jobs_lock: _extraction_jobs[job_id].update({"status": "running", "progress": 20, "before": before})
        result = extract_course_knowledge(course_id, chapter_id)
        with _extraction_jobs_lock:
            if _extraction_jobs.get(job_id, {}).get("status") == "cancelled":
                return
        after = get_course_statistics(course_id, chapter_id)
        difference = {key: int(after.get(key, 0) or 0) - int(before.get(key, 0) or 0) for key in ("knowledge_points", "relations", "candidate_points")}
        with _extraction_jobs_lock: _extraction_jobs[job_id].update({"status": "completed", "progress": 100, "result": result, "after": after, "difference": difference})
    except Exception as exc:
        with _extraction_jobs_lock: _extraction_jobs[job_id].update({"status": "failed", "progress": 100, "error": str(exc)})



app = FastAPI(
    title="课程知识图谱智能学习导航系统",
    description="A10赛题项目后端接口",
    version="0.1.0",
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


@app.on_event("startup")
def initialize_mysql() -> None:
    ensure_default_admin()


@app.get("/")
def read_root() -> dict[str, str]:
    return {"message": "课程知识图谱系统后端已启动"}


@app.post("/api/auth/login")
def auth_login(payload: LoginPayload) -> dict:
    user = login_user(payload.username, payload.password)
    if not user:
        raise HTTPException(status_code=401, detail="账号、密码错误或账号已禁用")
    token = create_session(user)
    write_audit_log(user["id"], "登录", "user", str(user["id"]))
    return {"user": user, "token": token}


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


@app.put("/api/admin/users/{user_id}")
def admin_update_user(user_id: int, payload: UserPayload, _: dict = Depends(require_roles("admin"))) -> dict[str, bool]:
    if payload.role not in {"admin", "teacher", "student"} or payload.status not in {"active", "disabled"}:
        raise HTTPException(status_code=400, detail="身份或状态无效")
    return {"updated": update_user(user_id, payload.role, payload.status, payload.display_name)}


@app.put("/api/admin/users/{user_id}/password")
def admin_reset_password(user_id: int, payload: PasswordPayload, _: dict = Depends(require_roles("admin"))) -> dict[str, bool]:
    if not reset_password(user_id, payload.new_password):
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"updated": True}


@app.delete("/api/admin/users/{user_id}")
def admin_delete_user(user_id: int, _: dict = Depends(require_roles("admin"))) -> dict[str, bool]:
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
    saved_files = delete_course(course_id)
    if saved_files is None:
        raise HTTPException(status_code=404, detail="课程不存在")
    for saved_file in saved_files:
        delete_saved_document(saved_file)
    delete_course_details(course_id)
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
        if knowledge_point_belongs_to_course(knowledge_id, course_id):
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

