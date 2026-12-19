# AI Tutor MCP 工具参考

服务名：`ai-tutor`（MCP stdio），工具共 21 个，入口为 `mcp/server.mjs`。
后端默认 `http://127.0.0.1:8865`，MCP 服务按 8865~8884 与 8000 自动探测；可用 `AI_TUTOR_API` 覆盖。

## 服务与资料

### health

无参数。返回服务状态、`vector_backend`、可用模型提供方与 `web_search` 开关。

### list_documents

无参数。返回资料列表及解析状态（`pending` / `processing` / `ready` / `failed`）。

### upload_document

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `path` | 是 | 本地 PDF 或 DOCX 的绝对路径 |

上传后由本机服务解析入库，不经过云端。

## 答疑与搜索

### ask

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `question` | 是 | 问题内容 |
| `mode` | 否 | `explain`（默认）/ `socratic` / `selftest` |
| `session_id` | 否 | 继续已有会话 |
| `doc_ids` | 否 | 限定检索的资料 id 列表 |
| `web_search` | 否 | `true` 时先联网搜索再结合资料回答 |

返回回答文本、`sources`（资料引用 `[S#]` 与联网引用 `[W#]`）与 `session_id`。

### web_search

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `query` | 是 | 搜索关键词或问题 |
| `summarize` | 否 | `true` 时由 AI 基于结果生成带 `[W#]` 引用的总结 |
| `deep` | 否 | `true` 时执行多轮深度搜索（自动改写、缺口补搜、合并去重、汇总） |
| `rounds` | 否 | 深度搜索轮次 1~3，默认 2 |
| `limit` | 否 | 结果数上限 |

## 出题与复习

### generate_quiz

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `doc_ids` | 是 | 出题资料 id 列表，至少一个且状态为 `ready` |
| `count` | 否 | 题目数量 1~10，默认 5 |
| `difficulty` | 否 | 难度 1~3，默认 2 |

返回题目与 `question_id`；向用户展示时不要泄露 `answer` 与 `explanation`。

### submit_answer

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `question_id` | 是 | 题目 id |
| `answer` | 是 | 学生作答；单选填选项字母 |

返回 `score`、`feedback`、`key_points` 与 SM-2 下次复习时间 `schedule.due_at`。

### due_reviews

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `limit` | 否 | 最多返回条数，默认 20 |

### wrongbook

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `limit` | 否 | 最多返回条数，默认 50 |

返回反复答错（`lapses > 0`）的题目。

## 问题树与代码题

### create_tree

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `topic` | 是 | 学习主题 |
| `depth` | 否 | 树的层数 1~3，默认 2 |

生成 6-12 个节点的问题树。

### ask_tree_node

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `node_id` | 是 | 问题树节点 id |
| `mode` | 否 | `explain` / `socratic` / `selftest` |
| `session_id` | 否 | 继续已有会话 |

### generate_code_exercise

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `topic` | 是 | 代码练习主题 |
| `doc_id` | 否 | 参考资料 id |

返回 `stem`、`starter_code`、`test_cases`、`hint`。

### grade_code

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `exercise` | 是 | 原样传回 `generate_code_exercise` 返回的习题对象 |
| `code` | 是 | 学生提交的 Python 代码 |

判分在受限子进程中运行；含 `subprocess`、`os.system`、`open(` 等调用会被拒绝。

## 总结与学习日志

### summarize_session

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `session_id` | 是 | 要总结的会话 id |

返回 `title`、`summary`、`points` 等；保存前先征求用户确认。

### save_summary

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `title` | 是 | 标题 |
| `content` | 是 | 总结正文（使用 `summarize_session` 返回的原文） |
| `session_id` | 否 | 来源会话 id |

### study_logs

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `limit` | 否 | 返回条数上限 |

### study_summary

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `days` | 否 | 统计最近天数 |

返回今日学习概览与待复习数。

## 项目探索

### explorer_upload

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `path` | 是 | 本地 zip 压缩包的绝对路径（≤60MB） |

### explorer_projects

无参数。列出已上传的探索项目。

### explore_project

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `project_id` | 是 | 项目 id |
| `question` | 是 | 关于该项目的问题 |

回答结构为「结论 / 依据 / 下一步」，依据中标注来源文件。

### explorer_report

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `project_id` | 是 | 项目 id |

返回 Markdown 探索报告。
