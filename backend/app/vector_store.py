from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from .config import settings
from .db import connect

logger = logging.getLogger(__name__)


class VectorStore:
    """Chroma 嵌入式向量库；不可用时回退到 SQLite + NumPy 暴力检索。"""

    def __init__(self) -> None:
        self.backend = "sqlite"
        self._collection = None
        self._init_chroma()

    def _init_chroma(self) -> None:
        try:
            import chromadb

            client = chromadb.PersistentClient(path=str(settings.chroma_dir))
            try:
                self._collection = client.get_or_create_collection(
                    name="chunks", metadata={"hnsw:space": "cosine"}
                )
            except Exception:
                self._collection = client.get_or_create_collection(name="chunks")
            self.backend = "chroma"
        except Exception as exc:  # 本地环境缺少 chromadb 或不兼容时降级
            logger.warning("Chroma 不可用，回退到 SQLite 向量检索: %s", exc)
            self._collection = None
            self.backend = "sqlite"

    def add_chunks(
        self,
        ids: Sequence[str],
        embeddings: Sequence[Sequence[float]],
        documents: Sequence[str],
        metadatas: Sequence[Dict[str, Any]],
    ) -> None:
        if not ids:
            return
        if self._collection is not None:
            self._collection.add(
                ids=list(ids),
                embeddings=[list(map(float, vec)) for vec in embeddings],
                documents=list(documents),
                metadatas=list(metadatas),
            )
            return
        with connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO chunk_vectors(chunk_id, dim, vector) VALUES (?, ?, ?)",
                [
                    (cid, len(vec), np.asarray(vec, dtype=np.float32).tobytes())
                    for cid, vec in zip(ids, embeddings)
                ],
            )

    def query(
        self,
        embedding: Sequence[float],
        top_k: int = 5,
        doc_ids: Optional[Sequence[str]] = None,
    ) -> List[Dict[str, Any]]:
        if self._collection is not None:
            where = {"doc_id": {"$in": list(doc_ids)}} if doc_ids else None
            result = self._collection.query(
                query_embeddings=[list(map(float, embedding))],
                n_results=top_k,
                where=where,
                include=["documents", "metadatas", "distances"],
            )
            hits: List[Dict[str, Any]] = []
            ids = result.get("ids") or [[]]
            documents = (result.get("documents") or [[]])[0]
            metadatas = (result.get("metadatas") or [[]])[0]
            distances = (result.get("distances") or [[]])[0]
            for index, chunk_id in enumerate(ids[0]):
                distance = float(distances[index]) if index < len(distances) else 1.0
                hits.append(
                    {
                        "id": chunk_id,
                        "text": documents[index] if index < len(documents) else "",
                        "metadata": metadatas[index] if index < len(metadatas) else {},
                        "score": 1.0 - distance,
                    }
                )
            return hits

        sql = """
            SELECT c.id, c.text, c.page, c.seq, c.doc_id, d.filename, d.file_type, v.vector
            FROM chunk_vectors v
            JOIN chunks c ON c.id = v.chunk_id
            JOIN documents d ON d.id = c.doc_id
        """
        params: List[Any] = []
        if doc_ids:
            placeholders = ",".join("?" for _ in doc_ids)
            sql += f" WHERE c.doc_id IN ({placeholders})"
            params.extend(doc_ids)
        with connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        if not rows:
            return []

        query_vec = np.asarray(embedding, dtype=np.float32)
        scored = []
        for row in rows:
            vector = np.frombuffer(row["vector"], dtype=np.float32)
            if vector.shape != query_vec.shape:
                continue
            scored.append((float(np.dot(query_vec, vector)), row))
        scored.sort(key=lambda item: item[0], reverse=True)

        hits = []
        for score, row in scored[:top_k]:
            hits.append(
                {
                    "id": row["id"],
                    "text": row["text"],
                    "metadata": {
                        "doc_id": row["doc_id"],
                        "doc_name": row["filename"],
                        "file_type": row["file_type"],
                        "page": row["page"],
                        "seq": row["seq"],
                    },
                    "score": score,
                }
            )
        return hits

    def delete_doc(self, doc_id: str) -> None:
        if self._collection is not None:
            self._collection.delete(where={"doc_id": doc_id})
            return
        with connect() as conn:
            conn.execute(
                "DELETE FROM chunk_vectors WHERE chunk_id IN "
                "(SELECT id FROM chunks WHERE doc_id = ?)",
                (doc_id,),
            )


store = VectorStore()
