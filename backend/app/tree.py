from __future__ import annotations

from typing import Any, Dict, List, Optional

from . import db, llm
from .prompts import TREE_SYSTEM

MAX_NODES = 12
MAX_CHILDREN = 5
MIN_NODES = 6


def _count_raw_nodes(node: Any) -> int:
    if not isinstance(node, dict):
        return 0
    return 1 + sum(
        _count_raw_nodes(child) for child in (node.get("children") or [])
    )


def _request_tree(
    topic: str,
    depth: int,
    provider: Optional[str],
    model: Optional[str],
    extra: str = "",
) -> Dict[str, Any]:
    system = TREE_SYSTEM.replace("{topic}", topic).replace("{depth}", str(depth))
    if extra:
        system = f"{system}\n\n【重要修正】{extra}"
    raw = llm.chat(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": f"请为主题「{topic}」生成问题树，只输出 JSON。"},
        ],
        provider=provider,
        model=model,
        temperature=0.6,
        json_mode=True,
    )
    data = llm.parse_json(raw)
    if isinstance(data, dict) and isinstance(data.get("tree"), dict):
        data = data["tree"]
    if not isinstance(data, dict):
        raise llm.LLMError("问题树结果格式不正确")
    return data


def _walk(
    conn,
    tree_id: str,
    node: Dict[str, Any],
    parent_id: Optional[str],
    level: int,
    max_depth: int,
    counter: List[int],
) -> Optional[Dict[str, Any]]:
    if counter[0] >= MAX_NODES:
        return None
    title = str(node.get("title") or node.get("question") or "").strip()[:40]
    if not title:
        return None
    question = str(node.get("question") or title).strip()[:300]
    node_id = db.new_id("node")
    conn.execute(
        "INSERT INTO tree_nodes(id, tree_id, parent_id, title, question, depth, status, "
        "created_at) VALUES (?, ?, ?, ?, ?, ?, 'new', ?)",
        (node_id, tree_id, parent_id, title, question, level, db.utc_now()),
    )
    counter[0] += 1
    children: List[Dict[str, Any]] = []
    if level < max_depth:
        for child in (node.get("children") or [])[:MAX_CHILDREN]:
            if not isinstance(child, dict):
                continue
            built = _walk(
                conn, tree_id, child, node_id, level + 1, max_depth, counter
            )
            if built:
                children.append(built)
    return {
        "id": node_id,
        "title": title,
        "question": question,
        "depth": level,
        "status": "new",
        "children": children,
    }


def create_tree(
    topic: str,
    depth: int = 2,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    depth = min(3, max(1, depth))
    data = _request_tree(topic, depth, provider, model)

    count = _count_raw_nodes(data)
    if depth >= 2 and count < MIN_NODES:
        if depth == 2:
            structure = "根节点下直接给出 5 个一级子主题；"
        else:
            structure = (
                "根节点下给出 3-4 个一级子主题，并为其中至少 2 个各补充 1-2 个二级子主题；"
            )
        retry = _request_tree(
            topic,
            depth,
            provider,
            model,
            extra=(
                f"上一次只生成了 {count} 个节点，不满足 6-12 个的硬性要求。"
                f"请重新输出完整 JSON：最大深度为 {depth} 层；{structure}"
                "总节点必须为 6-12 个，不得少于 6 个。"
            ),
        )
        if _count_raw_nodes(retry) > count:
            data = retry

    tree_id = db.new_id("tree")
    counter = [0]
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO trees(id, topic, provider, created_at) VALUES (?, ?, ?, ?)",
            (tree_id, topic, provider or "", db.utc_now()),
        )
        root = _walk(conn, tree_id, data, None, 1, depth, counter)
    return {
        "id": tree_id,
        "topic": topic,
        "depth": depth,
        "node_count": counter[0],
        "nodes": [root] if root else [],
    }


def _build_tree(tree: Dict[str, Any], rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    nodes: Dict[str, Dict[str, Any]] = {}
    roots: List[Dict[str, Any]] = []
    for row in rows:
        nodes[row["id"]] = {
            "id": row["id"],
            "title": row["title"],
            "question": row["question"],
            "depth": row["depth"],
            "status": row["status"],
            "children": [],
        }
    for row in rows:
        node = nodes[row["id"]]
        parent_id = row["parent_id"]
        if parent_id and parent_id in nodes:
            nodes[parent_id]["children"].append(node)
        else:
            roots.append(node)
    tree["nodes"] = roots
    return tree


def list_trees() -> List[Dict[str, Any]]:
    return db.fetch_all(
        """
        SELECT t.id, t.topic, t.created_at,
               (SELECT COUNT(*) FROM tree_nodes n WHERE n.tree_id = t.id) AS node_count
        FROM trees t ORDER BY t.created_at DESC
        """
    )


def get_tree(tree_id: str) -> Optional[Dict[str, Any]]:
    tree = db.fetch_one("SELECT * FROM trees WHERE id = ?", (tree_id,))
    if not tree:
        return None
    rows = db.fetch_all(
        "SELECT * FROM tree_nodes WHERE tree_id = ? ORDER BY rowid ASC", (tree_id,)
    )
    return _build_tree(tree, rows)


def get_node(node_id: str) -> Optional[Dict[str, Any]]:
    return db.fetch_one("SELECT * FROM tree_nodes WHERE id = ?", (node_id,))


def mark_node(node_id: str, status: str = "explored") -> None:
    db.execute(
        "UPDATE tree_nodes SET status = ? WHERE id = ?", (status, node_id)
    )
