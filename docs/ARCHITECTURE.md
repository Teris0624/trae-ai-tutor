# 架构说明

## 总览

AI Tutor 是本地优先的单机应用：

- **前端**：React 19 + Vite，构建后由 FastAPI 以静态文件托管，支持 PWA（`manifest.webmanifest` + `sw.js` 离线壳）与移动端布局。
- **后端**：FastAPI（默认 `127.0.0.1:8865`），提供资料解析 / 检索、带引用答疑、出题与判分、SM-2 复习、对话总结、学习日志、项目探索、联网搜索与深度搜索。
- **存储**：SQLite 13 张表 + 向量索引。优先使用 Chroma；未安装 `chromadb` 时自动降级为 SQLite + NumPy 向量检索（`chunk_vectors`）。
- **MCP**：`mcp/server.mjs` 是零依赖 Node.js stdio MCP 服务，通过 HTTP/SSE 调用本机后端，向任意 MCP 客户端暴露 21 个工具。
- **技能**：`skills/ai-tutor/SKILL.md` 采用通用 Agent Skills 格式，不绑定特定客户端。

## 后端模块（`backend/app/`）

| 文件 | 职责 |
| --- | --- |
| `main.py` | FastAPI 入口、CORS、静态资源与 SPA 回退、全部 `/api/*` 路由、SSE 答疑流 |
| `config.py` | `.env` 加载与 `Settings`（模型、向量、分块、联网搜索、端口等） |
| `llm.py` | 模型 URL / 请求封装：`chat`、`stream_chat`、`parse_json`、多提供方（DeepSeek / 豆包） |
| `db.py` | SQLite 表结构与连接管理 |
| `schemas.py` | 请求 / 响应 Pydantic 模型 |
| `ingest.py` | PDF（PyMuPDF）/ DOCX（python-docx）解析、分块、入库与向量写入 |
| `vector_store.py` | 向量检索（Chroma 与 SQLite+NumPy 双后端） |
| `retrieval.py` | 混合检索、上下文拼装与引用 refs 生成 |
| `prompts.py` | 答疑、校验、出题、总结、探索等系统提示词 |
| `agents.py` | 答疑事件流 `qa_events`（含联网搜索集成、引用校验）、问题树回答等 Agent 流程 |
| `quiz.py` | 出题、判分、错题本与 SM-2 复习调度 |
| `tree.py` | 问题树生成与节点问答 |
| `summary.py` | 会话知识点总结与写入知识库 |
| `study_log.py` | 学习日志记录、今日概览与到期复习查询 |
| `explorer.py` | 项目 zip 解压、文件树、文本文件检索、探索步骤与 Markdown 报告 |
| `websearch.py` | 多搜索引擎抓取与降级、正文抓取、无关结果过滤、缓存、查询改写、AI 总结、深度搜索 |

## 数据库表（`backend/app/db.py`）

`documents`、`chunks`、`sessions`、`messages`、`questions`、`attempts`、`review_items`、
`trees`、`tree_nodes`、`chunk_vectors`、`study_logs`、`explorer_projects`、`explorer_steps`。

## 主要接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查（向量后端、模型提供方、联网搜索开关） |
| POST | `/api/documents` | 上传 PDF / DOCX |
| GET / DELETE | `/api/documents`、`/api/documents/{id}` | 资料列表 / 删除 |
| POST | `/api/chat/stream` | SSE 答疑（支持 `web_search`） |
| POST | `/api/quiz/generate`、`/api/quiz/submit` | 生成练习 / 提交判分 |
| GET | `/api/reviews/due`、`/api/wrongbook` | 到期复习 / 错题本 |
| POST | `/api/trees`、`/api/trees/nodes/{id}/ask` | 问题树生成与节点答疑 |
| POST | `/api/code/generate`、`/api/code/grade` | Python 代码题生成与判分 |
| POST | `/api/sessions/{id}/summary`、`/api/summary/save` | 对话总结与入库 |
| GET | `/api/logs`、`/api/logs/summary` | 学习日志与今日概览 |
| POST/GET/DELETE | `/api/explorer/projects*` | 项目探索上传、问答、报告与删除 |
| GET | `/api/web/search` | 联网搜索（支持 `rewrite` 参数） |
| POST | `/api/web/summary` | 基于搜索结果让 AI 总结（支持 `rewrite`） |
| POST | `/api/web/deep` | 深度搜索（查询改写 + 多轮补搜 + 合并去重 + 汇总） |

## 联网搜索与深度搜索流程

1. **查询路由**：中文为主的查询优先 360，英文 / 代码为主的查询优先 Bing；失败依次降级 Bing RSS / 百度 / 360。结果经过垃圾域名、重复标题与关键词相关性过滤。
2. **查询改写**：长问句用 LLM JSON 模式改写为主查询 + 最多 2 条补充查询；短关键词跳过；模型异常回退原文。
3. **正文抓取**：并发抓取前 4 条网页正文（每条截断约 1200 字），受全局超时预算约束。
4. **深度搜索**：首轮检索后由 LLM 分析信息缺口生成下一轮查询（1~3 轮），跨轮按 URL / 标题合并去重、补抓正文，最后生成带 `[W#]` 引用的汇总。
5. **引用校验**：答疑输出中的 `[S#]` 与 `[W#]` 会与本次召回的 refs 比对。

## 前端页面（`frontend/src/pages/`）

`KnowledgePage`（知识库）、`ChatPage`（智能答疑）、`PracticePage`（练习）、`TreePage`（问题树）、
`WrongBookPage`（错题本）、`LogPage`（学习日志）、`ExplorerPage`（探索者，导航默认隐藏）、
`WebSearchPage`（联网搜索 / 深度搜索）、`PluginPage`（插件说明）。
顶栏「布局」支持自定义导航显示与顺序（保存在浏览器 `localStorage`）。

## 通用 Skill 与 MCP

- `skills/ai-tutor/SKILL.md`：Agent Skills 标准格式（YAML frontmatter `name` + `description`），说明工具使用时机、流程与输出要求；详细参数放在 `references/tools.md`。
- `mcp/server.mjs`：stdio MCP 服务，支持 `initialize`、`ping`、`tools/list`、`tools/call`；后端地址可通过 `AI_TUTOR_API`（兼容 `TRAE_TUTOR_API`）覆盖，默认自动探测 `8865~8884` 与 `8000`。
- `integrations/trae/`：可选的 Trae 插件包装，由 `scripts/package_trae_plugin.py` 与通用技能 / MCP 服务组装成插件包。
