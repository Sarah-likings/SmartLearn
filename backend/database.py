from neo4j import GraphDatabase
from uuid import uuid4
import hashlib
import re


def json_properties(properties: dict) -> dict:
    """Convert Neo4j temporal values to JSON-safe strings."""
    return {key: (value.iso_format() if hasattr(value, "iso_format") else str(value) if value.__class__.__module__.startswith("neo4j.time") else value) for key, value in properties.items()}

from backend.config import get_settings
from backend.auth import list_user_course_ids


def check_neo4j_connection() -> str:
    settings = get_settings()
    driver = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password),
    )

    try:
        return driver.execute_query(
            "RETURN 'connected' AS result",
            database_=settings.neo4j_database,
        ).records[0]["result"]
    finally:
        driver.close()


def get_course_graph(course_id: str, approved_only: bool = False, chapter_id: str | None = None) -> dict[str, list[dict]]:
    settings = get_settings()
    driver = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password),
    )

    try:
        point_filter = " AND coalesce(point.status, 'candidate') = 'approved'" if approved_only else ""
        chapter_match = """
            MATCH (course:Course {course_id: $course_id})-[r:HAS_KNOWLEDGE_POINT]->(point:KnowledgePoint)
            MATCH (course)-[:HAS_DOCUMENT]->(document)-[:IN_CHAPTER]->(:Chapter {chapter_id: $chapter_id})
            MATCH (document)-[:HAS_CHUNK]->(:Chunk)-[:MENTIONS]->(point)
        """ if chapter_id else """
            MATCH (course:Course {course_id: $course_id})-[r:HAS_KNOWLEDGE_POINT]->(point:KnowledgePoint)
        """
        base = driver.execute_query(f"""
            {chapter_match}
            WHERE true{point_filter}
            RETURN collect(DISTINCT course) + collect(DISTINCT point) AS nodes,
                   collect(DISTINCT r) AS relationships
        """, course_id=course_id, chapter_id=chapter_id, database_=settings.neo4j_database)
        if not base.records:
            return {"nodes": [], "edges": []}
        record = base.records[0]
        if chapter_id:
            relation_match = """
                MATCH (:Course {course_id: $course_id})-[:HAS_DOCUMENT]->(document)-[:IN_CHAPTER]->(:Chapter {chapter_id: $chapter_id})
                MATCH (document)-[:HAS_CHUNK]->(:Chunk)-[:MENTIONS]->(a:KnowledgePoint)
                WITH collect(DISTINCT a) AS chapter_points
                UNWIND chapter_points AS a
                MATCH (a)-[r:INCLUDES|PREREQUISITE_OF|RELATED_TO|GOVERNED_BY]->(b:KnowledgePoint)
            """
        else:
            relation_match = """
                MATCH (:Course {course_id: $course_id})-[:HAS_KNOWLEDGE_POINT]->(a:KnowledgePoint)
                MATCH (a)-[r:INCLUDES|PREREQUISITE_OF|RELATED_TO|GOVERNED_BY]->(b:KnowledgePoint)
            """
        relation_filter = " AND coalesce(a.status, 'candidate') = 'approved' AND coalesce(b.status, 'candidate') = 'approved'" if approved_only else ""
        relation_where = f"WHERE b IN chapter_points{relation_filter}" if chapter_id else f"WHERE true{relation_filter}"
        relation_result = driver.execute_query(f"""
            {relation_match}
            {relation_where}
            RETURN collect(DISTINCT a) + collect(DISTINCT b) AS nodes,
                   collect(DISTINCT r) AS relationships
        """, course_id=course_id, chapter_id=chapter_id, database_=settings.neo4j_database)
        if relation_result.records:
            record["nodes"].extend(relation_result.records[0]["nodes"])
            record["relationships"].extend(relation_result.records[0]["relationships"])

        unique_nodes = {node.element_id: node for node in record["nodes"]}
        unique_relationships = {relationship.element_id: relationship for relationship in record["relationships"]}

        nodes = [
            {
                "id": node.element_id,
                "labels": list(node.labels),
                "properties": json_properties(dict(node)),
            }
            for node in unique_nodes.values()
        ]
        relationships = [
            {
                "id": relationship.element_id,
                "source": relationship.start_node.element_id,
                "target": relationship.end_node.element_id,
                "type": relationship.type,
                "properties": json_properties(dict(relationship)),
            }
            for relationship in unique_relationships.values()
        ]
        return {"nodes": nodes, "edges": relationships}
    finally:
        driver.close()


