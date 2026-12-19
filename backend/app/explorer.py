"""探索者模式：上传一个项目压缩包，AI 作为助手辅助探索并记录过程。"""

from __future__ import annotations

import json
import logging
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import db, llm, study_log
from .config import settings

logger = logging.getLogger(__name__)

MAX_FILES = 400
MAX_FILE_BYTES = 256 * 1024
MAX_SCAN_BYTES = 2 * 1024 * 1024
MAX_EXCERPT = 1600
MAX_CONTEXT_FILES = 4
MAX_ZIP_MB = 60

SKIP_DIRS = {
    "node_modules",
    ".git",
    ".svn",
    ".idea",
    ".vscode",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "dist",
    "build",
    "target",
    ".next",
    ".nuxt",
    ".cache",
    "coverage",
    ".mypy_cache",
    ".pytest_cache",
    "site-packages",
}

TEXT_EXTS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte",
    ".java", ".kt", ".go", ".rs", ".c", ".h", ".cpp", ".hpp", ".cs", ".rb",
    ".php", ".swift", ".m", ".scala", ".sh", ".bat", ".ps1", ".sql", ".lua",
    ".md", ".markdown", ".rst", ".txt", ".json", ".jsonc", ".yaml", ".yml",
    ".toml", ".ini", ".cfg", ".conf", ".env", ".example", ".html", ".htm",
    ".css", ".scss", ".less", ".xml", ".gradle", ".properties", ".gitignore",
    ".dockerfile", ".editorconfig",
}

SYSTEM_PROMPT = (
    "你是一位项目探索助手。用户上传了一个代码/文档项目，你要帮助他快速看懂这个项目。"
    "回答要基于给出的文件内容，指出结论对应的文件路径；信息不足时明确说明需要看哪个文件。"
)

USER_PROMPT = """用户的问题：{question}

项目文件清单（部分）：
{tree}

相关文件内容：
{context}

请用 Markdown 回答，结构为：
1. 结论（直接回答用户的问题）
2. 依据（逐条列出结论来自哪个文件、哪段代码或文字）
3. 下一步（建议用户接下来看哪个文件或问什么）

要求：只基于提供的文件内容作答，不要臆测项目中不存在的东西。"""


def _projects_dir() -> Path:
    path = settings.data_dir / "projects"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _is_text_file(path: Path) -> bool:
    if path.suffix.lower() in TEXT_EXTS:
        return True
    if path.name.lower() in {"dockerfile", "makefile", "readme", "license", "procfile"}:
        return True
    try:
        head = path.read_bytes()[:4096]
    except OSError:
        return False
    return b"\x00" not in head


def _safe_extract(zip_path: Path, target: Path) -> None:
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            name = member.filename
            if name.endswith("/"):
                continue
            resolved = (target / name).resolve()
            if target.resolve() not in resolved.parents:
                continue
            resolved.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, resolved.open("wb") as handle:
                handle.write(source.read())


