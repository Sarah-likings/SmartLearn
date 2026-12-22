"""Teacher-authored diagnostics, separate from self-reported mastery."""
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import HTTPException
from backend.mongo_store import _collection


def collection(name):
    base = _collection()
    if base is None:
        raise HTTPException(503, "测验存储暂时不可用，请稍后重试")
    return base.database[name]


def public_question(question, teacher=False):
    keys = ["question_id", "knowledge_id", "knowledge_name", "prompt", "options"]
    if teacher:
        keys += ["correct_index", "explanation"]
    return {**{key: question[key] for key in keys},
            "purpose": question.get("purpose", "practice"), "difficulty": question.get("difficulty", "medium")}


def grade(question, selected_index):
    if selected_index < 0 or selected_index >= len(question["options"]):
        raise HTTPException(400, "请选择有效选项")
    return {"question_id": question["question_id"], "knowledge_id": question["knowledge_id"],
            "knowledge_name": question["knowledge_name"], "correct": selected_index == question["correct_index"],
            "selected_index": selected_index, "correct_index": question["correct_index"],
            "explanation": question["explanation"]}


def current_evidence(practice, assessment=None):
    attempts = list(practice)
    if assessment and assessment.get("pre"):
        stage = "post" if assessment.get("post") else "pre"
        covered = {q["knowledge_id"] for q in assessment["forms"][stage]}
        cutoff = assessment[stage]["submitted_at"].replace(tzinfo=timezone.utc)
        attempts = [a for a in attempts if a["knowledge_id"] not in covered or a["created_at"].replace(tzinfo=timezone.utc) > cutoff]
        attempts.extend(grade(q, assessment[stage + "_answers"][q["question_id"]]) for q in assessment["forms"][stage])
    return attempts


def diagnose(points, relations, attempts):
    """Latest response per distinct question; descriptive evidence, not a probability."""
    latest = {}
    for attempt in attempts:  # newest first
        latest.setdefault(attempt["question_id"], attempt)
    items = []
    for point in points:
        rows = [r for r in latest.values() if r["knowledge_id"] == point["knowledge_id"]]
        correct = sum(bool(r["correct"]) for r in rows)
        status = "insufficient" if len(rows) < 3 else ("review" if correct / len(rows) < .8 else "supported")
        items.append({"knowledge_id": point["knowledge_id"], "name": point["name"],
                      "questions": len(rows), "correct": correct,
                      "accuracy": round(100 * correct / len(rows), 1) if rows else None, "status": status})
    by_id = {p["knowledge_id"]: p for p in items}
    parents = {key: [] for key in by_id}
    for relation in relations:
        if relation["relation_type"] == "PREREQUISITE_OF" and relation["source_id"] in by_id and relation["target_id"] in by_id:
            parents[relation["target_id"]].append(relation["source_id"])
    recommendations, emitted, visiting = [], set(), set()
    cycle = False

    def visit(key, target):
        nonlocal cycle
        if key in visiting:
            cycle = True
            return
        if key in emitted or by_id[key]["status"] == "supported":
            return
        visiting.add(key)
        for parent in sorted(parents[key]):
            visit(parent, target)
        visiting.remove(key)
        emitted.add(key)
        recommendations.append({**by_id[key], "reason": (
            f"补学目标：{by_id[target]['name']}；这是其前置知识，建议先复习或补测。" if key != target else
            "至少三道不同题目的最新作答正确率低于 80%，建议复习后使用新题验证。")})

    for item in items:
        if item["status"] == "review":
            visit(item["knowledge_id"], item["knowledge_id"])
    return {"items": items, "recommendations": recommendations, "cycle_detected": cycle,
            "rule": "每道题仅取最新作答；少于三道不同题目为证据不足；达到三题后，正确率低于80%建议复习。该规则不是经验证的掌握概率，前置关系仅提供复习线索。"}


def matched_forms(questions):
    """Require identical knowledge/difficulty coverage; reject incomplete forms."""
    forms = {stage: [q for q in questions if q.get("purpose") == stage] for stage in ("pre", "post")}
    from collections import Counter
    coverage = lambda rows: Counter((q["knowledge_id"], q.get("difficulty", "medium")) for q in rows)
    if not 3 <= len(forms["pre"]) <= 500 or coverage(forms["pre"]) != coverage(forms["post"]):
        raise HTTPException(400, "请教师准备至少三道前测题及知识点、难度、题数对应的独立后测题")
    prompts = [q["prompt"].strip() for stage in forms.values() for q in stage]
    if len(set(prompts)) != len(prompts):
        raise HTTPException(400, "前后测题干不能重复，请教师确认使用独立题目")
    practice = {q["prompt"].strip() for q in questions if q.get("purpose", "practice") == "practice"}
    if practice.intersection(prompts):
        raise HTTPException(400, "前后测题干不能与练习题重复")
    return forms