def get_course_chunks(course_id: str, chapter_id: str | None = None) -> list[dict]:
    settings = get_settings()
    driver = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password),
    )
    try:
        chapter_match = "MATCH (document)-[:IN_CHAPTER]->(chapter:Chapter {chapter_id: $chapter_id})" if chapter_id else "OPTIONAL MATCH (document)-[:IN_CHAPTER]->(chapter:Chapter)"
        chapter_filter = "WHERE chapter.chapter_id = $chapter_id" if chapter_id else ""
        result = driver.execute_query(
            f"""
            MATCH (course:Course {{course_id: $course_id}})-[:HAS_DOCUMENT]->(document)-[:HAS_CHUNK]->(chunk)
            {chapter_match}
            {chapter_filter}
            RETURN document.document_id AS document_id,
                   document.title AS document_title,
                   document.file_type AS file_type,
                   chapter.chapter_id AS chapter_id,
                   chapter.name AS chapter_name,
                   chunk.chunk_id AS chunk_id,
                   chunk.index AS chunk_index,
                   chunk.page_start AS page_start,
                   chunk.page_end AS page_end,
                   chunk.embedding AS embedding,
                   chunk.embedding_model AS embedding_model,
                   chunk.embedding_dimensions AS embedding_dimensions,
                   chunk.embedding_signature AS embedding_signature,
                   chunk.embedding_text_hash AS embedding_text_hash,
                   chunk.content AS content
            ORDER BY document.title, chunk.index
            """,
            course_id=course_id, chapter_id=chapter_id,
            database_=settings.neo4j_database,
        )
        return [dict(record) for record in result.records]
    finally:
        driver.close()


def get_course_documents(course_id: str, chapter_id: str | None = None) -> list[dict]:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        chapter_match = "MATCH (document)-[:IN_CHAPTER]->(chapter:Chapter {chapter_id: $chapter_id})" if chapter_id else "OPTIONAL MATCH (document)-[:IN_CHAPTER]->(chapter:Chapter)"
        chapter_filter = "WHERE chapter.chapter_id = $chapter_id" if chapter_id else ""
        result = driver.execute_query(f"""
            MATCH (:Course {{course_id: $course_id}})-[:HAS_DOCUMENT]->(document:Document)
            {chapter_match}
            {chapter_filter}
            OPTIONAL MATCH (document)-[:HAS_CHUNK]->(chunk:Chunk)
            RETURN document.document_id AS document_id, document.title AS title,
                   document.file_type AS file_type, document.saved_as AS saved_as,
                   document.page_count AS page_count, document.created_at AS created_at,
                   chapter.chapter_id AS chapter_id, chapter.name AS chapter_name,
                   count(chunk) AS chunks
            ORDER BY document.created_at DESC, title
        """, course_id=course_id, chapter_id=chapter_id, database_=settings.neo4j_database)
        return [json_properties(dict(record)) for record in result.records]
    finally:
        driver.close()


def get_course_chapters(course_id: str) -> list[dict]:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (:Course {course_id: $course_id})-[:HAS_CHAPTER]->(chapter:Chapter)
            RETURN chapter.chapter_id AS chapter_id, chapter.name AS name,
                   coalesce(chapter.order, 0) AS chapter_order
            ORDER BY chapter_order, name
        """, course_id=course_id, database_=settings.neo4j_database)
        return [dict(record) for record in result.records]
    finally:
        driver.close()


def create_course_chapter(course_id: str, name: str, order: int = 0) -> dict:
    chapter_id = f"chapter-{hashlib.sha1(f'{course_id}:{name}'.encode('utf-8')).hexdigest()[:12]}"
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (course:Course {course_id: $course_id})
            MERGE (chapter:Chapter {chapter_id: $chapter_id})
            SET chapter.name = $name, chapter.order = $order
            MERGE (course)-[:HAS_CHAPTER]->(chapter)
            RETURN chapter.chapter_id AS chapter_id, chapter.name AS name, chapter.order AS chapter_order
        """, course_id=course_id, chapter_id=chapter_id, name=name.strip(), order=order,
            database_=settings.neo4j_database)
        return dict(result.records[0]) if result.records else {}
    finally:
        driver.close()


def course_chapter_exists(course_id: str, chapter_id: str) -> bool:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (:Course {course_id: $course_id})-[:HAS_CHAPTER]->(:Chapter {chapter_id: $chapter_id})
            RETURN count(*) AS count
        """, course_id=course_id, chapter_id=chapter_id, database_=settings.neo4j_database)
        return bool(result.records and result.records[0]["count"])
    finally:
        driver.close()


def update_course_chapter(course_id: str, chapter_id: str, name: str, order: int = 0) -> dict | None:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (:Course {course_id: $course_id})-[:HAS_CHAPTER]->(chapter:Chapter {chapter_id: $chapter_id})
            SET chapter.name = $name, chapter.order = $order, chapter.updated_at = datetime()
            RETURN chapter.chapter_id AS chapter_id, chapter.name AS name, chapter.order AS chapter_order
        """, course_id=course_id, chapter_id=chapter_id, name=name.strip(), order=order,
            database_=settings.neo4j_database)
        return dict(result.records[0]) if result.records else None
    finally:
        driver.close()


