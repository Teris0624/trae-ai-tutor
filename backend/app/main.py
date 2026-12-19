from __future__ import annotations

import json
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import (
    agents,
    db,
    explorer,
    ingest,
    llm,
    plugins,
    quiz,
    retrieval,
    study_log,
    summary,
    tree,
    vector_store,
    websearch,
)
from .config import settings
from .schemas import (
    ChatRequest,
    ExplorerAskRequest,
    NodeAskRequest,
    PluginGenerateRequest,
    PluginGradeRequest,
    QuizGenerateRequest,
    QuizSubmitRequest,
    SettingsUpdateRequest,
    SummarySaveRequest,
    TreeCreateRequest,
    WebDeepRequest,
    WebSummaryRequest,
)

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
)
logger = logging.getLogger(__name__)

# 前端构建产物目录（开发态与发布包内均为 backend 的兄弟目录 frontend/dist；
# PyInstaller 单文件 exe 运行时资源解压到 sys._MEIPASS）
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    DIST_DIR = Path(sys._MEIPASS) / "frontend" / "dist"
else:
    DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"
INDEX_FILE = DIST_DIR / "index.html"


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    logger.info("数据库已初始化，向量后端: %s", vector_store.store.backend)
    yield


app = FastAPI(title="Trae AI 学习助手 API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

if (DIST_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(DIST_DIR / "assets")), name="assets")


@app.exception_handler(llm.LLMError)
def _handle_llm_error(_request, exc: llm.LLMError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": str(exc)})


def _sse(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _add_message(
    session_id: str,
    role: str,
    content: str,
    mode: Optional[str] = None,
    citations: Optional[List[Dict[str, Any]]] = None,
) -> str:
    message_id = db.new_id("msg")
    db.execute(
        "INSERT INTO messages(id, session_id, role, content, mode, citations, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            message_id,
            session_id,
            role,
            content,
            mode,
            json.dumps(citations or [], ensure_ascii=False),
            db.utc_now(),
        ),
    )
    return message_id


def _ensure_session(session_id: Optional[str], question: str, mode: str) -> str:
    if session_id:
        row = db.fetch_one("SELECT id FROM sessions WHERE id = ?", (session_id,))
        if not row:
            raise HTTPException(status_code=404, detail="会话不存在")
        return session_id
    new_session_id = db.new_id("sess")
    db.execute(
        "INSERT INTO sessions(id, title, mode, created_at) VALUES (?, ?, ?, ?)",
        (new_session_id, question[:40], mode, db.utc_now()),
    )
    return new_session_id


def _history(session_id: str, limit: int = 8) -> List[Dict[str, Any]]:
    rows = db.fetch_all(
        "SELECT role, content FROM messages WHERE session_id = ? "
        "ORDER BY rowid DESC LIMIT ?",
        (session_id, limit),
    )
    return list(reversed(rows))


def _stream_chat(
    session_id: str,
    question: str,
    mode: str,
    history: List[Dict[str, Any]],
    doc_ids: Optional[List[str]],
    provider: Optional[str],
    model: Optional[str],
    web_search: bool = False,
) -> StreamingResponse:
    def generate() -> Iterator[str]:
        yield _sse(
            {
                "type": "meta",
                "session_id": session_id,
                "mode": mode,
                "web_search": bool(web_search),
            }
        )
        parts: List[str] = []
        refs: List[Dict[str, Any]] = []
        verification: Dict[str, Any] = {}
        web_info: Dict[str, Any] = {}
        try:
            for kind, payload in agents.qa_events(
                question,
                mode,
                history,
                doc_ids=doc_ids or None,
                provider=provider,
                model=model,
                web_search=web_search,
            ):
                if kind == "sources":
                    refs = payload
                    yield _sse({"type": "sources", "items": refs})
                elif kind == "web":
                    web_info = payload
                    yield _sse({"type": "web", "data": payload})
                elif kind == "token":
                    parts.append(payload)
                    yield _sse({"type": "token", "content": payload})
                elif kind == "verify":
                    verification = payload
                    yield _sse({"type": "verify", "data": payload})
            answer = "".join(parts).strip()
            if not answer:
                raise llm.LLMError("模型没有返回内容")
            message_id = _add_message(session_id, "assistant", answer, mode, refs)
            web_count = int(web_info.get("count") or 0)
            detail = f"{mode} 模式 · {len(refs)} 条引用"
            if web_count:
                detail += f" · 联网 {web_count} 条"
            study_log.log("chat", question[:60], detail=detail, ref_id=session_id)
            yield _sse(
                {
                    "type": "done",
                    "message_id": message_id,
                    "citation_count": len(refs),
                    "verification": verification,
                    "web": web_info,
                }
            )
        except Exception as exc:  # 流式过程中不能修改响应状态码，用 error 事件告知
            logger.exception("流式答疑失败")
            yield _sse({"type": "error", "message": str(exc)})

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/", include_in_schema=False)
def index():
    if INDEX_FILE.is_file():
        return FileResponse(INDEX_FILE)
    return {
        "name": "Trae AI 学习助手",
        "version": "0.1.0",
        "docs": "/docs",
        "health": "/api/health",
    }


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "vector_backend": vector_store.store.backend,
        "llm_providers": settings.providers_available(),
        "embedding_provider": settings.embedding_provider,
        "web_search": settings.web_search_enabled,
    }


