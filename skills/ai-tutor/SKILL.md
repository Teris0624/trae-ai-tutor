---
name: ai-tutor
description: Tutor backed by the user's local knowledge base and live web search. Use when the user wants cited explanations from their own PDF/DOCX documents, auto-generated and graded practice quizzes, spaced-repetition reviews, topic question trees, Python coding exercises, conversation summaries saved to the knowledge base, study logs, project zip exploration, web search, or deep multi-round search. Requires the local AI Tutor service on 127.0.0.1:8865 (auto-detects 8865-8884). Do not fabricate document-based answers when the service is offline.
---

# AI Tutor

在用户本地的资料库上完成「答疑 → 练习 → 复习 → 代码实操」的学习闭环。所有能力通过 MCP 工具调用本机 AI Tutor 服务（默认 `http://127.0.0.1:8865`，被占用时自动顺延到 `8884`）。

本技能适用于任何支持 Agent Skills 与 MCP 的客户端（Claude Code / Claude Desktop / Cursor / Codex / Trae 等），不依赖特定客户端。

## 前提检查

先调用 `health`。如果返回「无法连接本地 AI Tutor 服务」，请提示用户先启动本地服务，再重试；不要自行编造基于资料的答案。

启动方式（任选其一，Windows 为例）：

- 免安装版：双击 `TraeAITutor.exe`；
- 桌面源码包：双击 `启动 Trae 学习助手.bat`；
- 源码运行：`python desktop/launcher.py`，或 `cd backend && python -m uvicorn app.main:app --host 127.0.0.1 --port 8865`。

如后端不在默认端口，可设置环境变量 `AI_TUTOR_API=http://127.0.0.1:<端口>`（旧名 `TRAE_TUTOR_API` 仍兼容）。

调用 `list_documents` 取得资料清单与状态：

- `ready` 表示已解析，可以用于检索、出题。
- `pending` / `processing` 表示正在解析，稍后再查。
- `failed` 表示解析失败，请提示用户重新上传。

## 工具与场景

| 场景 | 工具 |
| --- | --- |
| 服务自检 | `health` |
| 查看资料 | `list_documents` |
| 上传资料 | `upload_document(path)` |
| 资料答疑 | `ask(question, mode?, doc_ids?, web_search?)` |
| 联网搜索 | `web_search(query, summarize?, deep?, rounds?, limit?)` |
| 出题 | `generate_quiz(doc_ids, count?, difficulty?)` |
| 判分 | `submit_answer(question_id, answer)` |
| 今日复习 | `due_reviews(limit?)` |
| 错题本 | `wrongbook(limit?)` |
| 问题树 | `create_tree(topic, depth?)` → `ask_tree_node(node_id)` |
| 代码题 | `generate_code_exercise(topic, doc_id?)` → `grade_code(exercise, code)` |
| 对话总结 | `summarize_session(session_id)` → `save_summary(title, content, session_id?)` |
| 学习日志 | `study_logs(limit?)`、`study_summary(days?)` |
| 项目探索 | `explorer_upload(path)` → `explorer_projects()` → `explore_project(project_id, question)` → `explorer_report(project_id)` |

完整参数与返回字段见 [references/tools.md](references/tools.md)。

### 答疑

`ask` 默认 `explain`；用户希望被追问引导时用 `socratic`；用户想被提问自测时用 `selftest`。返回里的 `sources` 是资料引用（含文件名与页码/片段），回答时保留引用标注，便于用户回查。追问同一主题时传回上次的 `session_id`，可保留上下文。

### 出题与判分

1. `generate_quiz` 前先确认 `doc_ids` 为 `ready` 状态。
2. 展示题目时**不要**直接给出返回中的 `answer` 与 `explanation`；只展示题干和选项（若为单选题）。
3. 学生作答后调用 `submit_answer`，把 `score`、`feedback`、`key_points` 与 `schedule.due_at`（下次复习时间）反馈给用户。
4. 需要复习计划时调用 `due_reviews`；想针对薄弱点强化时调用 `wrongbook`。

### 问题树

`create_tree` 会生成 6-12 个节点的树（最多 3 层）。向用户展示树形结构（缩进或列表），再按用户选择调用 `ask_tree_node` 深入解释某个节点。

### 代码题

1. `generate_code_exercise` 返回 `stem`、`starter_code`、`test_cases`、`hint`。
2. 让学生把代码写在回复里，然后调用 `grade_code`，`exercise` 参数必须是原样返回的习题对象（不能删改 `test_cases`）。
3. 展示每个用例的 `passed`、`expected`、`actual`、`stderr`。判分在本地受限子进程中执行，代码里出现 `subprocess`、`os.system`、`open(` 等调用会被拒绝，遇到这类报错要如实转达并建议改写。

### 对话总结与学习日志

1. 用户说「帮我总结这段对话」时，先取当前 `session_id`，调用 `summarize_session`。
2. 展示 `title`、`summary` 与 `points`（编号列表）；**先问用户是否加入知识库**，得到确认后再调用 `save_summary(title, content)`，`content` 用返回的原文，不要自己改写。
3. 用户问「我今天学了什么」「该复习什么」时，调用 `study_summary`；需要明细时用 `study_logs`。到期复习用 `due_reviews` 取题目。

### 项目探索

1. 用户提供本地 zip 路径时调用 `explorer_upload(path)`，再 `explorer_projects()` 确认项目 id。
2. 每次提问用 `explore_project(project_id, question)`，AI 回答包含「结论 / 依据 / 下一步」，依据里会标出文件路径，展示时保留。
3. 想回顾或导出过程时调用 `explorer_report(project_id)`，把 Markdown 全文交给用户。

### 联网搜索

1. 问题涉及实时信息（新闻、最新数据、近期事件）或资料库没有覆盖时，先调用 `web_search(query)` 查看搜索结果；需要直接得到答案时传 `summarize: true`。
2. 问题较复杂、需要多角度或多轮补搜时传 `deep: true`（可选 `rounds` 1~3，默认 2）：服务端会自动改写问题、多轮检索并合并去重，返回 `rounds` 检索过程、全部 `results` 以及带 `[W#]` 引用的 `answer`；耗时较长，简单问题不必使用。
3. 搜索结果与 AI 总结使用 `[W1]`、`[W2]` 编号引用，展示时保留编号并附上来源网站或链接。
4. 也可以在 `ask` 里传 `web_search: true`，让答疑同时检索资料库与网络，资料用 `[S#]`、联网用 `[W#]`。
5. 搜索结果不足以回答时如实说明，不要编造链接或数据。

## 输出要求

- 答案与反馈使用用户当前使用的语言。
- 引用优先标注文件名与位置；没有检索到引用时，明确说明这是通用知识讲解。
- 工具报错时原文转达原因（例如未配置模型 API Key、资料未解析完成），不要静默重试或伪造结果。