def delete_course_chapter(course_id: str, chapter_id: str) -> bool:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (:Course {course_id: $course_id})-[:HAS_CHAPTER]->(chapter:Chapter {chapter_id: $chapter_id})
            DETACH DELETE chapter
            RETURN count(*) AS count
        """, course_id=course_id, chapter_id=chapter_id, database_=settings.neo4j_database)
        return bool(result.records and result.records[0]["count"])
    finally:
        driver.close()


def get_chunk_source(chunk_id: str) -> dict | None:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (course:Course)-[:HAS_DOCUMENT]->(document:Document)-[:HAS_CHUNK]->(chunk:Chunk {chunk_id: $chunk_id})
            OPTIONAL MATCH (document)-[:IN_CHAPTER]->(chapter:Chapter)
            RETURN course.course_id AS course_id, document.document_id AS document_id,
                   document.title AS title, document.file_type AS file_type, document.saved_as AS saved_as,
                   chapter.name AS chapter_name, chunk.chunk_id AS chunk_id, chunk.content AS content,
                   chunk.page_start AS page_start, chunk.page_end AS page_end
            LIMIT 1
        """, chunk_id=chunk_id, database_=settings.neo4j_database)
        return json_properties(dict(result.records[0])) if result.records else None
    finally:
        driver.close()


def get_document_record(document_id: str) -> dict | None:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (course:Course)-[:HAS_DOCUMENT]->(document:Document {document_id: $document_id})
            RETURN course.course_id AS course_id, document.document_id AS document_id,
                   document.title AS title, document.file_type AS file_type, document.saved_as AS saved_as
            LIMIT 1
        """, document_id=document_id, database_=settings.neo4j_database)
        return dict(result.records[0]) if result.records else None
    finally:
        driver.close()


def get_document_course_id(document_id: str) -> str | None:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (course:Course)-[:HAS_DOCUMENT]->(:Document {document_id: $document_id})
            RETURN course.course_id AS course_id
            LIMIT 1
        """, document_id=document_id, database_=settings.neo4j_database)
        return result.records[0]["course_id"] if result.records else None
    finally:
        driver.close()


def delete_course_document(document_id: str, course_id: str | None = None) -> dict | None:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        course_match = "MATCH (:Course {course_id: $course_id})-[:HAS_DOCUMENT]->(document:Document {document_id: $document_id})" if course_id else "MATCH (document:Document {document_id: $document_id})"
        result = driver.execute_query(f"""
            {course_match}
            WITH document, document.saved_as AS saved_as
            OPTIONAL MATCH (document)-[:HAS_CHUNK]->(chunk:Chunk)
            DETACH DELETE document, chunk
            RETURN saved_as
        """, document_id=document_id, course_id=course_id, database_=settings.neo4j_database)
        return dict(result.records[0]) if result.records else None
    finally:
        driver.close()


def clear_chapter_extraction(course_id: str, chapter_id: str) -> dict:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (:Course {course_id: $course_id})-[:HAS_DOCUMENT]->(document)-[:IN_CHAPTER]->(:Chapter {chapter_id: $chapter_id})
            MATCH (document)-[:HAS_CHUNK]->(chunk)-[mention:MENTIONS]->(point:KnowledgePoint)
            WITH collect(DISTINCT mention) AS mentions, collect(DISTINCT point) AS points
            FOREACH (mention IN mentions | DELETE mention)
            WITH points, size(mentions) AS removed_mentions
            UNWIND points AS point
            OPTIONAL MATCH (:Document)-[:HAS_CHUNK]->(:Chunk)-[:MENTIONS]->(point)
            WITH point, removed_mentions, count(*) AS remaining_mentions
            FOREACH (_ IN CASE WHEN remaining_mentions = 0 THEN [1] ELSE [] END | DETACH DELETE point)
            RETURN removed_mentions, count(CASE WHEN remaining_mentions = 0 THEN 1 END) AS removed_points
        """, course_id=course_id, chapter_id=chapter_id, database_=settings.neo4j_database)
        return dict(result.records[0]) if result.records else {"removed_mentions": 0, "removed_points": 0}
    finally:
        driver.close()


def get_courses(user_id: int | None = None, role: str | None = None) -> list[dict]:
    course_ids = None
    if role in {"teacher", "student"}:
        course_ids = list_user_course_ids(user_id or 0)
        if not course_ids:
            return []
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        query = "MATCH (c:Course) "
        params = {}
        if course_ids is not None:
            query += "WHERE c.course_id IN $course_ids "
            params["course_ids"] = course_ids
        if role == "student":
            query += "AND coalesce(c.published, true) = true " if course_ids is not None else "WHERE coalesce(c.published, true) = true "
        query += "RETURN c.course_id AS course_id, c.name AS name, c.description AS description, coalesce(c.published, true) AS published ORDER BY c.name"
        result = driver.execute_query(query, database_=settings.neo4j_database, **params)
        return [dict(record) for record in result.records]
    finally:
        driver.close()


def get_course_statistics(course_id: str, chapter_id: str | None = None) -> dict:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        chapter_scope = """
            MATCH (course)-[:HAS_DOCUMENT]->(document)-[:IN_CHAPTER]->(:Chapter {chapter_id: $chapter_id})
            OPTIONAL MATCH (document)-[:HAS_CHUNK]->(chunk:Chunk)
            OPTIONAL MATCH (chunk)-[:MENTIONS]->(point:KnowledgePoint)
        """ if chapter_id else """
            OPTIONAL MATCH (course)-[:HAS_DOCUMENT]->(document:Document)
            OPTIONAL MATCH (document)-[:HAS_CHUNK]->(chunk:Chunk)
            OPTIONAL MATCH (course)-[:HAS_KNOWLEDGE_POINT]->(point:KnowledgePoint)
        """
        result = driver.execute_query(f"""
            MATCH (course:Course {{course_id: $course_id}})
            {chapter_scope}
            WITH course, collect(DISTINCT document) AS documents, collect(DISTINCT chunk) AS chunks,
                 collect(DISTINCT point) AS points
            OPTIONAL MATCH (course)-[:HAS_KNOWLEDGE_POINT]->(a:KnowledgePoint)-[relation:INCLUDES|PREREQUISITE_OF|RELATED_TO|GOVERNED_BY]->(b:KnowledgePoint)
            WHERE $chapter_id IS NULL OR (a IN points AND b IN points)
            RETURN size(documents) AS documents, size(chunks) AS chunks, size(points) AS knowledge_points,
                   size([point IN points WHERE coalesce(point.status, 'candidate') = 'approved']) AS approved_points,
                   size([point IN points WHERE coalesce(point.status, 'candidate') = 'candidate']) AS candidate_points,
                   size([point IN points WHERE coalesce(point.status, 'candidate') = 'rejected']) AS rejected_points,
                   count(DISTINCT relation) AS relations,
                   coalesce(course.published, true) AS published
        """, course_id=course_id, chapter_id=chapter_id, database_=settings.neo4j_database)
        return dict(result.records[0]) if result.records else {}
    finally:
        driver.close()


def course_is_published(course_id: str) -> bool:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (course:Course {course_id: $course_id})
            RETURN coalesce(course.published, true) AS published
        """, course_id=course_id, database_=settings.neo4j_database)
        return bool(result.records and result.records[0]["published"])
    finally:
        driver.close()


