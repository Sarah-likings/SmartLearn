import hashlib
import hmac
import json
import secrets
import time
from typing import Dict
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from backend.config import get_settings

_sessions: Dict[str, tuple[dict, float]] = {}
SESSION_TTL_SECONDS = 8 * 60 * 60


@lru_cache
def get_engine():
    settings = get_settings()
    if settings.mysql_password:
        database_url = URL.create(
            "mysql+pymysql",
            username=settings.mysql_user,
            password=settings.mysql_password,
            host=settings.mysql_host,
            port=settings.mysql_port,
            database=settings.mysql_database,
        )
    else:
        database_url = settings.mysql_url
    return create_engine(database_url, pool_pre_ping=True)


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
    return f"pbkdf2_sha256$120000${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt, digest = stored.split("$", 3)
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations)).hex()
        return algorithm == "pbkdf2_sha256" and hmac.compare_digest(candidate, digest)
    except (ValueError, TypeError):
        return False


def ensure_demo_admin() -> None:
    with get_engine().begin() as connection:
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS users (
              id BIGINT PRIMARY KEY AUTO_INCREMENT,
              username VARCHAR(64) NOT NULL UNIQUE,
              password_hash VARCHAR(255) NOT NULL,
              display_name VARCHAR(100) NOT NULL,
              role ENUM('admin', 'teacher', 'student') NOT NULL,
              status ENUM('active', 'disabled') NOT NULL DEFAULT 'active',
              created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
              updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            )
        """))
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS account_bindings (
              user_id BIGINT PRIMARY KEY,
              identity_number VARCHAR(40) NULL UNIQUE,
              phone VARCHAR(11) NOT NULL UNIQUE,
              phone_verified BOOLEAN NOT NULL DEFAULT FALSE,
              created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
              CONSTRAINT fk_binding_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """))
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS course_members (
              id BIGINT PRIMARY KEY AUTO_INCREMENT,
              user_id BIGINT NOT NULL,
              course_id VARCHAR(60) NOT NULL,
              progress DECIMAL(5,2) NOT NULL DEFAULT 0,
              created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
              UNIQUE KEY uk_course_member (user_id, course_id),
              CONSTRAINT fk_member_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """))
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS student_knowledge_progress (
              id BIGINT PRIMARY KEY AUTO_INCREMENT,
              user_id BIGINT NOT NULL,
              course_id VARCHAR(60) NOT NULL,
              knowledge_id VARCHAR(120) NOT NULL,
              mastered_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
              UNIQUE KEY uk_student_knowledge (user_id, course_id, knowledge_id),
              CONSTRAINT fk_progress_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """))
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS audit_logs (
              id BIGINT PRIMARY KEY AUTO_INCREMENT,
              user_id BIGINT NULL,
              action VARCHAR(80) NOT NULL,
              resource_type VARCHAR(40) NULL,
              resource_id VARCHAR(120) NULL,
              details TEXT NULL,
              created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
              INDEX idx_audit_created_at (created_at),
              INDEX idx_audit_user_id (user_id)
            )
        """))
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS sessions (
              token VARCHAR(128) PRIMARY KEY,
              user_id BIGINT NOT NULL,
              expires_at TIMESTAMP NOT NULL,
              created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
              INDEX idx_sessions_user_id (user_id),
              INDEX idx_sessions_expires_at (expires_at),
              CONSTRAINT fk_session_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """))
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS learning_events (
              id BIGINT PRIMARY KEY AUTO_INCREMENT,
              user_id BIGINT NOT NULL,
              course_id VARCHAR(60) NOT NULL,
              event_type VARCHAR(40) NOT NULL,
              knowledge_id VARCHAR(120) NULL,
              metadata JSON NULL,
              created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
              INDEX idx_learning_course_time (course_id, created_at),
              INDEX idx_learning_user_time (user_id, created_at),
              CONSTRAINT fk_learning_event_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """))
        row = connection.execute(text("SELECT id, password_hash FROM users WHERE username = :username"), {"username": "admin"}).mappings().first()
        if row and row["password_hash"] != "demo-only":
            return
        password = get_settings().admin_initial_password
        if len(password.strip()) < 12:
            raise RuntimeError("首次启动请设置至少 12 个字符的 ADMIN_INITIAL_PASSWORD")
        params = {"username": "admin", "password_hash": hash_password(password)}
        if row:
            connection.execute(text("""
                UPDATE users SET password_hash=:password_hash
                WHERE username=:username AND password_hash='demo-only'
            """), params)
        else:
            connection.execute(text("""
                INSERT INTO users (username, password_hash, display_name, role, status)
                VALUES (:username, :password_hash, '系统管理员', 'admin', 'active')
            """), params)


def login_user(username: str, password: str) -> dict | None:
    with get_engine().connect() as connection:
        row = connection.execute(text("""
            SELECT id, username, display_name, role, status
            FROM users WHERE username = :username AND password_hash = :legacy_hash
        """), {"username": username, "legacy_hash": "__never__"}).first()
        full = connection.execute(text("SELECT id, username, display_name, role, status, password_hash FROM users WHERE username = :username"), {"username": username}).mappings().first()
        if not full:
            full = connection.execute(text("""
                SELECT u.id, u.username, u.display_name, u.role, u.status, u.password_hash
                FROM users u JOIN account_bindings b ON b.user_id = u.id
                WHERE b.phone = :phone
            """), {"phone": username}).mappings().first()
    if not full or full["status"] != "active" or not verify_password(password, full["password_hash"]):
        return None
    return {key: full[key] for key in ("id", "username", "display_name", "role")}


def register_user(role: str, identity_number: str, phone: str, password: str) -> dict:
    """Create the account and unverified phone binding in one transaction."""
    if role not in {"teacher", "student"} or (role == "student" and not identity_number):
        raise ValueError("请选择教师或学生；学生必须填写学号")
    username = identity_number or phone
    password_hash = hash_password(password)
    with get_engine().begin() as connection:
        # Prevent login aliases colliding with pre-existing administrator-created accounts.
        taken = connection.execute(text("""
            SELECT id FROM users WHERE username IN (:username, :phone)
            UNION ALL
            SELECT user_id FROM account_bindings WHERE phone IN (:username, :phone)
                OR identity_number = :username
        """), {"username": username, "phone": phone}).first()
        if taken:
            raise ValueError("学号、教师编号或手机号已被使用，请直接登录或联系管理员")
        result = connection.execute(text("""
            INSERT INTO users (username, password_hash, display_name, role, status)
            VALUES (:username, :password_hash, :display_name, :role, 'active')
        """), {"username": username, "password_hash": password_hash,
               "display_name": ("学生" if role == "student" else "教师") + username[-4:], "role": role})
        user_id = result.lastrowid
        connection.execute(text("""
            INSERT INTO account_bindings (user_id, identity_number, phone, phone_verified)
            VALUES (:user_id, :identity_number, :phone, FALSE)
        """), {"user_id": user_id, "identity_number": identity_number or None, "phone": phone})
    return {"username": username, "role": role, "phone_verified": False}

def create_session(user: dict) -> str:
    token = secrets.token_urlsafe(32)
    expires_at = time.time() + SESSION_TTL_SECONDS
    _sessions[token] = (user, expires_at)
    try:
        with get_engine().begin() as connection:
            connection.execute(text("DELETE FROM sessions WHERE expires_at <= NOW()"))
            connection.execute(text("INSERT INTO sessions (token, user_id, expires_at) VALUES (:token, :user_id, FROM_UNIXTIME(:expires_at))"), {"token": token, "user_id": user["id"], "expires_at": expires_at})
    except Exception:
        pass
    return token


def get_session(token: str | None) -> dict | None:
    if not token:
        return None
    session = _sessions.get(token)
    if session:
        user, expires_at = session
        if expires_at > time.time():
            return user
        _sessions.pop(token, None)
    try:
        with get_engine().connect() as connection:
            row = connection.execute(text("""
                SELECT u.id, u.username, u.display_name, u.role, s.expires_at
                FROM sessions s JOIN users u ON u.id = s.user_id
                WHERE s.token = :token AND s.expires_at > NOW() AND u.status = 'active'
            """), {"token": token}).mappings().first()
        if not row:
            return None
        expires_at = row["expires_at"].timestamp() if hasattr(row["expires_at"], "timestamp") else time.time() + SESSION_TTL_SECONDS
        user = {key: row[key] for key in ("id", "username", "display_name", "role")}
        _sessions[token] = (user, expires_at)
        return user
    except Exception:
        return None


def delete_session(token: str | None) -> None:
    if token:
        _sessions.pop(token, None)
        try:
            with get_engine().begin() as connection:
                connection.execute(text("DELETE FROM sessions WHERE token = :token"), {"token": token})
        except Exception:
            pass


def invalidate_user_sessions(user_id: int) -> None:
    for token, (user, _) in list(_sessions.items()):
        if user.get("id") == user_id:
            _sessions.pop(token, None)
    try:
        with get_engine().begin() as connection:
            connection.execute(text("DELETE FROM sessions WHERE user_id = :user_id"), {"user_id": user_id})
    except Exception:
        pass


def get_mastered_knowledge_ids(user_id: int, course_id: str) -> list[str]:
    with get_engine().connect() as connection:
        rows = connection.execute(text("""
            SELECT knowledge_id
            FROM student_knowledge_progress
            WHERE user_id = :user_id AND course_id = :course_id
            ORDER BY mastered_at
        """), {"user_id": user_id, "course_id": course_id})
        return [row.knowledge_id for row in rows]


def set_knowledge_mastery(user_id: int, course_id: str, knowledge_id: str, mastered: bool) -> bool:
    with get_engine().begin() as connection:
        if mastered:
            connection.execute(text("""
                INSERT INTO student_knowledge_progress (user_id, course_id, knowledge_id)
                VALUES (:user_id, :course_id, :knowledge_id)
                ON DUPLICATE KEY UPDATE mastered_at = CURRENT_TIMESTAMP
            """), {"user_id": user_id, "course_id": course_id, "knowledge_id": knowledge_id})
            return True
        result = connection.execute(text("""
            DELETE FROM student_knowledge_progress
            WHERE user_id = :user_id AND course_id = :course_id AND knowledge_id = :knowledge_id
        """), {"user_id": user_id, "course_id": course_id, "knowledge_id": knowledge_id})
        return result.rowcount > 0


def record_learning_event(user_id: int, course_id: str, event_type: str, knowledge_id: str | None = None, metadata: dict | None = None) -> None:
    try:
        with get_engine().begin() as connection:
            connection.execute(text("""
                INSERT INTO learning_events (user_id, course_id, event_type, knowledge_id, metadata)
                VALUES (:user_id, :course_id, :event_type, :knowledge_id, :metadata)
            """), {"user_id": user_id, "course_id": course_id, "event_type": event_type,
                   "knowledge_id": knowledge_id, "metadata": json.dumps(metadata or {}, ensure_ascii=False)})
    except Exception:
        pass


def get_learning_statistics(course_id: str) -> list[dict]:
    with get_engine().connect() as connection:
        rows = connection.execute(text("""
            SELECT u.id AS user_id, u.username, u.display_name,
                   COUNT(e.id) AS event_count,
                   COUNT(DISTINCT CASE WHEN e.event_type = 'view_knowledge' THEN e.knowledge_id END) AS viewed_points,
                   SUM(CASE WHEN e.event_type = 'ask_question' THEN 1 ELSE 0 END) AS question_count,
                   SUM(CASE WHEN e.event_type = 'mastery' THEN 1 ELSE 0 END) AS mastery_actions,
                   MAX(e.created_at) AS last_active_at
            FROM course_members cm
            JOIN users u ON u.id = cm.user_id AND u.role = 'student'
            LEFT JOIN learning_events e ON e.user_id = u.id AND e.course_id = cm.course_id
            WHERE cm.course_id = :course_id
            GROUP BY u.id, u.username, u.display_name
            ORDER BY last_active_at DESC
        """), {"course_id": course_id}).mappings()
        return [dict(row) for row in rows]


def get_learning_trend(course_id: str, days: int = 14) -> list[dict]:
    safe_days = max(1, min(days, 90))
    with get_engine().connect() as connection:
        rows = connection.execute(text(f"""
            SELECT DATE(created_at) AS day, COUNT(*) AS event_count,
                   COUNT(DISTINCT user_id) AS active_students
            FROM learning_events
            WHERE course_id = :course_id AND created_at >= DATE_SUB(CURDATE(), INTERVAL {safe_days - 1} DAY)
            GROUP BY DATE(created_at)
            ORDER BY day
        """), {"course_id": course_id}).mappings()
        return [dict(row) for row in rows]


def add_course_member(user_id: int, course_id: str) -> bool:
    with get_engine().begin() as connection:
        connection.execute(text("""
            INSERT IGNORE INTO course_members (user_id, course_id)
            VALUES (:user_id, :course_id)
        """), {"user_id": user_id, "course_id": course_id})
        return connection.execute(text("SELECT ROW_COUNT() AS count")).scalar_one() > 0


def remove_course_member(user_id: int, course_id: str) -> bool:
    with get_engine().begin() as connection:
        result = connection.execute(text("""
            DELETE FROM course_members
            WHERE user_id = :user_id AND course_id = :course_id
        """), {"user_id": user_id, "course_id": course_id})
        return result.rowcount > 0


def list_course_members(course_id: str) -> list[dict]:
    with get_engine().connect() as connection:
        rows = connection.execute(text("""
            SELECT u.id AS user_id, u.username, u.display_name, u.role, u.status,
                   cm.progress, cm.created_at
            FROM course_members cm
            JOIN users u ON u.id = cm.user_id
            WHERE cm.course_id = :course_id
            ORDER BY CASE u.role WHEN 'teacher' THEN 0 ELSE 1 END, u.display_name
        """), {"course_id": course_id}).mappings()
        return [dict(row) for row in rows]


def list_user_course_ids(user_id: int) -> list[str]:
    with get_engine().connect() as connection:
        rows = connection.execute(text("""
            SELECT course_id
            FROM course_members
            WHERE user_id = :user_id
            ORDER BY course_id
        """), {"user_id": user_id})
        return [row.course_id for row in rows]


def is_course_member(user_id: int, course_id: str) -> bool:
    with get_engine().connect() as connection:
        row = connection.execute(text("""
            SELECT 1
            FROM course_members
            WHERE user_id = :user_id AND course_id = :course_id
            LIMIT 1
        """), {"user_id": user_id, "course_id": course_id}).first()
        return row is not None


def update_course_member_progress(user_id: int, course_id: str, progress: float) -> None:
    with get_engine().begin() as connection:
        connection.execute(text("""
            UPDATE course_members
            SET progress = :progress
            WHERE user_id = :user_id AND course_id = :course_id
        """), {"user_id": user_id, "course_id": course_id, "progress": progress})


def delete_course_memberships(course_id: str) -> None:
    with get_engine().begin() as connection:
        connection.execute(text("DELETE FROM student_knowledge_progress WHERE course_id = :course_id"), {"course_id": course_id})
        connection.execute(text("DELETE FROM course_members WHERE course_id = :course_id"), {"course_id": course_id})


def list_users() -> list[dict]:
    with get_engine().connect() as connection:
        rows = connection.execute(text("SELECT id, username, display_name, role, status, created_at FROM users ORDER BY id")).mappings()
        return [dict(row) for row in rows]


def write_audit_log(user_id: int | None, action: str, resource_type: str | None = None,
                    resource_id: str | None = None, details: dict | None = None) -> None:
    try:
        with get_engine().begin() as connection:
            connection.execute(text("""
                INSERT INTO audit_logs (user_id, action, resource_type, resource_id, details)
                VALUES (:user_id, :action, :resource_type, :resource_id, :details)
            """), {
                "user_id": user_id,
                "action": action,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "details": json.dumps(details or {}, ensure_ascii=False),
            })
    except Exception:
        pass


def list_audit_logs(limit: int = 200) -> list[dict]:
    safe_limit = max(1, min(limit, 500))
    with get_engine().connect() as connection:
        rows = connection.execute(text(f"""
            SELECT logs.id, logs.user_id, users.username, users.display_name,
                   logs.action, logs.resource_type, logs.resource_id,
                   logs.details, logs.created_at
            FROM audit_logs logs
            LEFT JOIN users ON users.id = logs.user_id
            ORDER BY logs.id DESC
            LIMIT {safe_limit}
        """)).mappings()
        return [dict(row) for row in rows]


def create_user(username: str, password: str, display_name: str, role: str) -> dict:
    with get_engine().begin() as connection:
        if connection.execute(text("SELECT user_id FROM account_bindings WHERE phone=:name OR identity_number=:name"), {"name": username}).first():
            raise ValueError("该账号与已登记的学号、教师编号或手机号冲突")
        result = connection.execute(text("""
            INSERT INTO users (username, password_hash, display_name, role, status)
            VALUES (:username, :password_hash, :display_name, :role, 'active')
        """), {"username": username, "password_hash": hash_password(password), "display_name": display_name, "role": role})
        return {"id": result.lastrowid, "username": username, "display_name": display_name, "role": role, "status": "active"}


def update_user(user_id: int, role: str, status: str, display_name: str) -> bool:
    with get_engine().begin() as connection:
        current = connection.execute(text("SELECT username FROM users WHERE id=:id"), {"id": user_id}).mappings().first()
        if current and current["username"] == "admin" and (role != "admin" or status != "active"):
            raise ValueError("内置管理员不能被禁用或修改身份")
        result = connection.execute(text("UPDATE users SET role=:role, status=:status, display_name=:display_name WHERE id=:id"), {"id": user_id, "role": role, "status": status, "display_name": display_name})
        updated = result.rowcount > 0
    if updated:
        invalidate_user_sessions(user_id)
    return updated


def delete_user(user_id: int) -> bool:
    with get_engine().begin() as connection:
        result = connection.execute(text("DELETE FROM users WHERE id=:id AND username <> 'admin'"), {"id": user_id})
        deleted = result.rowcount > 0
    if deleted:
        invalidate_user_sessions(user_id)
    return deleted


def change_password(user_id: int, current_password: str, new_password: str) -> bool:
    with get_engine().connect() as connection:
        row = connection.execute(text("SELECT password_hash FROM users WHERE id = :id"), {"id": user_id}).mappings().first()
    if not row or not verify_password(current_password, row["password_hash"]):
        return False
    with get_engine().begin() as connection:
        connection.execute(text("UPDATE users SET password_hash = :password_hash WHERE id = :id"), {"id": user_id, "password_hash": hash_password(new_password)})
    invalidate_user_sessions(user_id)
    return True


def reset_password(user_id: int, new_password: str) -> bool:
    with get_engine().begin() as connection:
        result = connection.execute(text("UPDATE users SET password_hash = :password_hash WHERE id = :id"), {"id": user_id, "password_hash": hash_password(new_password)})
        updated = result.rowcount > 0
    if updated:
        invalidate_user_sessions(user_id)
    return updated
