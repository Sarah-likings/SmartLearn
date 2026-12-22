import hashlib
import json
import math
import socket
import re
import urllib.error
import urllib.request
from urllib.parse import urlsplit, urlunsplit
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError

from backend.config import get_settings
from backend.database import extract_demo_knowledge, get_course_chunks
from backend.mongo_store import get_knowledge_detail, save_knowledge_detail


ALLOWED_POINT_TYPES = {"概念", "技术", "方法", "领域", "原则", "风险"}
ALLOWED_RELATIONS = {"INCLUDES", "PREREQUISITE_OF", "RELATED_TO", "GOVERNED_BY"}
EMBEDDING_BATCH_SIZE = 20
EXTRACTION_WORKERS = 2
SUPPLEMENTAL_POINTS = [
    ("人工智能", "领域"), ("机器学习", "技术"), ("深度学习", "技术"), ("神经网络", "技术"),
    ("算法", "方法"), ("数据集", "概念"), ("训练集", "概念"), ("测试集", "概念"),
    ("监督学习", "方法"), ("无监督学习", "方法"), ("强化学习", "方法"), ("分类", "方法"),
    ("回归", "方法"), ("聚类", "方法"), ("特征工程", "方法"), ("模型训练", "技术"),
    ("模型评估", "方法"), ("准确率", "概念"), ("损失函数", "概念"), ("梯度下降", "方法"),
    ("自然语言处理", "技术"), ("计算机视觉", "技术"), ("知识图谱", "技术"), ("专家系统", "技术"),
    ("人工智能伦理", "领域"), ("隐私保护", "原则"), ("算法偏见", "风险"), ("可解释性", "原则"),
    ("数据安全", "原则"), ("智能体", "概念"), ("生成式人工智能", "技术"),
]


def _knowledge_id(course_id: str, name: str) -> str:
    digest = hashlib.sha1(f"{course_id}:{name.strip()}".encode("utf-8")).hexdigest()[:12]
    return f"kp-ai-{digest}"


def _clean_json(content: str) -> dict:
    text = content.strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.IGNORECASE | re.DOTALL).strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text
        if text.endswith("```"):
            text = text[:-3]
    text = text.strip()
    if not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            text = text[start:end + 1]
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("模型返回的结果不是 JSON 对象")
    return parsed


def _confidence(value: object, default: float = 0.7) -> float:
    try:
        return max(0.0, min(float(value), 1.0))
    except (TypeError, ValueError):
        return default