def course_exists(course_id: str) -> bool:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query(
            "MATCH (c:Course {course_id: $course_id}) RETURN count(c) AS count",
            course_id=course_id,
            database_=settings.neo4j_database,
        )
        return bool(result.records and result.records[0]["count"])
    finally:
        driver.close()


def count_approved_knowledge_points(course_id: str) -> int:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (:Course {course_id: $course_id})-[:HAS_KNOWLEDGE_POINT]->(p:KnowledgePoint)
            WHERE coalesce(p.status, 'candidate') = 'approved'
            RETURN count(p) AS count
        """, course_id=course_id, database_=settings.neo4j_database)
        return int(result.records[0]["count"]) if result.records else 0
    finally:
        driver.close()


def create_course(course_id: str, name: str, description: str) -> dict:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MERGE (c:Course {course_id: $course_id})
            SET c.name = $name, c.description = $description, c.published = false
            RETURN c.course_id AS course_id, c.name AS name, c.description AS description, c.published AS published
        """, course_id=course_id, name=name, description=description, database_=settings.neo4j_database)
        return dict(result.records[0])
    finally:
        driver.close()


def update_course(course_id: str, name: str, description: str) -> dict | None:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (course:Course {course_id: $course_id})
            SET course.name = $name, course.description = $description,
                course.updated_at = datetime()
            RETURN course.course_id AS course_id, course.name AS name, course.description AS description,
                   coalesce(course.published, true) AS published
        """, course_id=course_id, name=name, description=description, database_=settings.neo4j_database)
        return dict(result.records[0]) if result.records else None
    finally:
        driver.close()


def set_course_published(course_id: str, published: bool) -> dict | None:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (course:Course {course_id: $course_id})
            SET course.published = $published, course.published_at = CASE WHEN $published THEN datetime() ELSE NULL END
            RETURN course.course_id AS course_id, course.name AS name, course.description AS description,
                   course.published AS published
        """, course_id=course_id, published=published, database_=settings.neo4j_database)
        return dict(result.records[0]) if result.records else None
    finally:
        driver.close()