# ---------------- 联网搜索 ----------------
@app.get("/api/web/search")
def web_search(
    q: str = Query(..., min_length=1),
    limit: Optional[int] = Query(None, ge=1, le=15),
    fetch: Optional[bool] = Query(None),
    rewrite: Optional[bool] = Query(None),
) -> Dict[str, Any]:
    if not settings.web_search_enabled:
        raise HTTPException(
            status_code=403,
            detail="联网搜索已关闭，请在 backend/.env 中设置 WEB_SEARCH_ENABLED=true",
        )
    try:
        return websearch.search(q, limit, fetch, rewrite)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except websearch.SearchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/web/summary")
def web_summary(req: WebSummaryRequest) -> Dict[str, Any]:
    if not settings.web_search_enabled:
        raise HTTPException(
            status_code=403,
            detail="联网搜索已关闭，请在 backend/.env 中设置 WEB_SEARCH_ENABLED=true",
        )
    try:
        result = websearch.summarize(
            req.query,
            provider=req.provider,
            model=req.model,
            rewrite=req.rewrite,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except websearch.SearchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    study_log.log(
        "web_search",
        f"联网搜索：{req.query[:40]}",
        detail=f"{len(result.get('sources') or [])} 条来源",
    )
    return result


@app.post("/api/web/deep")
def web_deep(req: WebDeepRequest) -> Dict[str, Any]:
    if not settings.web_search_enabled:
        raise HTTPException(
            status_code=403,
            detail="联网搜索已关闭，请在 backend/.env 中设置 WEB_SEARCH_ENABLED=true",
        )
    try:
        result = websearch.deep_search(
            req.query,
            limit=req.limit,
            rounds=req.rounds,
            provider=req.provider,
            model=req.model,
            rewrite=req.rewrite,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except websearch.SearchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    study_log.log(
        "web_search",
        f"深度搜索：{req.query[:40]}",
        detail=f"{len(result.get('rounds') or [])} 轮 · {len(result.get('results') or [])} 条结果",
    )
    return result


# ---------------- 设置 ----------------
@app.get("/api/settings")
def get_settings() -> Dict[str, Any]:
    return settings.public_dict()


@app.put("/api/settings")
def update_settings(req: SettingsUpdateRequest) -> Dict[str, Any]:
    if req.provider:
        provider = req.provider.lower()
        try:
            settings.provider_conf(provider)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if provider != settings.chat_provider:
            settings.chat_model_override = ""
        settings.chat_provider = provider
    if req.model is not None:
        settings.chat_model_override = req.model.strip()
    return settings.public_dict()


# ---------------- 资料与知识库 ----------------
@app.post("/api/documents")
def upload_document(
    background: BackgroundTasks, file: UploadFile = File(...)
) -> Dict[str, Any]:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".pdf", ".docx"):
        raise HTTPException(status_code=400, detail="仅支持 PDF 与 DOCX 文件")
    doc_id = db.new_id("doc")
    dest = settings.uploads_dir / f"{doc_id}{suffix}"
    size = 0
    limit = settings.max_upload_mb * 1024 * 1024
    try:
        with dest.open("wb") as handle:
            while True:
                block = file.file.read(1024 * 1024)
                if not block:
                    break
                size += len(block)
                if size > limit:
                    raise HTTPException(
                        status_code=413,
                        detail=f"文件超过 {settings.max_upload_mb}MB 限制",
                    )
                handle.write(block)
    except HTTPException:
        if dest.exists():
            dest.unlink()
        raise
    db.execute(
        "INSERT INTO documents(id, filename, file_type, path, size, status, "
        "chunk_count, created_at) VALUES (?, ?, ?, ?, ?, 'pending', 0, ?)",
        (
            doc_id,
            file.filename or dest.name,
            suffix.lstrip("."),
            str(dest),
            size,
            db.utc_now(),
        ),
    )
    background.add_task(ingest.process_document, doc_id, str(dest), file.filename or dest.name)
    return {"id": doc_id, "filename": file.filename, "status": "pending", "size": size}


@app.get("/api/documents")
def list_documents() -> List[Dict[str, Any]]:
    return db.fetch_all(
        "SELECT id, filename, file_type, size, status, error, chunk_count, created_at "
        "FROM documents ORDER BY created_at DESC"
    )


@app.get("/api/documents/{doc_id}/chunks")
def document_chunks(doc_id: str, limit: int = Query(20, ge=1, le=200)) -> List[Dict[str, Any]]:
    rows = db.fetch_all(
        "SELECT id, page, seq, text FROM chunks WHERE doc_id = ? ORDER BY page, seq LIMIT ?",
        (doc_id, limit),
    )
    for row in rows:
        row["text"] = row["text"][:300]
    return rows


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: str) -> Dict[str, Any]:
    document = db.fetch_one("SELECT * FROM documents WHERE id = ?", (doc_id,))
    if not document:
        raise HTTPException(status_code=404, detail="资料不存在")
    vector_store.store.delete_doc(doc_id)
    with db.connect() as conn:
        conn.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    path = Path(document.get("path") or "")
    if path.exists():
        path.unlink()
    return {"deleted": doc_id}