def _call_chat_completion(messages: list[dict], temperature: float) -> dict:
    settings = get_settings()
    if "11434" in settings.llm_base_url and settings.llm_base_url.startswith("http://"):
        base = urlsplit(settings.llm_base_url)
        endpoint = urlunsplit((base.scheme, base.netloc, "/api/chat", "", ""))
        request = urllib.request.Request(
            endpoint,
            data=json.dumps({
                "model": settings.llm_model,
                "messages": messages,
                "stream": False,
                "think": False,
                "format": "json",
                "options": {"temperature": temperature, "num_predict": 1800, "num_ctx": 4096},
                "keep_alive": "10m",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=settings.llm_timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
            content = payload.get("message", {}).get("content")
            if not content:
                raise RuntimeError("本地模型返回内容为空")
            return {"choices": [{"message": {"content": content}}]}
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError(f"本地模型调用失败：{exc}") from exc

    endpoint = f"{settings.llm_base_url.rstrip('/')}/chat/completions"
    base_payload = {
        "model": settings.llm_model,
        "temperature": temperature,
        "think": False,
        "max_tokens": 1400,
        "messages": messages,
    }

    def send(payload: dict) -> dict:
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {settings.llm_api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=settings.llm_timeout_seconds) as response:
            return json.loads(response.read().decode("utf-8"))

    try:
        payload = dict(base_payload)
        payload["response_format"] = {"type": "json_object"}
        return send(payload)
    except urllib.error.HTTPError as exc:
        if exc.code not in {400, 403, 404, 422}:
            raise
        try:
            return send(base_payload)
        except urllib.error.HTTPError as retry_exc:
            raise RuntimeError(f"模型调用失败：HTTP {retry_exc.code}") from retry_exc


def _extract_from_chunk(content: str, title: str) -> dict:
    # Skip known closing slides, while retaining short but meaningful headings.
    if not content.strip() or re.sub(r"[\s.!！。]+", "", content).casefold() in {"end", "theend", "谢谢", "感谢观看", "谢谢观看", "thankyou"}:
        return {"points": [], "relations": []}
    prompt = f"""
你是课程知识图谱构建专家。请从下面的课程资料片段中提取知识点和知识点之间的关系。
只输出合法 JSON，不要输出 Markdown 或解释文字。

输出格式：
{{
  "points": [{{"name": "知识点名称", "type": "概念|技术|方法|领域|原则|风险", "confidence": 0.0, "evidence": "逐字引用本片段中的原文", "summary": "一句话摘要", "explanation": "面向学生的解释", "key_points": ["关键点1", "关键点2"], "examples": ["资料中的例子"]}}],
  "relations": [{{"source": "起点知识点名称", "target": "终点知识点名称", "type": "INCLUDES|PREREQUISITE_OF|RELATED_TO|GOVERNED_BY", "confidence": 0.0, "evidence": "直接支持关系类型和方向的原文"}}]
}}

要求：
1. 只提取本片段明确支持的内容，不依据常识补全；每项 evidence 必须逐字引用本片段连续原文。
2. 每个片段最多提取 6 个知识点，不设最低数量；标题、封底或没有知识内容时返回空数组。
3. INCLUDES 表示整体包含部分；PREREQUISITE_OF 仅表示原文明确的先学后学关系，不能由并列、共同出现或工程依赖推断；RELATED_TO 表示原文明示关联；GOVERNED_BY 表示受原则约束。不确定的类型或方向不要输出。关系 evidence 必须支持两个端点及其联系。
4. 每个知识点补充简洁摘要、解释、关键要点和资料中的例子；没有例子时返回空数组。
 5. 知识点名称要简短、稳定、适合在图谱节点中展示。
 6. confidence 取 0 到 1 之间的小数。

资料标题：{title}
资料片段：
{content}
"""
    try:
        payload = _call_chat_completion([
            {"role": "system", "content": "你只返回符合要求的 JSON。"},
            {"role": "user", "content": prompt},
        ], 0.1)
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, RuntimeError) as exc:
        raise RuntimeError(f"模型调用失败：{exc}") from exc
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("模型返回格式不正确") from exc
    try:
        return _clean_json(content)
    except (json.JSONDecodeError, ValueError) as exc:
        raise RuntimeError("模型返回的内容不是合法 JSON") from exc


def _extract_chunk_result(chunk: dict) -> tuple[dict, dict]:
    return chunk, _extract_from_chunk(chunk["content"], chunk["document_title"])


def _normalise_result(result: dict, content: str | None = None) -> tuple[list[dict], list[dict]]:
    def evidence_for(item):
        evidence = str(item.get("evidence", "")).strip()
        normalise = lambda text: re.sub(r"\s+", "", text)
        if content is not None and (not evidence or normalise(evidence) not in normalise(content)):
            return None
        return evidence

    points = []
    names = set()
    for item in result.get("points", []):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        point_type = str(item.get("type", "概念")).strip()
        evidence = evidence_for(item)
        if evidence is None or not name or name in names:
            continue
        names.add(name)
        key_points = item.get("key_points", [])
        examples = item.get("examples", [])
        if not isinstance(key_points, list):
            key_points = [str(key_points)] if key_points else []
        if not isinstance(examples, list):
            examples = [str(examples)] if examples else []
        points.append({
            "name": name[:100],
            "evidence": evidence,
            "type": point_type if point_type in ALLOWED_POINT_TYPES else "概念",
            "confidence": _confidence(item.get("confidence", 0.7)),
            "summary": str(item.get("summary", "")).strip()[:500],
            "explanation": str(item.get("explanation", item.get("description", ""))).strip()[:3000],
            "key_points": [str(value).strip()[:300] for value in key_points if str(value).strip()][:8],
            "examples": [str(value).strip()[:500] for value in examples if str(value).strip()][:5],
        })

    relations = []
    for item in result.get("relations", []):
        if not isinstance(item, dict):
            continue
        source = str(item.get("source", "")).strip()
        target = str(item.get("target", "")).strip()
        relation_type = str(item.get("type", "")).strip()
        evidence = evidence_for(item)
        if content is not None and evidence is not None:
            compact = re.sub(r"\s+", "", evidence)
            if re.sub(r"\s+", "", source) not in compact or re.sub(r"\s+", "", target) not in compact:
                continue
            # Necessary evidence cue, not a proof of semantic correctness or direction.
            if relation_type == "PREREQUISITE_OF" and not any(cue in compact for cue in ("先学习", "先掌握", "前置知识", "学习前提", "prerequisite")):
                continue
        if evidence is not None and source in names and target in names and source != target and relation_type in ALLOWED_RELATIONS:
            relations.append({
                "evidence": evidence,
                "source": source,
                "target": target,
                "type": relation_type,
                "confidence": _confidence(item.get("confidence", 0.7)),
            })
    return points, relations


def _supplement_extracted_points(chunks: list[dict], extracted: list[tuple[dict, dict]]) -> list[tuple[dict, dict]]:
    existing = {point["name"] for _, result in extracted for point in _normalise_result(result)[0]}
    if len(existing) >= 20:
        return extracted
    supplemented = list(extracted)
    for name, point_type in SUPPLEMENTAL_POINTS:
        if name in existing:
            continue
        source_chunk = next((chunk for chunk in chunks if name in (chunk.get("content") or "")), None)
        if source_chunk is None:
            continue
        supplemented.append((source_chunk, {
            "points": [{
                "name": name,
                "type": point_type,
                "confidence": 0.65,
                "summary": f"课程资料中出现的{ name }相关知识点。",
                "explanation": (source_chunk.get("content") or "")[:800],
                "key_points": [],
                "examples": [],
            }],
            "relations": [],
        }))
        existing.add(name)
        if len(existing) >= 20:
            break
    return supplemented


def _save_extraction(course_id: str, chunks: list[dict], extracted: list[tuple[dict, dict]]) -> dict[str, int | str]:
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    point_ids: dict[str, str] = {}
    created_points = 0
    created_mentions = 0
    created_relations = 0
    details: dict[str, dict] = {}
    try:
        for chunk, result in extracted:
            points, relations = _normalise_result(result, chunk["content"])
            for point in points:
                knowledge_id = point_ids.setdefault(point["name"], _knowledge_id(course_id, point["name"]))
                detail = details.setdefault(point["name"], {
                    "name": point["name"], "type": point["type"], "summary": point["summary"],
                    "explanation": point["explanation"], "key_points": [], "examples": [], "source_chunks": [],
                })
                if point["summary"] and not detail["summary"]:
                    detail["summary"] = point["summary"]
                if point["explanation"] and len(point["explanation"]) > len(detail["explanation"]):
                    detail["explanation"] = point["explanation"]
                detail["key_points"] = list(dict.fromkeys(detail["key_points"] + point["key_points"]))[:8]
                detail["examples"] = list(dict.fromkeys(detail["examples"] + point["examples"]))[:5]
                detail["source_chunks"].append({
                    "chunk_id": chunk["chunk_id"], "title": chunk["document_title"],
                    "page_start": chunk.get("page_start"), "page_end": chunk.get("page_end"),
                    "evidence": point["evidence"],
                })
                record = driver.execute_query("""
                    MATCH (course:Course {course_id: $course_id})
                    MERGE (point:KnowledgePoint {knowledge_id: $knowledge_id})
                    ON CREATE SET point.created_at = datetime()
                    SET point.name = $name, point.type = $point_type,
                        point.status = 'candidate',
                        point.confidence = $confidence,
                        point.source = 'llm-extraction'
                    MERGE (course)-[:HAS_KNOWLEDGE_POINT]->(point)
                    WITH point
                    MATCH (chunk:Chunk {chunk_id: $chunk_id})
                    MERGE (chunk)-[mention:MENTIONS]->(point)
                    SET mention.confidence = $confidence, mention.source = 'llm-extraction', mention.evidence = $evidence
                    RETURN count(point) AS count
                """, course_id=course_id, knowledge_id=knowledge_id, name=point["name"],
                    point_type=point["type"], confidence=point["confidence"], chunk_id=chunk["chunk_id"], evidence=point["evidence"],
                    database_=settings.neo4j_database)
                if record.records and record.records[0]["count"]:
                    created_points += 1
                    created_mentions += 1
        for chunk, result in extracted:
            _, relations = _normalise_result(result, chunk["content"])
            for relation in relations:
                source_id = point_ids.get(relation["source"])
                target_id = point_ids.get(relation["target"])
                if not source_id or not target_id:
                    continue
                record = driver.execute_query(f"""
                    MATCH (source:KnowledgePoint {{knowledge_id: $source_id}}),
                          (target:KnowledgePoint {{knowledge_id: $target_id}})
                    MERGE (source)-[relation:{relation['type']}]->(target)
                    SET relation.confidence = $confidence, relation.source = 'llm-extraction',
                        relation.evidence = $evidence, relation.chunk_id = $chunk_id,
                        relation.page_start = $page_start, relation.page_end = $page_end,
                        relation.document_title = $document_title
                    RETURN count(relation) AS count
                """, source_id=source_id, target_id=target_id,
                    confidence=relation["confidence"], evidence=relation["evidence"], chunk_id=chunk["chunk_id"],
                    page_start=chunk.get("page_start"), page_end=chunk.get("page_end"),
                    document_title=chunk["document_title"], database_=settings.neo4j_database)
                if record.records and record.records[0]["count"]:
                    created_relations += 1
        for name, detail in details.items():
            if not detail["summary"] and detail["source_chunks"]:
                detail["summary"] = f"本知识点来自课程资料《{detail['source_chunks'][0]['title']}》。"
            if not detail["explanation"]:
                detail["explanation"] = detail["summary"]
            save_knowledge_detail(course_id, point_ids[name], detail)
        result = {
            "mode": "llm",
            "knowledge_points": len(point_ids),
            "mentions": created_mentions,
            "relations": created_relations,
        }
        if len(point_ids) < 20:
            result["warning"] = "本次抽取少于 20 个有原文引用的候选知识点，请按资料实际内容复核，不应凑数。"
        return result
    finally:
        driver.close()


def extract_course_knowledge(
    course_id: str,
    chapter_id: str | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
) -> dict[str, int | str]:
    settings = get_settings()
    chunks = get_course_chunks(course_id, chapter_id)
    if not chunks:
        return {"mode": "none", "knowledge_points": 0, "mentions": 0, "relations": 0}
    if not settings.llm_api_key:
        return {"mode": "unavailable", "knowledge_points": 0, "mentions": 0, "relations": 0,
                "warning": "未配置模型服务，未写入演示数据；预置演示请使用课堂演示入口。"}

    try:
        worker_count = min(EXTRACTION_WORKERS, len(chunks))
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            extracted = []
            for completed, item in enumerate(executor.map(_extract_chunk_result, chunks), start=1):
                extracted.append(item)
                if progress_callback:
                    progress_callback(completed, len(chunks))
        return _save_extraction(course_id, chunks, extracted)
    except RuntimeError as exc:
        reason = "模型输出格式错误" if "模型返回的内容不是合法 JSON" in str(exc) or "模型返回格式不正确" in str(exc) else "模型服务暂时不可用"
        return {"mode": "failed", "knowledge_points": 0, "mentions": 0, "relations": 0,
                "warning": f"{reason}，本次未写入演示数据：{exc}"}



def summarize_knowledge_detail(course_id: str, knowledge_id: str) -> dict:
    detail = get_knowledge_detail(course_id, knowledge_id)
    if not detail:
        raise RuntimeError("该知识点暂无可整理的详细内容")
    prompt = f"""
请把下面的课程知识点内容整理成适合学生阅读的简洁中文，不要编造资料之外的信息，只返回合法 JSON。

输出格式：
{{
  "summary": "不超过 80 字的一句话总结",
  "explanation": "不超过 180 字的通俗解释",
  "key_points": ["最多 5 条关键点"],
  "examples": ["最多 3 个例子"]
}}

知识点：{detail.get('name', '')}
原始摘要：{detail.get('summary', '')}
原始解释：{detail.get('explanation', '')}
关键点：{json.dumps(detail.get('key_points', []), ensure_ascii=False)}
例子：{json.dumps(detail.get('examples', []), ensure_ascii=False)}
"""
    try:
        payload = _call_chat_completion([
            {"role": "system", "content": "你是课程内容编辑，只返回符合要求的 JSON。"},
            {"role": "user", "content": prompt},
        ], 0.1)
        result = _clean_json(payload["choices"][0]["message"]["content"])
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, RuntimeError, KeyError, IndexError, TypeError, json.JSONDecodeError, ValueError) as exc:
        raise RuntimeError(f"AI 整理失败：{exc}") from exc
    cleaned = {
        **detail,
        "summary": str(result.get("summary") or detail.get("summary") or "").strip(),
        "explanation": str(result.get("explanation") or detail.get("explanation") or "").strip(),
        "key_points": [str(item).strip() for item in result.get("key_points", []) if str(item).strip()][:5],
        "examples": [str(item).strip() for item in result.get("examples", []) if str(item).strip()][:3],
    }
    if not save_knowledge_detail(course_id, knowledge_id, cleaned):
        raise RuntimeError("详细内容存储失败，请检查 MongoDB")
    cleaned["storage"] = "mongodb"
    return cleaned


def _valid_embedding(vector, dimensions=0):
    return (isinstance(vector, list) and bool(vector) and (not dimensions or len(vector) == dimensions)
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in vector)
            and any(v != 0 for v in vector))