def _collect_files(root: Path) -> List[Path]:
    files: List[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        try:
            if path.stat().st_size > MAX_SCAN_BYTES:
                continue
        except OSError:
            continue
        if not _is_text_file(path):
            continue
        files.append(path)
        if len(files) >= MAX_FILES:
            break
    return files


def _build_tree(root: Path, files: List[Path], limit: int = 160) -> List[str]:
    rows: List[str] = []
    for path in files[:limit]:
        rows.append(str(path.relative_to(root)).replace("\\", "/"))
    if len(files) > limit:
        rows.append(f"… 其余 {len(files) - limit} 个文件未列出")
    return rows


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _tokens(text: str) -> List[str]:
    """中文按二元组切分、英文按单词切分，避免长词整体匹配导致漏召回。"""
    lowered = text.lower()
    words = set(re.findall(r"[a-z_][a-z0-9_]{1,}", lowered))
    cjk = re.findall(r"[\u4e00-\u9fff]", lowered)
    words.update(first + second for first, second in zip(cjk, cjk[1:]))
    return [word for word in words if word]


def _rank_files(
    root: Path, files: List[Path], question: str
) -> List[Tuple[Path, int]]:
    words = _tokens(question)
    scored: List[Tuple[Path, int]] = []
    for path in files:
        relative = str(path.relative_to(root)).lower()
        content = _read_text(path).lower()
        if not content:
            continue
        score = 0
        for word in words:
            hits = content.count(word)
            if hits:
                score += min(hits, 8) * (3 if len(word) > 2 else 2)
            if word in relative:
                score += 8
        if path.name.lower().startswith("readme"):
            score += 2
        scored.append((path, score))

    scored.sort(key=lambda item: (-item[1], len(str(item[0]))))
    top = [item for item in scored if item[1] > 0][:MAX_CONTEXT_FILES]
    if len(top) < 2:  # 关键词全部落空时给兜底文件，避免模型无内容可看
        for item in scored:
            if item not in top:
                top.append(item)
            if len(top) >= 2:
                break
    return top[:MAX_CONTEXT_FILES]


def create_project(filename: str, blob: bytes) -> Dict[str, Any]:
    name = (filename or "project").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if not name.lower().endswith(".zip"):
        raise ValueError("只支持 zip 格式的项目压缩包")
    if len(blob) > MAX_ZIP_MB * 1024 * 1024:
        raise ValueError(f"压缩包超过 {MAX_ZIP_MB}MB 限制")

    project_id = db.new_id("prj")
    root = _projects_dir() / project_id
    root.mkdir(parents=True, exist_ok=True)
    zip_path = root / "source.zip"
    zip_path.write_bytes(blob)

    try:
        _safe_extract(zip_path, root / "files")
    except zipfile.BadZipFile as exc:
        raise ValueError(f"压缩包无法解析：{exc}") from exc

    base = root / "files"
    files = _collect_files(base)
    if not files:
        raise ValueError("没有在压缩包里找到可读的文本或代码文件")
    zip_path.unlink(missing_ok=True)

    total_bytes = sum(path.stat().st_size for path in files)
    tree = _build_tree(base, files)
    db.execute(
        "INSERT INTO explorer_projects(id, name, path, file_count, total_bytes, "
        "tree_json, status, created_at) VALUES (?, ?, ?, ?, ?, ?, 'ready', ?)",
        (
            project_id,
            name,
            str(base),
            len(files),
            total_bytes,
            json.dumps(tree, ensure_ascii=False),
            db.utc_now(),
        ),
    )
    study_log.log(
        "explorer",
        f"上传项目：{name}",
        detail=f"{len(files)} 个文件 · {round(total_bytes / 1024)} KB",
        ref_id=project_id,
    )
    return get_project(project_id)


def list_projects() -> List[Dict[str, Any]]:
    return db.fetch_all(
        "SELECT id, name, file_count, total_bytes, status, created_at "
        "FROM explorer_projects ORDER BY created_at DESC"
    )


def get_project(project_id: str) -> Dict[str, Any]:
    row = db.fetch_one("SELECT * FROM explorer_projects WHERE id = ?", (project_id,))
    if not row:
        raise LookupError("项目不存在")
    row["tree"] = json.loads(row.pop("tree_json") or "[]")
    row["steps"] = list_steps(project_id)
    return row


def list_steps(project_id: str) -> List[Dict[str, Any]]:
    rows = db.fetch_all(
        "SELECT id, seq, question, answer, files, created_at FROM explorer_steps "
        "WHERE project_id = ? ORDER BY seq ASC",
        (project_id,),
    )
    for row in rows:
        row["files"] = json.loads(row.get("files") or "[]")
    return rows


def _build_context(project: Dict[str, Any], question: str) -> Tuple[str, List[str]]:
    base = Path(project["path"])
    files = _collect_files(base)
    ranked = _rank_files(base, files, question)
    blocks: List[str] = []
    used: List[str] = []
    for path, _score in ranked:
        relative = str(path.relative_to(base)).replace("\\", "/")
        text = _read_text(path)[:MAX_EXCERPT]
        if not text:
            continue
        blocks.append(f"### 文件：{relative}\n```\n{text}\n```")
        used.append(relative)
    if not blocks:
        blocks.append("（没有检索到明显相关的文件，请基于文件清单作答，并建议用户指定文件）")
    return "\n\n".join(blocks), used


def ask(
    project_id: str,
    question: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    query = (question or "").strip()
    if not query:
        raise ValueError("问题不能为空")

    project = get_project(project_id)
    context, files = _build_context(project, query)
    tree_text = "\n".join(project["tree"][:80]) or "（空）"

    answer = llm.chat(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": USER_PROMPT.format(
                    question=query, tree=tree_text, context=context
                ),
            },
        ],
        provider=provider,
        model=model,
        temperature=0.25,
    ).strip()
    if not answer:
        raise llm.LLMError("模型没有返回内容")

    seq = len(project["steps"]) + 1
    step_id = db.new_id("step")
    db.execute(
        "INSERT INTO explorer_steps(id, project_id, seq, question, answer, files, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            step_id,
            project_id,
            seq,
            query[:500],
            answer,
            json.dumps(files, ensure_ascii=False),
            db.utc_now(),
        ),
    )
    study_log.log(
        "explorer",
        f"探索：{query[:40]}",
        detail=f"{project['name']} · 第 {seq} 步 · 涉及 {len(files)} 个文件",
        ref_id=project_id,
        doc_id=project_id,
    )
    return {
        "step_id": step_id,
        "seq": seq,
        "question": query,
        "answer": answer,
        "files": files,
    }