def delete_course(course_id: str) -> list[str] | None:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (course:Course {course_id: $course_id})
            OPTIONAL MATCH (course)-[:HAS_DOCUMENT]->(document:Document)
            OPTIONAL MATCH (document)-[:HAS_CHUNK]->(chunk:Chunk)
            OPTIONAL MATCH (course)-[:HAS_KNOWLEDGE_POINT]->(point:KnowledgePoint)
            OPTIONAL MATCH (course)-[:HAS_CHAPTER]->(chapter:Chapter)
            WITH course,
                 collect(DISTINCT document.saved_as) AS saved_files,
                 collect(DISTINCT document) AS documents,
                 collect(DISTINCT chunk) AS chunks,
                 collect(DISTINCT point) AS points,
                 collect(DISTINCT chapter) AS chapters
            UNWIND [node IN documents + chunks + points + chapters + [course] WHERE node IS NOT NULL] AS node
            DETACH DELETE node
            RETURN [file IN saved_files WHERE file IS NOT NULL] AS saved_files
        """, course_id=course_id, database_=settings.neo4j_database)
        if not result.records:
            return None
        return list(result.records[0]["saved_files"])
    finally:
        driver.close()


def get_course_snapshot(course_id: str) -> dict:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        course_result = driver.execute_query("MATCH (c:Course {course_id:$course_id}) RETURN properties(c) AS course", course_id=course_id, database_=settings.neo4j_database)
        points = driver.execute_query("MATCH (:Course {course_id:$course_id})-[:HAS_KNOWLEDGE_POINT]->(p) RETURN properties(p) AS properties", course_id=course_id, database_=settings.neo4j_database)
        relations = driver.execute_query("""
            MATCH (:Course {course_id:$course_id})-[:HAS_KNOWLEDGE_POINT]->(a)-[r:INCLUDES|PREREQUISITE_OF|RELATED_TO|GOVERNED_BY]->(b)
            RETURN a.knowledge_id AS source_id, b.knowledge_id AS target_id, type(r) AS relation_type, properties(r) AS properties
        """, course_id=course_id, database_=settings.neo4j_database)
        return {"course": json_properties(dict(course_result.records[0]["course"])) if course_result.records else {},
                "points": [json_properties(dict(row["properties"])) for row in points.records],
                "relations": [{**dict(row), "properties": json_properties(dict(row["properties"]))} for row in relations.records]}
    finally:
        driver.close()


def restore_course_snapshot(course_id: str, snapshot: dict) -> dict:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        driver.execute_query("""
            MATCH (course:Course {course_id:$course_id})
            OPTIONAL MATCH (course)-[:HAS_KNOWLEDGE_POINT]->(point:KnowledgePoint)
            DETACH DELETE point
        """, course_id=course_id, database_=settings.neo4j_database)
        course_props = snapshot.get("course", {})
        driver.execute_query("MATCH (course:Course {course_id:$course_id}) SET course += $properties", course_id=course_id, properties=course_props, database_=settings.neo4j_database)
        for properties in snapshot.get("points", []):
            driver.execute_query("""
                MATCH (course:Course {course_id:$course_id})
                CREATE (point:KnowledgePoint)
                SET point = $properties
                MERGE (course)-[:HAS_KNOWLEDGE_POINT]->(point)
            """, course_id=course_id, properties=properties, database_=settings.neo4j_database)
        allowed = {"INCLUDES", "PREREQUISITE_OF", "RELATED_TO", "GOVERNED_BY"}
        for relation in snapshot.get("relations", []):
            relation_type = relation.get("relation_type")
            if relation_type not in allowed: continue
            driver.execute_query(f"""
                MATCH (a:KnowledgePoint {{knowledge_id:$source_id}}), (b:KnowledgePoint {{knowledge_id:$target_id}})
                CREATE (a)-[r:{relation_type}]->(b) SET r = $properties
            """, source_id=relation.get("source_id"), target_id=relation.get("target_id"), properties=relation.get("properties", {}), database_=settings.neo4j_database)
        return {"knowledge_points": len(snapshot.get("points", [])), "relations": len(snapshot.get("relations", []))}
    finally:
        driver.close()


def update_graph_layout(course_id: str, positions: list[dict]) -> int:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            UNWIND $positions AS item
            MATCH (:Course {course_id: $course_id})-[:HAS_KNOWLEDGE_POINT]->(point:KnowledgePoint {knowledge_id: item.knowledge_id})
            SET point.position_x = toFloat(item.x), point.position_y = toFloat(item.y)
            RETURN count(point) AS updated
        """, course_id=course_id, positions=positions, database_=settings.neo4j_database)
        return int(result.records[0]["updated"]) if result.records else 0
    finally:
        driver.close()


def recommend_learning_path(course_id: str, mastered: list[str], chapter_id: str | None = None) -> list[dict]:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        chapter_match = """
            MATCH (course:Course {course_id: $course_id})-[:HAS_KNOWLEDGE_POINT]->(p:KnowledgePoint)
            MATCH (course)-[:HAS_DOCUMENT]->(document)-[:IN_CHAPTER]->(:Chapter {chapter_id: $chapter_id})
            MATCH (document)-[:HAS_CHUNK]->(:Chunk)-[:MENTIONS]->(p)
        """ if chapter_id else """
            MATCH (course:Course {course_id: $course_id})-[:HAS_KNOWLEDGE_POINT]->(p:KnowledgePoint)
        """
        result = driver.execute_query(f"""
            {chapter_match}
            WHERE coalesce(p.status, 'candidate') = 'approved' AND NOT p.knowledge_id IN $mastered
            OPTIONAL MATCH (course)-[:HAS_KNOWLEDGE_POINT]->(prerequisite:KnowledgePoint)-[:PREREQUISITE_OF]->(p)
            WHERE coalesce(prerequisite.status, 'candidate') = 'approved'
            WITH p, [item IN collect(DISTINCT {{
                knowledge_id: prerequisite.knowledge_id,
                name: prerequisite.name
            }}) WHERE item.knowledge_id IS NOT NULL] AS prerequisites
            RETURN p.knowledge_id AS knowledge_id, p.name AS name, p.type AS type,
                   p.status AS status, prerequisites,
                   all(item IN prerequisites WHERE item.knowledge_id IN $mastered) AS ready
            ORDER BY ready DESC, size(prerequisites), p.name
        """, course_id=course_id, chapter_id=chapter_id, mastered=mastered, database_=settings.neo4j_database)
        return [dict(record) for record in result.records]
    finally:
        driver.close()