def _embedding_signature(settings):
    return hashlib.sha256(json.dumps([settings.llm_base_url.rstrip('/'), settings.embedding_model,
                                    settings.embedding_dimensions]).encode()).hexdigest()


def _call_embeddings(texts: list[str]) -> list[list[float]]:
    settings = get_settings()
    vectors = []
    try:
        for offset in range(0, len(texts), EMBEDDING_BATCH_SIZE):
            batch = texts[offset:offset + EMBEDDING_BATCH_SIZE]
            request_body = json.dumps({
                "model": settings.embedding_model,
                "input": batch,
            }).encode("utf-8")
            request = urllib.request.Request(
                f"{settings.llm_base_url.rstrip('/')}/embeddings",
                data=request_body,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {settings.llm_api_key}",
                },
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=settings.llm_timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
            items = sorted(payload["data"], key=lambda item: item["index"])
            batch_vectors = [item["embedding"] for item in items]
            if [item['index'] for item in items] != list(range(len(batch))):
                raise ValueError("返回向量数量或顺序不正确")
            dimensions = getattr(settings, 'embedding_dimensions', 0)
            if not all(_valid_embedding(v, dimensions) for v in batch_vectors):
                raise ValueError("返回向量无效或维度与配置不一致")
            vectors.extend(batch_vectors)
        return vectors
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise RuntimeError(f"向量模型 {settings.embedding_model} 未安装或向量接口地址不正确（404）") from exc
        raise RuntimeError(f"向量服务返回错误（HTTP {exc.code}）") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise RuntimeError("向量服务请求超时，请稍后重试") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("无法连接向量服务，请检查服务是否启动") from exc
    except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValueError) as exc:
        raise RuntimeError(f"向量模型调用失败：{exc}") from exc