def build_report(project_id: str) -> Dict[str, Any]:
    project = get_project(project_id)
    steps = project["steps"]
    lines: List[str] = [
        f"# 项目探索报告：{project['name']}",
        "",
        f"- 文件数：{project['file_count']}",
        f"- 总体积：{round((project['total_bytes'] or 0) / 1024)} KB",
        f"- 探索步骤：{len(steps)}",
        f"- 创建时间：{project['created_at']}",
        "",
        "## 一、项目结构",
        "",
        "```",
        *project["tree"],
        "```",
        "",
        "## 二、探索记录",
        "",
    ]
    if not steps:
        lines.extend(["（还没有探索记录）", ""])
    for step in steps:
        lines.append(f"### {step['seq']}. {step['question']}")
        lines.append("")
        lines.append(step.get("answer") or "")
        lines.append("")
        if step["files"]:
            lines.append("涉及文件：" + "、".join(f"`{item}`" for item in step["files"]))
            lines.append("")

    counter: Dict[str, int] = {}
    for step in steps:
        for item in step["files"]:
            counter[item] = counter.get(item, 0) + 1
    if counter:
        lines.extend(["## 三、涉及文件统计", ""])
        for path, count in sorted(counter.items(), key=lambda item: -item[1]):
            lines.append(f"- `{path}`：{count} 次")
        lines.append("")

    content = "\n".join(lines).strip() + "\n"
    return {
        "project_id": project_id,
        "filename": f"探索报告-{project['name'].replace('.zip', '')}.md",
        "content": content,
    }


def delete_project(project_id: str) -> None:
    project = db.fetch_one("SELECT * FROM explorer_projects WHERE id = ?", (project_id,))
    if not project:
        raise LookupError("项目不存在")
    with db.connect() as conn:
        conn.execute("DELETE FROM explorer_steps WHERE project_id = ?", (project_id,))
        conn.execute("DELETE FROM explorer_projects WHERE id = ?", (project_id,))
    root = _projects_dir() / project_id
    if root.is_dir():
        for path in sorted(root.rglob("*"), reverse=True):
            try:
                path.unlink() if path.is_file() else path.rmdir()
            except OSError:
                pass
        try:
            root.rmdir()
        except OSError:
            pass
