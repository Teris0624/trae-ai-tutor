from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence

from . import db, llm, retrieval
from .prompts import GRADE_SYSTEM, QUIZ_SYSTEM


def _normalize_question(
    raw: Dict[str, Any], doc_ids: Sequence[str], index: int
) -> Optional[Dict[str, Any]]:
    stem = str(raw.get("stem") or "").strip()
    if not stem:
        return None
    kind = str(raw.get("kind") or "").strip()
    if kind not in ("single_choice", "short_answer"):
        kind = "short_answer"
    options = [str(item).strip() for item in (raw.get("options") or []) if str(item).strip()]
    if kind == "single_choice":
        options = options[:4]
        if len(options) < 2:
            kind = "short_answer"
            options = []
    answer = str(raw.get("answer") or "").strip()
    if not answer:
        return None
    try:
        difficulty = int(raw.get("difficulty") or 2)
    except (TypeError, ValueError):
        difficulty = 2
    difficulty = min(3, max(1, difficulty))
    tags = [str(tag).strip() for tag in (raw.get("tags") or []) if str(tag).strip()][:3]
    return {
        "id": db.new_id("q"),
        "doc_id": doc_ids[0] if len(doc_ids) == 1 else None,
        "kind": kind,
        "stem": stem,
        "options": options,
        "answer": answer,
        "explanation": str(raw.get("explanation") or "").strip(),
        "difficulty": difficulty,
        "tags": tags,
    }


def generate_questions(
    doc_ids: Sequence[str],
    count: int = 5,
    difficulty: int = 2,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> List[Dict[str, Any]]:
    context, _ = retrieval.sample_context(doc_ids, limit=10)
    if context.startswith("（没有检索到资料片段）"):
        raise ValueError("所选资料没有可用片段，请先上传并解析资料")
    system = (
        QUIZ_SYSTEM.replace("{count}", str(count))
        .replace("{difficulty}", str(difficulty))
        .replace("{context}", context)
    )
    raw = llm.chat(
        [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": f"请基于资料出 {count} 道难度为 {difficulty} 的练习题，只输出 JSON。",
            },
        ],
        provider=provider,
        model=model,
        temperature=0.5,
        json_mode=True,
    )
    data = llm.parse_json(raw)
    items = data.get("questions") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise llm.LLMError("出题结果格式不正确")
    questions: List[Dict[str, Any]] = []
    for index, item in enumerate(items[:count]):
        if not isinstance(item, dict):
            continue
        normalized = _normalize_question(item, doc_ids, index)
        if normalized:
            questions.append(normalized)
    if not questions:
        raise llm.LLMError("没有生成有效题目，请重试")
    now = db.utc_now()
    with db.connect() as conn:
        conn.executemany(
            "INSERT INTO questions(id, doc_id, kind, stem, options, answer, explanation, "
            "difficulty, tags, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    question["id"],
                    question["doc_id"],
                    question["kind"],
                    question["stem"],
                    json.dumps(question["options"], ensure_ascii=False),
                    question["answer"],
                    question["explanation"],
                    question["difficulty"],
                    json.dumps(question["tags"], ensure_ascii=False),
                    now,
                )
                for question in questions
            ],
        )
    return questions


def get_question(question_id: str) -> Optional[Dict[str, Any]]:
    row = db.fetch_one("SELECT * FROM questions WHERE id = ?", (question_id,))
    if not row:
        return None
    row["options"] = json.loads(row["options"] or "[]")
    row["tags"] = json.loads(row["tags"] or "[]")
    return row