def _save_chunk_embeddings(embeddings: dict[str, list[float]], text_hashes: dict[str, str]) -> None:
    if not embeddings:
        return
    settings = get_settings()
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_username, settings.neo4j_password))
    try:
        for chunk_id, embedding in embeddings.items():
            driver.execute_query("""
                MATCH (chunk:Chunk {chunk_id: $chunk_id})
                SET chunk.embedding = $embedding, chunk.embedding_model = $model,
                    chunk.embedding_dimensions = $dimensions, chunk.embedding_signature = $signature,
                    chunk.embedding_text_hash = $text_hash
            """, chunk_id=chunk_id, embedding=embedding, model=settings.embedding_model,
                dimensions=len(embedding), signature=_embedding_signature(settings),
                text_hash=text_hashes[chunk_id], database_=settings.neo4j_database)
    finally:
        driver.close()


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = sum(value * value for value in left) ** 0.5
    right_norm = sum(value * value for value in right) ** 0.5
    return dot / (left_norm * right_norm) if left_norm and right_norm else 0.0


def _lexical_chunks(chunks: list[dict], question: str, limit: int = 5) -> list[dict]:
    terms = re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{2,}", question.lower())
    scored = []
    for chunk in chunks:
        content = (chunk["content"] or "").lower()
        score = sum(content.count(term) for term in terms)
        scored.append((score, chunk))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in scored[:limit] if item[0] > 0] or [item[1] for item in scored[:3]]