def knowledge_point_belongs_to_course(course_id: str, knowledge_id: str) -> bool:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (:Course {course_id: $course_id})-[:HAS_KNOWLEDGE_POINT]->(p:KnowledgePoint {knowledge_id: $knowledge_id})
            RETURN count(p) AS count
        """, course_id=course_id, knowledge_id=knowledge_id, database_=settings.neo4j_database)
        return bool(result.records and result.records[0]["count"])
    finally:
        driver.close()


def get_knowledge_point_course_id(knowledge_id: str) -> str | None:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (course:Course)-[:HAS_KNOWLEDGE_POINT]->(:KnowledgePoint {knowledge_id: $knowledge_id})
            RETURN course.course_id AS course_id
            LIMIT 1
        """, knowledge_id=knowledge_id, database_=settings.neo4j_database)
        return result.records[0]["course_id"] if result.records else None
    finally:
        driver.close()


def get_relation_course_id(relation_id: str) -> str | None:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (course:Course)-[:HAS_KNOWLEDGE_POINT]->(a:KnowledgePoint)-[relation]->(b:KnowledgePoint)
            WHERE elementId(relation) = $relation_id
            RETURN course.course_id AS course_id
            LIMIT 1
        """, relation_id=relation_id, database_=settings.neo4j_database)
        return result.records[0]["course_id"] if result.records else None
    finally:
        driver.close()


def extract_demo_knowledge(course_id: str, chapter_id: str | None = None) -> dict[str, int]:
    settings = get_settings()
    driver = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password),
    )
    keywords = [
        ("人工智能", "领域"), ("机器学习", "技术"), ("深度学习", "技术"), ("神经网络", "技术"),
        ("算法", "方法"), ("数据集", "概念"), ("训练集", "概念"), ("测试集", "概念"),
        ("监督学习", "方法"), ("无监督学习", "方法"), ("强化学习", "方法"), ("分类", "方法"),
        ("回归", "方法"), ("聚类", "方法"), ("特征工程", "方法"), ("模型训练", "技术"),
        ("模型评估", "方法"), ("准确率", "概念"), ("损失函数", "概念"), ("梯度下降", "方法"),
        ("自然语言处理", "技术"), ("计算机视觉", "技术"), ("知识图谱", "技术"), ("专家系统", "技术"),
        ("人工智能伦理", "领域"), ("隐私保护", "原则"), ("算法偏见", "风险"), ("可解释性", "原则"),
        ("数据安全", "原则"), ("智能体", "概念"), ("生成式人工智能", "技术"),
    ]
    fallback_relations = [
        ("人工智能", "机器学习", "INCLUDES"),
        ("机器学习", "监督学习", "INCLUDES"),
        ("机器学习", "无监督学习", "INCLUDES"),
        ("机器学习", "强化学习", "INCLUDES"),
        ("机器学习", "神经网络", "PREREQUISITE_OF"),
        ("神经网络", "深度学习", "PREREQUISITE_OF"),
        ("训练集", "模型训练", "PREREQUISITE_OF"),
        ("模型训练", "模型评估", "PREREQUISITE_OF"),
        ("损失函数", "梯度下降", "RELATED_TO"),
        ("算法偏见", "人工智能伦理", "GOVERNED_BY"),
        ("隐私保护", "人工智能伦理", "RELATED_TO"),
        ("数据安全", "隐私保护", "RELATED_TO"),
    ]
    try:
        created = 0
        mentions = 0
        for name, point_type in keywords:
            record = driver.execute_query(
                """
                MATCH (course:Course {course_id: $course_id})-[:HAS_DOCUMENT]->(document:Document)-[:HAS_CHUNK]->(chunk:Chunk)
                OPTIONAL MATCH (document)-[:IN_CHAPTER]->(chapter:Chapter)
                WITH course, chunk, chapter
                WHERE chunk.content CONTAINS $name AND ($chapter_id IS NULL OR chapter.chapter_id = $chapter_id)
                WITH course, chunk
                MERGE (point:KnowledgePoint {knowledge_id: $knowledge_id})
                SET point.name = $name, point.type = $point_type, point.status = 'candidate', point.confidence = 0.75
                MERGE (course)-[:HAS_KNOWLEDGE_POINT]->(point)
                MERGE (chunk)-[:MENTIONS {confidence: 0.75, source: 'keyword-extraction'}]->(point)
                RETURN count(point) AS count
                """,
                course_id=course_id,
                knowledge_id=f"kp-demo-{course_id}-{name}",
                name=name,
                point_type=point_type,
                chapter_id=chapter_id,
                database_=settings.neo4j_database,
            )
            if record.records and record.records[0]["count"]:
                created += 1
                mentions += record.records[0]["count"]
        relations = 0
        for source_name, target_name, relation_type in fallback_relations:
            result = driver.execute_query(
                f"""
                MATCH (course:Course {{course_id: $course_id}})-[:HAS_KNOWLEDGE_POINT]->(source:KnowledgePoint {{name: $source_name}})
                MATCH (course)-[:HAS_KNOWLEDGE_POINT]->(target:KnowledgePoint {{name: $target_name}})
                MERGE (source)-[relation:{relation_type}]->(target)
                RETURN count(relation) AS count
                """,
                course_id=course_id,
                source_name=source_name,
                target_name=target_name,
                database_=settings.neo4j_database,
            )
            if result.records and result.records[0]["count"]:
                relations += 1
        return {"knowledge_points": created, "mentions": mentions, "relations": relations}
    finally:
        driver.close()


def get_knowledge_points(course_id: str, approved_only: bool = False, chapter_id: str | None = None) -> list[dict]:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        point_filter = " AND coalesce(p.status, 'candidate') = 'approved'" if approved_only else ""
        chapter_match = """
            MATCH (:Course {course_id: $course_id})-[:HAS_DOCUMENT]->(document)-[:IN_CHAPTER]->(:Chapter {chapter_id: $chapter_id})
            MATCH (document)-[:HAS_CHUNK]->(:Chunk)-[:MENTIONS]->(p:KnowledgePoint)
        """ if chapter_id else """
            MATCH (:Course {course_id: $course_id})-[:HAS_KNOWLEDGE_POINT]->(p:KnowledgePoint)
        """
        result = driver.execute_query(f"""
            {chapter_match}
            WHERE true{point_filter}
            RETURN p.knowledge_id AS knowledge_id, p.name AS name, p.type AS type,
                   coalesce(p.status, 'candidate') AS status,
                   coalesce(p.confidence, 1.0) AS confidence
            ORDER BY CASE p.status WHEN 'candidate' THEN 0 ELSE 1 END, p.name
        """, course_id=course_id, chapter_id=chapter_id, database_=settings.neo4j_database)
        return [dict(record) for record in result.records]
    finally:
        driver.close()


def create_knowledge_point(course_id: str, name: str, point_type: str) -> dict:
    settings = get_settings()
    knowledge_id = f"kp-{uuid4().hex[:12]}"
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        record = driver.execute_query("""
            MATCH (course:Course {course_id: $course_id})
            CREATE (p:KnowledgePoint {knowledge_id: $knowledge_id, name: $name, type: $point_type,
                                      status: 'approved', confidence: 1.0, source: 'teacher'})
            MERGE (course)-[:HAS_KNOWLEDGE_POINT]->(p)
            RETURN p.knowledge_id AS knowledge_id, p.name AS name, p.type AS type,
                   p.status AS status, p.confidence AS confidence
        """, course_id=course_id, knowledge_id=knowledge_id, name=name, point_type=point_type,
             database_=settings.neo4j_database).records[0]
        return dict(record)
    finally:
        driver.close()


def update_knowledge_point(knowledge_id: str, name: str | None, point_type: str | None, status: str) -> dict:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (p:KnowledgePoint {knowledge_id: $knowledge_id})
            SET p.name = CASE WHEN $name IS NULL THEN p.name ELSE $name END,
                p.type = CASE WHEN $point_type IS NULL THEN p.type ELSE $point_type END,
                p.status = $status,
                p.reviewed_at = datetime(), p.reviewed_by = 'teacher'
            RETURN p.knowledge_id AS knowledge_id, p.name AS name, p.type AS type,
                   p.status AS status, coalesce(p.confidence, 1.0) AS confidence
        """, knowledge_id=knowledge_id, name=name, point_type=point_type, status=status,
             database_=settings.neo4j_database)
        return dict(result.records[0]) if result.records else {}
    finally:
        driver.close()


