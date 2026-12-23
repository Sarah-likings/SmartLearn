from datetime import datetime, timezone
from functools import lru_cache
from uuid import uuid4

from pymongo import MongoClient

from backend.config import get_settings


@lru_cache
def _get_client():
    settings = get_settings()
    return MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=1500)


def _database():
    """Return the app database, or None when MongoDB is unavailable."""
    try:
        client = _get_client()
        client.admin.command("ping")
        return client[get_settings().mongo_database]
    except Exception:
        return None


def _collection():
    database = _database()
    if database is None:
        return None
    return database["knowledge_details"]


def save_knowledge_detail(course_id: str, knowledge_id: str, detail: dict) -> bool:
    collection = _collection()
    if collection is None:
        return False
    document = {
        "course_id": course_id,
        "knowledge_id": knowledge_id,
        "name": detail.get("name", ""),
        "type": detail.get("type", "概念"),
        "summary": detail.get("summary", ""),
        "explanation": detail.get("explanation", ""),
        "key_points": detail.get("key_points", []),
        "examples": detail.get("examples", []),
        "source_chunks": detail.get("source_chunks", []),
        "updated_at": datetime.now(timezone.utc),
    }
    collection.update_one(
        {"course_id": course_id, "knowledge_id": knowledge_id},
        {"$set": document, "$setOnInsert": {"created_at": document["updated_at"]}},
        upsert=True,
    )
    return True


def update_knowledge_detail(course_id: str, knowledge_id: str, detail: dict) -> bool:
    return save_knowledge_detail(course_id, knowledge_id, detail)


def get_knowledge_detail(course_id: str, knowledge_id: str) -> dict | None:
    collection = _collection()
    if collection is None:
        return None
    document = collection.find_one(
        {"course_id": course_id, "knowledge_id": knowledge_id},
        {"_id": 0},
    )
    if not document:
        return None
    for key in ("created_at", "updated_at"):
        if hasattr(document.get(key), "isoformat"):
            document[key] = document[key].isoformat()
    return document


def delete_knowledge_detail(course_id: str, knowledge_id: str) -> bool:
    collection = _collection()
    if collection is None:
        return False
    result = collection.delete_one({"course_id": course_id, "knowledge_id": knowledge_id})
    return result.deleted_count > 0


def delete_course_details(course_id: str) -> int:
    collection = _collection()
    if collection is None:
        return 0
    result = collection.delete_many({"course_id": course_id})
    return result.deleted_count


def delete_course_data(course_id: str) -> int:
    """Remove MongoDB course data; unavailable storage must not imply success."""
    collection = _collection()
    if collection is None:
        raise RuntimeError("MongoDB 暂时不可用，课程未删除，请稍后重试")
    try:
        database = collection.database
        return sum(database[name].delete_many({"course_id": course_id}).deleted_count
                   for name in ("knowledge_details", "course_versions", "diagnostic_questions",
                                "diagnostic_attempts", "learning_assessments"))
    except Exception as exc:
        raise RuntimeError("课程关联数据清理未完成，请稍后重试删除") from exc


def _versions_collection():
    database = _database()
    if database is None:
        return None
    return database["course_versions"]


def save_course_version(course_id: str, snapshot: dict, user_id: int | None = None) -> dict | None:
    collection = _versions_collection()
    if collection is None:
        return None
    created_at = datetime.now(timezone.utc)
    version = {"version_id": f"version-{uuid4().hex[:12]}", "course_id": course_id,
               "created_at": created_at, "created_by": user_id, "snapshot": snapshot}
    collection.insert_one(version)
    version.pop("_id", None)
    version["created_at"] = created_at.isoformat()
    return version


def list_course_versions(course_id: str) -> list[dict]:
    collection = _versions_collection()
    if collection is None:
        return []
    items = []
    for document in collection.find({"course_id": course_id}, {"_id": 0, "snapshot": 0}).sort("created_at", -1).limit(20):
        if hasattr(document.get("created_at"), "isoformat"):
            document["created_at"] = document["created_at"].isoformat()
        items.append(document)
    return items


def get_course_version(course_id: str, version_id: str) -> dict | None:
    collection = _versions_collection()
    if collection is None:
        return None
    document = collection.find_one({"course_id": course_id, "version_id": version_id}, {"_id": 0})
    return document