def _semantic_chunks(chunks: list[dict], question: str) -> tuple[list[dict], str | None]:
    settings = get_settings()
    try:
        signature = _embedding_signature(settings)
        hashes = {c['chunk_id']: hashlib.sha256(c['content'].encode()).hexdigest() for c in chunks}
        missing = [c for c in chunks if not (_valid_embedding(c.get('embedding'), settings.embedding_dimensions)
                   and c.get('embedding_signature') == signature
                   and c.get('embedding_model') == settings.embedding_model
                   and c.get('embedding_text_hash') == hashes[c['chunk_id']])]
        question_vector = _call_embeddings([question])[0]
        cache_warning = None
        if missing:
            vectors = _call_embeddings([chunk["content"] for chunk in missing])
            generated = {chunk["chunk_id"]: vector for chunk, vector in zip(missing, vectors)}
            for chunk in missing:
                chunk.update(embedding=generated[chunk['chunk_id']], embedding_model=settings.embedding_model,
                             embedding_dimensions=settings.embedding_dimensions, embedding_signature=signature,
                             embedding_text_hash=hashes[chunk['chunk_id']])
            try:
                _save_chunk_embeddings(generated, hashes)
            except (DriverError, Neo4jError):
                cache_warning = '向量缓存暂未保存，本次仍使用语义检索；下次将重新生成缓存。'
        scored = [(_cosine_similarity(question_vector, chunk.get("embedding", [])), chunk) for chunk in chunks]
        scored.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in scored[:5]], cache_warning
    except RuntimeError as exc:
        return _lexical_chunks(chunks, question), f'向量检索不可用，已降级为关键词检索：{exc}'


