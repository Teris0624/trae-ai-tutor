# Trae AI Tutor · 本地 AI 学习助手

把本地 PDF / DOCX 资料变成一位会出题、会复习、可联网查证的 AI 家教。数据与模型 Key 留在本机，回答带原文引用。

An open-source, local-first AI study assistant: cited Q&A over your own documents, auto-generated quizzes, spaced-repetition reviews, project exploration, and key-free web / deep search. Ships as a desktop app, a single-file Windows exe, and a **portable Agent Skill + MCP server** that works with any MCP-capable client (Claude Desktop, Claude Code, Cursor, Codex, Trae, …).

> 当前版本：v1.1.0 · 许可证：MIT · 技术栈：FastAPI + React + SQLite/Chroma + 零依赖 Node MCP

## 功能特性

- **资料答疑**：上传 PDF / DOCX 自动解析分块；回答带 `[S1]` 式原文引用，引用编号会校验，可点回来源。
- **对话总结入库**：把一段答疑会话总结成标题、概括与知识点，确认后作为可检索笔记写回知识库。
- **出题与遗忘曲线**：基于资料生成练习、自动判分，错题进入错题本，按 SM-2 安排复习，启动时提醒到期题目。
- **学习日志**：自动记录答疑、出题、判分、总结、探索等 8 类事件，提供今日概览与时间线。
- **探索者模式**：上传项目 zip，AI 带相关文件内容作答（结论 / 依据 / 下一步），并导出 Markdown 探索报告。
- **联网搜索**：免 Key，中文查询优先 360、英文 / 代码优先 Bing，失败自动降级；并行抓取正文、过滤垃圾结果，5 分钟缓存。
- **查询改写与深度搜索**：问句自动改写为关键词；深度搜索按信息缺口多轮补搜、跨轮合并去重并生成带 `[W#]` 引用的汇总。
- **自定义导航与 PWA**：可自由勾选 / 排序功能；支持添加到主屏幕、离线壳与移动端布局。
- **通用 Skill + MCP**：21 个 MCP 工具，零第三方依赖，任何 MCP 客户端可用；不绑定 Trae。
- **免安装 exe**：单文件约 68MB，无需安装 Python，双击即用。

## 界面与架构

```
┌──────────────────────────── 浏览器 / 桌面窗口 / PWA ────────────────────────────┐
│  React + Vite（知识库 / 答疑 / 练习 / 问题树 / 错题本 / 学习日志 / 探索者 / 联网搜索）│
└───────────────────────────────────┬───────────────────────────────────────────┘
                                    │ HTTP / SSE
┌───────────────────────────────────▼───────────────────────────────────────────┐
│                         FastAPI 后端（默认 127.0.0.1:8865）                     │
│  资料解析 · 检索 · 答疑 / 校验 · 出题判分 · SM-2 复习 · 摘要 · 学习日志 · 研究搜索 │
│  SQLite（13 张表）+ Chroma / SQLite-NumPy 向量降级                             │
└───────────────┬───────────────────────────────────┬───────────────────────────┘
                │                                   │
    ┌───────────▼───────────┐           ┌───────────▼───────────────────────────┐
    │ DeepSeek / 豆包模型 API │           │ 任意 MCP 客户端                        │
    └───────────────────────┘           │  skills/ai-tutor + mcp/server.mjs     │
                                        └───────────────────────────────────────┘
```

更详细的模块说明见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 快速开始

### 方式一：下载发布包（推荐普通用户）

前往 GitHub **Releases** 下载对应附件：

| 文件 | 说明 |
| --- | --- |
| `TraeAITutor-exe-v1.1.0.zip` | 免安装单文件 exe（Windows），解压双击 `TraeAITutor.exe` |
| `TraeAITutor-desktop-v1.1.0.zip` | 桌面源码包，含启动 / 安装依赖脚本 |
| `trae-ai-tutor-plugin-v1.1.0.zip` | Trae 插件包（含清单、技能与 MCP 服务） |
| `ai-tutor-skill-v1.1.0.zip` | 通用 Skill 包（任意支持 Agent Skills 的客户端） |

首次启动会生成配置文件并提示填入 `DEEPSEEK_API_KEY` 或 `DOUBAO_API_KEY`。资料与学习记录保存在 `%APPDATA%\TraeAITutor1.1\data`。联网搜索无需 Key。

### 方式二：从源码运行（开发 / 二次开发）

环境要求：Python 3.10+、Node.js 18+（仅 MCP 客户端需要）。

```bash
git clone https://github.com/<your-name>/trae-ai-tutor.git
cd trae-ai-tutor

# 1. 后端依赖（完整版含 chromadb；轻量版自动使用 SQLite + NumPy 向量）
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r backend/requirements.txt        # 或 requirements-desktop.txt

# 2. 配置模型 Key
cp backend/.env.example backend/.env           # 编辑填入 DEEPSEEK_API_KEY 或 DOUBAO_API_KEY

# 3. 构建前端
cd frontend && npm ci && npm run build && cd ..

# 4. 启动（任选其一）
python desktop/launcher.py
# 或：cd backend && python -m uvicorn app.main:app --host 127.0.0.1 --port 8865
```

