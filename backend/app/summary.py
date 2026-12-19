"""对话总结：把整段会话提炼成知识点，并可写入知识库参与后续检索。"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from . import db, ingest, llm, vector_store
from .config import settings

logger = logging.getLogger(__name__)

MAX_MESSAGES = 60
MAX_CHARS_PER_MESSAGE = 1200

SYSTEM_PROMPT = "你是学习助教，擅长把一段学习对话提炼成可复习、可检索的知识点。"

USER_PROMPT = """下面是一段学习对话记录（用户与 AI 助教）。请提炼其中真正讨论过的知识点。

要求：
1. 只总结对话里出现过的内容，不要补充对话之外的知识；
2. 每个知识点用一句可独立理解的完整句子表述，保留关键定义、公式、步骤或结论；
3. 如果对话里出现过资料引用（如 [S1]、《文件名》第 3 页），在 detail 中保留；
4. 只输出 JSON，不要任何额外文字。

JSON 结构：
{{
  "title": "不超过 20 字的主题",
  "summary": "80~150 字的整体概括",
  "points": [{{"point": "知识点", "detail": "补充说明，可为空字符串"}}],
  "keywords": ["关键词"]
}}

对话记录：
{transcript}
"""


def _load_messages(session_id: str) -> List[Dict[str, Any]]:
    return db.fetch_all(
        "SELECT role, content, created_at FROM messages WHERE session_id = ? "
        "ORDER BY rowid ASC",
        (session_id,),
    )


def _build_transcript(messages: List[Dict[str, Any]]) -> tuple[str, bool]:
    picked = messages[-MAX_MESSAGES:]
    lines: List[str] = []
    for message in picked:
        text = (message.get("content") or "").strip()
        if not text:
            continue
        if len(text) > MAX_CHARS_PER_MESSAGE:
            text = text[:MAX_CHARS_PER_MESSAGE] + "…"
        role = "用户" if message.get("role") == "user" else "助教"
        lines.append(f"{role}：{text}")
    return "\n\n".join(lines), len(messages) > MAX_MESSAGES


def _normalize(data: Any) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise llm.LLMError("模型返回的总结格式不正确")

    title = str(data.get("title") or "").strip()[:40]
    summary_text = str(data.get("summary") or "").strip()

    points: List[Dict[str, str]] = []
    for item in data.get("points") or []:
        if isinstance(item, str) and item.strip():
            points.append({"point": item.strip(), "detail": ""})
        elif isinstance(item, dict):
            point = str(item.get("point") or item.get("title") or "").strip()
            detail = str(item.get("detail") or item.get("desc") or "").strip()
            if point:
                points.append({"point": point, "detail": detail})

    keywords = [
        str(word).strip()
        for word in (data.get("keywords") or [])
        if isinstance(word, str) and word.strip()
    ][:8]

    if not points and not summary_text:
        raise llm.LLMError("模型没有返回有效知识点，请重试")

    return {
        "title": title,
        "summary": summary_text,
        "points": points,
        "keywords": keywords,
    }


def render_markdown(
    title: str,
    summary_text: str,
    points: List[Dict[str, str]],
    keywords: List[str],
    session_id: str,
) -> str:
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    parts: List[str] = [f"# {title}", "", f"> 来源：对话总结 · 会话 {session_id} · {stamp}", ""]
    if summary_text:
        parts.extend([summary_text, ""])
    if points:
        parts.append("## 知识点")
        for index, item in enumerate(points, start=1):
            parts.append(f"{index}. **{item['point']}**")
            if item["detail"]:
                parts.append(f"   {item['detail']}")
        parts.append("")
    if keywords:
        parts.extend(["## 关键词", "、".join(keywords), ""])
    return "\n".join(parts).strip() + "\n"


def summarize_session(
    session_id: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """总结整段会话，返回结构化知识点与可入库的 Markdown 正文。"""
    session = db.fetch_one("SELECT id, title FROM sessions WHERE id = ?", (session_id,))
    if not session:
        raise LookupError("会话不存在")

    messages = _load_messages(session_id)
    if not messages:
        raise LookupError("当前会话还没有对话内容可以总结")

    transcript, truncated = _build_transcript(messages)
    if not transcript.strip():
        raise LookupError("当前会话没有可总结的文本内容")

    raw = llm.chat(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": USER_PROMPT.format(transcript=transcript)},
        ],
        provider=provider,
        model=model,
        temperature=0.2,
        json_mode=True,
    )
    data = _normalize(llm.parse_json(raw))

    title = data["title"] or (session.get("title") or "学习对话总结")
    title = title.strip()[:40]
    content = render_markdown(
        title, data["summary"], data["points"], data["keywords"], session_id
    )

    return {
        "session_id": session_id,
        "title": title,
        "summary": data["summary"],
        "points": data["points"],
        "keywords": data["keywords"],
        "content": content,
        "message_count": len(messages),
        "truncated": truncated,
    }


def save_as_document(
    title: str,
    content: str,
    session_id: Optional[str] = None,
) -> Dict[str, Any]:
    """把总结正文写入知识库：生成一条 note 类型文档并完成切分与向量入库。"""
    body = (content or "").strip()
    if not body:
        raise ValueError("总结内容为空，无法加入知识库")

    name = (title or "学习对话总结").strip()[:40]
    doc_id = db.new_id("doc")
    filename = f"对话总结-{name}-{datetime.now().strftime('%Y%m%d%H%M')}.md"
    dest = settings.uploads_dir / f"{doc_id}.md"
    dest.write_text(body, encoding="utf-8")
    size = dest.stat().st_size

    db.execute(
        "INSERT INTO documents(id, filename, file_type, path, size, status, "
        "chunk_count, created_at) VALUES (?, ?, 'note', ?, ?, 'processing', 0, ?)",
        (doc_id, filename, str(dest), size, db.utc_now()),
    )

    try:
        pieces = ingest.split_text(body, settings.chunk_size, settings.chunk_overlap)
        if not pieces:
            raise ValueError("内容过短，无法切分为知识块")

        records = [
            {"id": db.new_id("chk"), "doc_id": doc_id, "page": 1, "seq": seq, "text": piece}
            for seq, piece in enumerate(pieces, start=1)
        ]
        with db.connect() as conn:
            conn.executemany(
                "INSERT INTO chunks(id, doc_id, page, seq, text, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (
                        record["id"],
                        record["doc_id"],
                        record["page"],
                        record["seq"],
                        record["text"],
                        db.utc_now(),
                    )
                    for record in records
                ],
            )

        for start in range(0, len(records), 16):
            batch = records[start : start + 16]
            embeddings = llm.embed_texts([record["text"] for record in batch])
            vector_store.store.add_chunks(
                ids=[record["id"] for record in batch],
                embeddings=embeddings,
                documents=[record["text"] for record in batch],
                metadatas=[
                    {
                        "doc_id": doc_id,
                        "doc_name": filename,
                        "file_type": "note",
                        "page": record["page"],
                        "seq": record["seq"],
                    }
                    for record in batch
                ],
            )

        db.execute(
            "UPDATE documents SET status = 'ready', chunk_count = ?, error = NULL WHERE id = ?",
            (len(records), doc_id),
        )
    except Exception as exc:
        logger.exception("写入知识库失败: %s", doc_id)
        db.execute(
            "UPDATE documents SET status = 'failed', error = ? WHERE id = ?",
            (str(exc)[:500], doc_id),
        )
        raise ValueError(f"写入知识库失败：{exc}") from exc

    return {
        "id": doc_id,
        "filename": filename,
        "file_type": "note",
        "chunk_count": len(records),
        "status": "ready",
        "session_id": session_id,
    }