# ---------------- 智能答疑 ----------------
@app.post("/api/chat/stream")
def chat_stream(req: ChatRequest) -> StreamingResponse:
    mode = agents.normalize_mode(req.mode)
    session_id = _ensure_session(req.session_id, req.question, mode)
    history = _history(session_id)
    _add_message(session_id, "user", req.question)
    return _stream_chat(
        session_id,
        req.question,
        mode,
        history,
        req.doc_ids,
        req.provider,
        req.model,
        web_search=req.web_search,
    )


@app.get("/api/sessions")
def list_sessions() -> List[Dict[str, Any]]:
    return db.fetch_all(
        "SELECT id, title, mode, created_at FROM sessions ORDER BY created_at DESC LIMIT 50"
    )


@app.get("/api/sessions/{session_id}/messages")
def session_messages(session_id: str) -> List[Dict[str, Any]]:
    rows = db.fetch_all(
        "SELECT id, role, content, mode, citations, created_at FROM messages "
        "WHERE session_id = ? ORDER BY rowid ASC",
        (session_id,),
    )
    for row in rows:
        row["citations"] = json.loads(row["citations"] or "[]")
    return rows


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str) -> Dict[str, Any]:
    with db.connect() as conn:
        conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
    return {"deleted": session_id}


# ---------------- 对话总结 ----------------
@app.post("/api/sessions/{session_id}/summary")
def session_summary(
    session_id: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    try:
        return summary.summarize_session(session_id, provider, model)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/summary/save")
def save_session_summary(req: SummarySaveRequest) -> Dict[str, Any]:
    try:
        result = summary.save_as_document(req.title, req.content, req.session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    study_log.log(
        "summary_save",
        f"总结入库：{req.title or '学习对话总结'}",
        detail=f"{result['chunk_count']} 个知识块",
        ref_id=result["id"],
        doc_id=result["id"],
    )
    return result


# ---------------- 学习日志 ----------------
@app.get("/api/logs")
def list_study_logs(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> List[Dict[str, Any]]:
    return study_log.list_logs(limit, offset)


@app.get("/api/logs/summary")
def study_log_summary(days: int = Query(7, ge=1, le=30)) -> Dict[str, Any]:
    return study_log.summary(days)


# ---------------- 练习与错题本 ----------------
@app.post("/api/quiz/generate")
def generate_quiz(req: QuizGenerateRequest) -> Dict[str, Any]:
    if not req.doc_ids:
        raise HTTPException(status_code=400, detail="请先选择出题资料")
    try:
        questions = quiz.generate_questions(
            req.doc_ids, req.count, req.difficulty, req.provider, req.model
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    study_log.log(
        "quiz_generate",
        f"生成 {len(questions)} 道练习题",
        detail=f"难度 {req.difficulty} · 资料 {len(req.doc_ids)} 份",
        doc_id=req.doc_ids[0] if len(req.doc_ids) == 1 else None,
    )
    return {"questions": questions, "count": len(questions)}


@app.get("/api/quiz/questions")
def get_questions(
    doc_id: Optional[str] = None, limit: int = Query(50, ge=1, le=200)
) -> List[Dict[str, Any]]:
    return quiz.list_questions(doc_id, limit)


@app.post("/api/quiz/{question_id}/submit")
def submit_answer(question_id: str, req: QuizSubmitRequest) -> Dict[str, Any]:
    question = quiz.get_question(question_id)
    if not question:
        raise HTTPException(status_code=404, detail="题目不存在")
    result = quiz.grade_and_record(question, req.answer, req.provider, req.model)
    study_log.log(
        "quiz_submit",
        f"作答：{question['stem'][:50]}",
        detail=f"得分 {result['score']} · {'正确' if result['correct'] else '待巩固'}",
        ref_id=question["id"],
        doc_id=question.get("doc_id"),
        score=result["score"],
    )
    return result


@app.get("/api/review/due")
def review_due(limit: int = Query(20, ge=1, le=100)) -> List[Dict[str, Any]]:
    return quiz.due_reviews(limit)


@app.get("/api/wrongbook")
def get_wrongbook(limit: int = Query(50, ge=1, le=200)) -> List[Dict[str, Any]]:
    return quiz.wrongbook(limit)


# ---------------- 问题树 ----------------
@app.post("/api/trees")
def create_tree(req: TreeCreateRequest) -> Dict[str, Any]:
    result = tree.create_tree(req.topic, req.depth, req.provider, req.model)
    nodes = result.get("nodes") or []
    study_log.log(
        "tree_create",
        f"问题树：{req.topic[:40]}",
        detail=f"{len(nodes)} 个节点",
        ref_id=result.get("id"),
    )
    return result


@app.get("/api/trees")
def list_trees() -> List[Dict[str, Any]]:
    return tree.list_trees()


@app.get("/api/trees/{tree_id}")
def get_tree(tree_id: str) -> Dict[str, Any]:
    result = tree.get_tree(tree_id)
    if not result:
        raise HTTPException(status_code=404, detail="问题树不存在")
    return result


@app.post("/api/trees/nodes/{node_id}/ask")
def ask_node(node_id: str, req: NodeAskRequest) -> StreamingResponse:
    node = tree.get_node(node_id)
    if not node:
        raise HTTPException(status_code=404, detail="节点不存在")
    question = node.get("question") or node.get("title")
    mode = agents.normalize_mode(req.mode)
    session_id = _ensure_session(req.session_id, question, mode)
    history = _history(session_id)
    tree.mark_node(node_id, "explored")
    _add_message(session_id, "user", question)
    return _stream_chat(session_id, question, mode, history, None, req.provider, req.model)


# ---------------- 探索者模式 ----------------
@app.post("/api/explorer/projects")
async def create_explorer_project(file: UploadFile = File(...)) -> Dict[str, Any]:
    blob = await file.read()
    try:
        return explorer.create_project(file.filename or "project.zip", blob)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/explorer/projects")
def list_explorer_projects() -> List[Dict[str, Any]]:
    return explorer.list_projects()


@app.get("/api/explorer/projects/{project_id}")
def get_explorer_project(project_id: str) -> Dict[str, Any]:
    try:
        return explorer.get_project(project_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/explorer/projects/{project_id}/ask")
def explorer_ask(project_id: str, req: ExplorerAskRequest) -> Dict[str, Any]:
    try:
        return explorer.ask(project_id, req.question, req.provider, req.model)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/explorer/projects/{project_id}/report")
def explorer_report(project_id: str) -> Dict[str, Any]:
    try:
        return explorer.build_report(project_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/api/explorer/projects/{project_id}")
def delete_explorer_project(project_id: str) -> Dict[str, Any]:
    try:
        explorer.delete_project(project_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"deleted": project_id}


# ---------------- 插件 ----------------
@app.get("/api/plugins")
def get_plugins() -> List[Dict[str, Any]]:
    return plugins.list_plugins()


@app.post("/api/plugins/{name}/generate")
def plugin_generate(name: str, req: PluginGenerateRequest) -> Dict[str, Any]:
    plugin = plugins.get_plugin(name)
    if not plugin:
        raise HTTPException(status_code=404, detail="插件不存在")
    context = ""
    if req.doc_id:
        context, _ = retrieval.sample_context([req.doc_id], limit=6)
    result = plugin.generate(req.topic, context, req.provider, req.model)
    study_log.log(
        "code_generate",
        f"生成代码题：{req.topic[:40]}",
        detail=f"插件 {name}",
        doc_id=req.doc_id,
    )
    return result


@app.post("/api/plugins/{name}/grade")
def plugin_grade(name: str, req: PluginGradeRequest) -> Dict[str, Any]:
    plugin = plugins.get_plugin(name)
    if not plugin:
        raise HTTPException(status_code=404, detail="插件不存在")
    try:
        result = plugin.grade(req.exercise, req.code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    total = result.get("total") or len(result.get("results") or [])
    passed = result.get("passed")
    if passed is None:
        passed = sum(1 for item in result.get("results") or [] if item.get("passed"))
    study_log.log(
        "code_grade",
        f"提交代码：{str(req.exercise.get('stem') or '')[:40]}",
        detail=f"通过 {passed}/{total}",
        score=(float(passed) / total) if total else None,
    )
    return result


@app.get("/{full_path:path}", include_in_schema=False)
def spa_fallback(full_path: str):
    """前端单页应用回退：静态资源命中则直接返回，其余路径交给 index.html。"""
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="接口不存在")
    target = (DIST_DIR / full_path).resolve()
    if DIST_DIR.resolve() in target.parents and target.is_file():
        if target.suffix == ".webmanifest":
            return FileResponse(target, media_type="application/manifest+json")
        return FileResponse(target)
    if INDEX_FILE.is_file():
        return FileResponse(INDEX_FILE)
    raise HTTPException(status_code=404, detail="前端页面未构建，请先执行 npm run build")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