打开 `http://127.0.0.1:8865/`。后端健康检查：`GET /api/health`。

### 方式三：作为通用 Skill + MCP 使用（Claude / Cursor / Codex / Trae / 任意 MCP 客户端）

1. 先启动本地 AI Tutor 服务（见上）。
2. 把 `skills/ai-tutor/` 复制到客户端的 Skills 目录（例如 Claude Code / Trae 的技能目录），技能名 `ai-tutor`。
3. 配置 MCP 服务启动命令：

```bash
node /absolute/path/to/ai-tutor/mcp/server.mjs
```

仓库根目录的 [.mcp.json](.mcp.json) 可作为项目级 MCP 配置直接使用（Claude Code、Trae 等支持项目级 `.mcp.json` 的客户端），其他客户端配置示例见 [mcp/README.md](mcp/README.md)。

- 技能入口：[skills/ai-tutor/SKILL.md](skills/ai-tutor/SKILL.md)
- 工具参数参考：[skills/ai-tutor/references/tools.md](skills/ai-tutor/references/tools.md)
- MCP 客户端配置：[mcp/README.md](mcp/README.md)

## 配置项

配置文件：`backend/.env`（从 [backend/.env.example](backend/.env.example) 复制），源码支持的环境变量如下：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `CHAT_PROVIDER` | `deepseek` | 对话模型提供方：`deepseek` / `doubao` |
| `DEEPSEEK_API_KEY` / `DOUBAO_API_KEY` | 空 | 模型 API Key（必填其一） |
| `EMBEDDING_PROVIDER` | `local` | `local` 哈希向量（0 积分）或 `openai` 兼容接口 |
| `WEB_SEARCH_ENABLED` | `true` | 联网搜索开关 |
| `WEB_SEARCH_LIMIT` | `8` | 搜索返回条数上限 |
| `WEB_SEARCH_FETCH_PAGES` | `true` | 是否抓取正文 |
| `WEB_SEARCH_REWRITE` | `true` | 是否自动改写查询词 |
| `TRAE_TUTOR_PORT` / `TRAE_TUTOR_HOST` | `8865` / `127.0.0.1` | 服务端口与监听地址（改为 `0.0.0.0` 可局域网访问） |
| `DATA_DIR` | `backend/data` | 数据目录（桌面版固定在 `%APPDATA%\TraeAITutor1.1\data`） |

完整配置与说明见 [backend/.env.example](backend/.env.example)。

## 目录结构

```
.
├── backend/                 FastAPI 后端
│   ├── app/                 解析、检索、答疑、出题、日志、探索者、联网搜索、深度搜索
│   ├── requirements.txt     完整依赖（含 chromadb）
│   └── .env.example         配置模板
├── frontend/                React + Vite 前端（含 PWA manifest 与 Service Worker）
├── desktop/                 Windows 启动器、PyInstaller 配置与 exe 构建脚本
├── mcp/                     通用零依赖 MCP 服务（Node stdio）与客户端配置示例
├── skills/ai-tutor/         通用 Agent Skill（SKILL.md + references/tools.md）
├── integrations/trae/       Trae 插件包装（.trae-plugin/plugin.json、图标、上架说明）
├── scripts/package_trae_plugin.py  组装插件包与通用技能包
├── docs/                    架构、发布指南、更新记录
├── .mcp.json                项目级 MCP 配置模板（ai-tutor）
├── requirements-desktop.txt 轻量依赖（不含 chromadb）
├── 安装依赖.bat             Windows 一键安装依赖脚本
├── 启动 Trae 学习助手.bat   Windows 一键启动脚本
└── LICENSE                  MIT
```

## 构建与打包

```bash
# 前端
cd frontend && npm ci && npm run build

# 免安装 exe（Windows，需 pip install pyinstaller pillow）
python desktop/build_exe.py

# Trae 插件包 + 通用技能包
python scripts/package_trae_plugin.py
```

产物输出到 `release/`（已加入 `.gitignore`，请作为 GitHub Release 附件上传，而不是提交进仓库）。

## 安全与隐私

- 资料、向量、题目、学习记录默认全部保存在本机；只有用户配置的模型 API（以及联网搜索时的搜索引擎请求）会访问外网。
- 不要提交 `backend/.env`、`backend/data/`、`release/` 或个人资料；仓库 `.gitignore` 已默认忽略。
- 代码题判分在受限本地子进程中执行，并拒绝 `subprocess`、`os.system`、`open(` 等调用，但请勿在不可信环境运行任意代码。
- 发现安全问题请参考 [SECURITY.md](SECURITY.md)。

## 参与贡献

欢迎 Issue、PR 与 Star。开发约定、提交规范见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 发布指南

从头整理并发布到 GitHub 的完整步骤（清理敏感信息、许可、git 命令、Releases、标签、Topics 与检查清单）见 [docs/PUBLISHING.md](docs/PUBLISHING.md)。

## 更新记录

见 [docs/CHANGELOG.md](docs/CHANGELOG.md)。

## 许可证

[MIT](LICENSE) © 2026 Trae AI Tutor contributors