def answer_course_question(course_id: str, question: str, chapter_id: str | None = None) -> dict:
    settings = get_settings()
    chunks = get_course_chunks(course_id, chapter_id)
    if not settings.llm_api_key:
        from backend.database import ask_course_question

        result = ask_course_question(course_id, question, chapter_id)
        result["mode"] = "keyword-demo"
        result["warning"] = "未配置 LLM_API_KEY，当前使用关键词检索回答。"
        return result
    if not chunks:
        return {"answer": "当前课程还没有可用于问答的资料。", "sources": [], "mode": "llm"}

    selected, retrieval_warning = _semantic_chunks(chunks, question)
    context = "\n\n".join(
        f"[{chunk['chunk_id']}] 文档：{chunk['document_title']}\n{chunk['content']}"
        for chunk in selected
    )
    prompt = f"""
你是课程学习助手。请严格依据给定课程资料回答问题，不要补充资料中没有的事实。
若资料不足以回答，请明确回答“资料未说明”，source_chunk_ids 必须为空数组。只引用实际支持答案的片段，不要列出全部检索片段。
只输出合法 JSON，不要输出 Markdown 或解释文字。

输出格式：
{{"answer": "简洁、准确、适合学生理解的回答", "source_chunk_ids": ["资料片段ID"]}}

问题：{question}

课程资料：
{context}
"""
    try:
        payload = _call_chat_completion([
            {"role": "system", "content": "你只返回符合要求的 JSON。"},
            {"role": "user", "content": prompt},
        ], 0.2)
        content = payload["choices"][0]["message"]["content"]
        result = _clean_json(content)
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, KeyError, IndexError, TypeError, json.JSONDecodeError, ValueError) as exc:
        raise RuntimeError(f"问答模型调用失败：{exc}") from exc

    selected_by_id = {chunk["chunk_id"]: chunk for chunk in selected}
    source_ids = result.get("source_chunk_ids", [])
    sources = [
        {"title": selected_by_id[source_id]["document_title"], "chunk_id": source_id, "page_start": selected_by_id[source_id].get("page_start"), "page_end": selected_by_id[source_id].get("page_end")}
        for source_id in source_ids
        if source_id in selected_by_id
    ]
    response = {"answer": str(result.get("answer", "模型没有返回有效回答。")), "sources": sources, "mode": "llm-rag"}
    if retrieval_warning:
        response["warning"] = retrieval_warning
    return response