def list_questions(doc_id: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    if doc_id:
        rows = db.fetch_all(
            "SELECT * FROM questions WHERE doc_id = ? ORDER BY created_at DESC LIMIT ?",
            (doc_id, limit),
        )
    else:
        rows = db.fetch_all(
            "SELECT * FROM questions ORDER BY created_at DESC LIMIT ?", (limit,)
        )
    for row in rows:
        row["options"] = json.loads(row["options"] or "[]")
        row["tags"] = json.loads(row["tags"] or "[]")
    return rows


def _quality(score: float) -> int:
    if score >= 0.9:
        return 5
    if score >= 0.75:
        return 4
    if score >= 0.6:
        return 3
    if score >= 0.4:
        return 2
    return 1


def update_review(question_id: str, score: float) -> Dict[str, Any]:
    """轻量 SM-2：质量分映射 + ease/interval/repetitions/lapses 更新。"""
    quality = _quality(score)
    row = db.fetch_one(
        "SELECT * FROM review_items WHERE question_id = ?", (question_id,)
    )
    if row:
        ease = float(row["ease"])
        interval = int(row["interval"])
        repetitions = int(row["repetitions"])
        lapses = int(row["lapses"])
    else:
        ease, interval, repetitions, lapses = 2.5, 0, 0, 0

    if quality < 3:
        repetitions = 0
        interval = 1
        lapses += 1
    else:
        if repetitions == 0:
            interval = 1
        elif repetitions == 1:
            interval = 6
        else:
            interval = max(1, round(interval * ease))
        repetitions += 1

    ease = max(
        1.3, ease + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    )
    due_at = (
        datetime.now(timezone.utc) + timedelta(days=interval)
    ).isoformat(timespec="seconds")
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO review_items(question_id, ease, interval, repetitions, lapses, "
            "due_at, last_quality, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(question_id) DO UPDATE SET ease=excluded.ease, "
            "interval=excluded.interval, repetitions=excluded.repetitions, "
            "lapses=excluded.lapses, due_at=excluded.due_at, "
            "last_quality=excluded.last_quality, updated_at=excluded.updated_at",
            (
                question_id,
                ease,
                interval,
                repetitions,
                lapses,
                due_at,
                quality,
                db.utc_now(),
            ),
        )
    return {
        "ease": round(ease, 2),
        "interval": interval,
        "repetitions": repetitions,
        "lapses": lapses,
        "due_at": due_at,
        "quality": quality,
    }


def grade_and_record(
    question: Dict[str, Any],
    user_answer: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    answer = (user_answer or "").strip()
    key_points: List[str] = []
    if question["kind"] == "single_choice":
        expected = question["answer"].strip().upper()[:1]
        actual = answer.upper()[:1]
        correct = expected == actual
        score = 1.0 if correct else 0.0
        feedback = (
            f"回答正确，选 {actual}。"
            if correct
            else f"回答不正确，正确答案是 {expected}。"
        )
        if question.get("explanation"):
            feedback += f" 解析：{question['explanation']}"
    else:
        system = (
            GRADE_SYSTEM.replace("{stem}", question["stem"])
            .replace("{answer}", question.get("answer") or "")
            .replace("{explanation}", question.get("explanation") or "无")
        )
        raw = llm.chat(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": f"学生作答：{answer}"},
            ],
            provider=provider,
            model=model,
            temperature=0.1,
            json_mode=True,
        )
        data = llm.parse_json(raw)
        try:
            score = float(data.get("score", 0))
        except (TypeError, ValueError):
            score = 0.0
        score = min(1.0, max(0.0, score))
        correct = bool(data.get("correct", score >= 0.6))
        feedback = str(data.get("feedback") or "").strip()
        key_points = [str(point) for point in (data.get("key_points") or [])][:5]

    with db.connect() as conn:
        conn.execute(
            "INSERT INTO attempts(id, question_id, user_answer, score, correct, feedback, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                db.new_id("att"),
                question["id"],
                answer,
                score,
                1 if correct else 0,
                feedback,
                db.utc_now(),
            ),
        )
    schedule = update_review(question["id"], score)
    return {
        "question_id": question["id"],
        "score": round(score, 3),
        "correct": correct,
        "feedback": feedback,
        "key_points": key_points,
        "reference_answer": question.get("answer"),
        "schedule": schedule,
    }


def due_reviews(limit: int = 20) -> List[Dict[str, Any]]:
    rows = db.fetch_all(
        """
        SELECT r.*, q.stem, q.kind, q.options, q.answer, q.explanation, q.difficulty, q.tags
        FROM review_items r
        JOIN questions q ON q.id = r.question_id
        WHERE r.due_at IS NULL OR r.due_at <= ?
        ORDER BY r.due_at ASC
        LIMIT ?
        """,
        (db.utc_now(), limit),
    )
    for row in rows:
        row["options"] = json.loads(row["options"] or "[]")
        row["tags"] = json.loads(row["tags"] or "[]")
    return rows


def wrongbook(limit: int = 50) -> List[Dict[str, Any]]:
    rows = db.fetch_all(
        """
        SELECT r.*, q.stem, q.kind, q.options, q.answer, q.explanation, q.difficulty, q.tags
        FROM review_items r
        JOIN questions q ON q.id = r.question_id
        WHERE r.lapses > 0
        ORDER BY r.updated_at DESC
        LIMIT ?
        """,
        (limit,),
    )
    for row in rows:
        row["options"] = json.loads(row["options"] or "[]")
        row["tags"] = json.loads(row["tags"] or "[]")
    return rows