def delete_knowledge_point(knowledge_id: str) -> bool:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        result = driver.execute_query("""
            MATCH (p:KnowledgePoint {knowledge_id: $knowledge_id})
            WITH p, count(p) AS found
            DETACH DELETE p
            RETURN found
        """, knowledge_id=knowledge_id, database_=settings.neo4j_database)
        return bool(result.records and result.records[0]["found"])
    finally:
        driver.close()


def ask_course_question(course_id: str, question: str, chapter_id: str | None = None) -> dict:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        chapter_match = "MATCH (d)-[:IN_CHAPTER]->(:Chapter {chapter_id: $chapter_id})" if chapter_id else "OPTIONAL MATCH (d)-[:IN_CHAPTER]->(:Chapter)"
        chunks = driver.execute_query(f"""
            MATCH (:Course {{course_id: $course_id}})-[:HAS_DOCUMENT]->(d:Document)-[:HAS_CHUNK]->(c:Chunk)
            {chapter_match}
            RETURN d.title AS title, c.chunk_id AS chunk_id, c.page_start AS page_start,
                   c.page_end AS page_end, c.content AS content
            ORDER BY d.title, c.index
        """, course_id=course_id, chapter_id=chapter_id, database_=settings.neo4j_database).records
        if not chunks:
            return {"answer": "当前章节还没有可用于问答的资料。" if chapter_id else "当前课程还没有可用于问答的资料。", "sources": []}

        terms = [term for term in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{2,}", question.lower())]
        scored = []
        for record in chunks:
            content = record["content"] or ""
            score = sum(content.lower().count(term) for term in terms)
            scored.append((score, record))
        scored.sort(key=lambda item: item[0], reverse=True)
        selected = [item[1] for item in scored[:3] if item[0] > 0] or [item[1] for item in scored[:2]]
        answer_parts = []
        sources = []
        for record in selected:
            content = " ".join((record["content"] or "").split())
            answer_parts.append(content[:360])
            sources.append({"title": record["title"], "chunk_id": record["chunk_id"], "page_start": record["page_start"], "page_end": record["page_end"]})
        return {"answer": "根据课程资料，" + "\n\n".join(answer_parts), "sources": sources}
    finally:
        driver.close()


def get_knowledge_relations(course_id: str, approved_only: bool = False, chapter_id: str | None = None) -> list[dict]:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        relation_filter = " AND coalesce(a.status, 'candidate') = 'approved' AND coalesce(b.status, 'candidate') = 'approved'" if approved_only else ""
        if chapter_id:
            relation_match = """
                MATCH (:Course {course_id: $course_id})-[:HAS_DOCUMENT]->(document)-[:IN_CHAPTER]->(:Chapter {chapter_id: $chapter_id})
                MATCH (document)-[:HAS_CHUNK]->(:Chunk)-[:MENTIONS]->(a:KnowledgePoint)
                WITH collect(DISTINCT a) AS chapter_points
                UNWIND chapter_points AS a
                MATCH (a)-[r:INCLUDES|PREREQUISITE_OF|RELATED_TO|GOVERNED_BY]->(b:KnowledgePoint)
                WHERE b IN chapter_points
            """
        else:
            relation_match = """
                MATCH (:Course {course_id: $course_id})-[:HAS_KNOWLEDGE_POINT]->(a:KnowledgePoint)
                MATCH (a)-[r:INCLUDES|PREREQUISITE_OF|RELATED_TO|GOVERNED_BY]->(b:KnowledgePoint)
                WHERE true
            """
        result = driver.execute_query(f"""
            {relation_match}{relation_filter}
            RETURN elementId(r) AS relation_id, a.knowledge_id AS source_id, a.name AS source_name,
                   type(r) AS relation_type, b.knowledge_id AS target_id, b.name AS target_name,
                   r.evidence AS evidence, r.chunk_id AS chunk_id, r.page_start AS page_start,
                   r.page_end AS page_end, r.document_title AS document_title
            ORDER BY source_name, relation_type, target_name
        """, course_id=course_id, chapter_id=chapter_id, database_=settings.neo4j_database)
        return [dict(record) for record in result.records]
    finally:
        driver.close()


def create_knowledge_relation(course_id: str, source_id: str, target_id: str, relation_type: str) -> bool:
    allowed = {"INCLUDES", "PREREQUISITE_OF", "RELATED_TO", "GOVERNED_BY"}
    if relation_type not in allowed:
        return False
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        query = f"""
            MATCH (course:Course {{course_id: $course_id}})-[:HAS_KNOWLEDGE_POINT]->(a:KnowledgePoint {{knowledge_id: $source_id}})
            MATCH (course)-[:HAS_KNOWLEDGE_POINT]->(b:KnowledgePoint {{knowledge_id: $target_id}})
            MERGE (a)-[r:{relation_type}]->(b)
            RETURN count(r) AS count
        """
        result = driver.execute_query(query, course_id=course_id, source_id=source_id, target_id=target_id, database_=settings.neo4j_database)
        return bool(result.records and result.records[0]["count"])
    finally:
        driver.close()


def update_knowledge_relation(relation_id: str, course_id: str, relation_type: str) -> bool:
    allowed = {"INCLUDES", "PREREQUISITE_OF", "RELATED_TO", "GOVERNED_BY"}
    if relation_type not in allowed:
        return False
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        query = f"""
            MATCH (course:Course)-[:HAS_KNOWLEDGE_POINT]->(source:KnowledgePoint)-[old]->(target:KnowledgePoint)
            WHERE course.course_id = $course_id AND elementId(old) = $relation_id
            WITH source, target, old, type(old) AS current_type
            FOREACH (_ IN CASE WHEN current_type = $relation_type THEN [1] ELSE [] END |
                SET old.source = 'manual'
            )
            FOREACH (_ IN CASE WHEN current_type <> $relation_type THEN [1] ELSE [] END |
                MERGE (source)-[replacement:{relation_type}]->(target)
                SET replacement.source = 'manual'
                DELETE old
            )
            RETURN count(*) AS count
        """
        result = driver.execute_query(query, course_id=course_id, relation_id=relation_id,
                                      relation_type=relation_type, database_=settings.neo4j_database)
        return bool(result.records and result.records[0]["count"])
    finally:
        driver.close()


def delete_knowledge_relation(relation_id: str, course_id: str | None = None) -> bool:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        match_clause = "MATCH (course:Course)-[:HAS_KNOWLEDGE_POINT]->(a:KnowledgePoint)-[r]->(b:KnowledgePoint)" if course_id else "MATCH ()-[r]->()"
        course_filter = " AND course.course_id = $course_id" if course_id else ""
        result = driver.execute_query(f"""
            {match_clause}
            WHERE elementId(r) = $relation_id{course_filter}
            DELETE r RETURN count(r) AS count
        """, relation_id=relation_id, course_id=course_id, database_=settings.neo4j_database)
        return bool(result.records and result.records[0]["count"])
    finally:
        driver.close()
