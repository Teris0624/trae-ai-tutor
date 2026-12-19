from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import db, llm, vector_store
from .config import settings


def _location(meta: Dict[str, Any]) -> str:
    page = int(meta.get("page") or 0)
    if meta.get("file_type") == "pdf":
        return f"第{page}页"
    return f"第{page}段组"


def _format(items: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]]]:
    blocks: List[str] = []
    refs: List[Dict[str, Any]] = []
    seen = set()
    for item in items:
        if item["id"] in seen:
            continue
        seen.add(item["id"])
        key = f"S{len(refs) + 1}"
        name = item.get("doc_name") or "资料"
        location = _location(item)
        text = (item.get("text") or "").strip()
        score = item.get("score")
        suffix = f"（相关度 {score:.2f}）" if isinstance(score, float) else ""
        blocks.append(f"[{key}] 《{name}》{location}{suffix}\n{text}")
        refs.append(
            {
                "key": key,
                "chunk_id": item["id"],
                "doc_id": item.get("doc_id"),
                "doc_name": name,
                "location": location,
                "page": item.get("page"),
                "preview": text[:100],
                "score": round(float(score), 3) if isinstance(score, float) else None,
            }
        )
    return "\n\n".join(blocks), refs


def build_context(
    question: str,
    doc_ids: Optional[Sequence[str]] = None,
    top_k: Optional[int] = None,
) -> Tuple[str, List[Dict[str, Any]]]:
    embedding = llm.embed_texts([question])[0]
    hits = vector_store.store.query(
        embedding, top_k=top_k or settings.top_k, doc_ids=doc_ids
    )
    if not hits:
        return "（没有检索到资料片段）", []
    items = []
    for hit in hits:
        meta = hit.get("metadata") or {}
        items.append(
            {
                "id": hit["id"],
                "text": hit.get("text", ""),
                "doc_id": meta.get("doc_id"),
                "doc_name": meta.get("doc_name"),
                "file_type": meta.get("file_type"),
                "page": meta.get("page"),
                "score": hit.get("score"),
            }
        )
    return _format(items)


def sample_context(
    doc_ids: Optional[Sequence[str]] = None, limit: int = 8
) -> Tuple[str, List[Dict[str, Any]]]:
    sql = """
        SELECT c.id, c.text, c.page, c.doc_id, d.filename, d.file_type
        FROM chunks c
        JOIN documents d ON d.id = c.doc_id
        WHERE d.status = 'ready'
    """
    params: List[Any] = []
    if doc_ids:
        placeholders = ",".join("?" for _ in doc_ids)
        sql += f" AND c.doc_id IN ({placeholders})"
        params.extend(doc_ids)
    sql += " ORDER BY RANDOM() LIMIT ?"
    params.append(limit)
    rows = db.fetch_all(sql, tuple(params))
    if not rows:
        return "（没有检索到资料片段）", []
    items = [
        {
            "id": row["id"],
            "text": row["text"],
            "doc_id": row["doc_id"],
            "doc_name": row["filename"],
            "file_type": row["file_type"],
            "page": row["page"],
        }
        for row in rows
    ]
    return _format(items)
