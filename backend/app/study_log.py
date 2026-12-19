"""学习日志：记录每一次学习行为，并按遗忘曲线汇总待复习提示。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from . import db

KIND_LABELS: Dict[str, str] = {
    "chat": "资料答疑",
    "quiz_generate": "生成练习",
    "quiz_submit": "答题判分",
    "summary_save": "总结入库",
    "code_generate": "生成代码题",
    "code_grade": "代码判分",
    "tree_create": "问题树",
    "explorer": "项目探索",
    "web_search": "联网搜索",
}


def log(
    kind: str,
    title: str,
    detail: str = "",
    ref_id: Optional[str] = None,
    doc_id: Optional[str] = None,
    score: Optional[float] = None,
) -> str:
    """写入一条学习日志；任何异常都不应阻断主流程。"""
    log_id = db.new_id("log")
    try:
        db.execute(
            "INSERT INTO study_logs(id, kind, title, detail, ref_id, doc_id, score, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                log_id,
                kind,
                (title or "")[:200],
                (detail or "")[:400],
                ref_id,
                doc_id,
                score,
                db.utc_now(),
            ),
        )
    except Exception:  # 日志失败不影响学习功能
        return ""
    return log_id


def _parse(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def list_logs(limit: int = 100, offset: int = 0) -> List[Dict[str, Any]]:
    rows = db.fetch_all(
        "SELECT id, kind, title, detail, ref_id, doc_id, score, created_at "
        "FROM study_logs ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?",
        (limit, offset),
    )
    for row in rows:
        row["kind_label"] = KIND_LABELS.get(row["kind"], row["kind"])
        stamp = _parse(row.get("created_at"))
        row["local_time"] = stamp.astimezone().strftime("%Y-%m-%d %H:%M") if stamp else ""
        row["local_date"] = stamp.astimezone().strftime("%Y-%m-%d") if stamp else ""
    return rows


def summary(days: int = 7) -> Dict[str, Any]:
    """今日概览 + 近 N 天活动量 + 遗忘曲线待复习数量。"""
    rows = db.fetch_all(
        "SELECT kind, score, created_at FROM study_logs ORDER BY created_at DESC LIMIT 3000"
    )
    today = datetime.now().date()
    today_rows: List[Dict[str, Any]] = []
    weekly: Dict[str, int] = {}

    for row in rows:
        stamp = _parse(row.get("created_at"))
        if not stamp:
            continue
        local_date = stamp.astimezone().date()
        if local_date == today:
            today_rows.append(row)
        if (today - local_date).days < days:
            key = local_date.isoformat()
            weekly[key] = weekly.get(key, 0) + 1

    by_kind: Dict[str, int] = {}
    for row in today_rows:
        by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + 1

    scored = [row["score"] for row in today_rows if row.get("score") is not None]
    avg_score = round(sum(scored) / len(scored), 3) if scored else None

    due_row = db.fetch_one(
        "SELECT COUNT(*) AS count, MIN(due_at) AS next_at FROM review_items "
        "WHERE due_at IS NULL OR due_at <= ?",
        (db.utc_now(),),
    ) or {}
    total_reviews = db.fetch_one("SELECT COUNT(*) AS count FROM review_items") or {}

    week = [
        {"date": key, "count": value}
        for key, value in sorted(weekly.items())
    ]

    return {
        "today": {
            "total": len(today_rows),
            "quiz_count": by_kind.get("quiz_submit", 0),
            "chat_count": by_kind.get("chat", 0),
            "avg_score": avg_score,
            "kinds": [
                {"kind": kind, "label": KIND_LABELS.get(kind, kind), "count": count}
                for kind, count in sorted(by_kind.items(), key=lambda item: -item[1])
            ],
        },
        "week": week,
        "due": {
            "count": int(due_row.get("count") or 0),
            "next_at": due_row.get("next_at"),
            "tracked": int(total_reviews.get("count") or 0),
        },
    }
