from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Tuple

try:
    import pymupdf as fitz
except ImportError:  # 旧版 PyMuPDF 只有 fitz 模块名
    import fitz

from docx import Document as DocxDocument
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from . import db, llm, vector_store
from .config import settings

logger = logging.getLogger(__name__)

DOCX_BLOCK_CHARS = 1600


def _extract_pdf(path: str) -> List[Tuple[int, str]]:
    pages: List[Tuple[int, str]] = []
    with fitz.open(path) as doc:
        for index, page in enumerate(doc, start=1):
            text = (page.get_text("text") or "").strip()
            if text:
                pages.append((index, text))
    return pages


def _iter_docx_blocks(document: DocxDocument):
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield Table(child, document)


def _extract_docx(path: str) -> List[Tuple[int, str]]:
    document = DocxDocument(path)
    blocks: List[str] = []
    for item in _iter_docx_blocks(document):
        if isinstance(item, Paragraph):
            text = (item.text or "").strip()
            if text:
                blocks.append(text)
        else:
            for row in item.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    blocks.append(" | ".join(cells))
    if not blocks:
        return []
    grouped: List[Tuple[int, str]] = []
    buffer: List[str] = []
    size = 0
    group_no = 1
    for text in blocks:
        buffer.append(text)
        size += len(text)
        if size >= DOCX_BLOCK_CHARS:
            grouped.append((group_no, "\n".join(buffer)))
            buffer, size = [], 0
            group_no += 1
    if buffer:
        grouped.append((group_no, "\n".join(buffer)))
    return grouped


def extract_pages(path: str, file_type: str) -> List[Tuple[int, str]]:
    if file_type == "pdf":
        return _extract_pdf(path)
    if file_type == "docx":
        return _extract_docx(path)
    raise ValueError(f"不支持的文件类型: {file_type}")


def split_text(text: str, size: int, overlap: int) -> List[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    chunks: List[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            window = text[start:end]
            cut = max(
                window.rfind("。"),
                window.rfind("！"),
                window.rfind("？"),
                window.rfind("；"),
                window.rfind("\n"),
            )
            if cut > int(size * 0.5):
                end = start + cut + 1
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def _update_document(doc_id: str, **fields: Any) -> None:
    columns = ", ".join(f"{key} = ?" for key in fields)
    db.execute(
        f"UPDATE documents SET {columns} WHERE id = ?",
        tuple(fields.values()) + (doc_id,),
    )


def process_document(doc_id: str, path: str, filename: str) -> None:
    file_type = Path(path).suffix.lstrip(".").lower()
    try:
        _update_document(doc_id, status="processing", error=None)
        pages = extract_pages(path, file_type)
        records: List[Dict[str, Any]] = []
        for page_no, text in pages:
            for seq, piece in enumerate(
                split_text(text, settings.chunk_size, settings.chunk_overlap), start=1
            ):
                records.append(
                    {
                        "id": db.new_id("chk"),
                        "doc_id": doc_id,
                        "page": page_no,
                        "seq": seq,
                        "text": piece,
                    }
                )
        if not records:
            raise ValueError("未从文件中解析到文本（可能是扫描版 PDF）")

        with db.connect() as conn:
            conn.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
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
                        "file_type": file_type,
                        "page": record["page"],
                        "seq": record["seq"],
                    }
                    for record in batch
                ],
            )

        _update_document(
            doc_id, status="ready", chunk_count=len(records), file_type=file_type
        )
    except Exception as exc:
        logger.exception("解析文档失败: %s", doc_id)
        _update_document(doc_id, status="failed", error=str(exc)[:500])
