# AI Tutor MCP 服务

`mcp/server.mjs` 是一个**零依赖**的 Node.js MCP stdio 服务（Node.js 18+），把本机 AI Tutor 后端（FastAPI，默认 `http://127.0.0.1:8865`）封装为 21 个标准 MCP 工具。

它不绑定任何特定客户端：Claude Desktop、Claude Code、Cursor、Codex、Trae、Windsurf 以及自研 Agent 都可以接入。

## 前置条件

1. 启动本机 AI Tutor 服务（三选一）：
   - 免安装版：双击 `TraeAITutor.exe`
   - 桌面源码包：双击 `启动 Trae 学习助手.bat`
   - 源码运行：`python desktop/launcher.py`，或 `cd backend && python -m uvicorn app.main:app --host 127.0.0.1 --port 8865`
2. 确认 `http://127.0.0.1:8865/api/health` 可访问（端口被占用时自动顺延到 8865~8884，MCP 服务会自动探测）。
3. 安装 Node.js 18+（无需 `npm install`，服务无第三方依赖）。

## 环境变量

| 变量 | 说明 |
| --- | --- |
| `AI_TUTOR_API` | 可选，指定后端地址，如 `http://127.0.0.1:8870` |
| `TRAE_TUTOR_API` | 可选，旧配置兼容名（优先级低于 `AI_TUTOR_API`） |

不设置时自动探测 `127.0.0.1:8865` 到 `8884`，最后尝试 `8000`。

## 通用配置示例

把下面的绝对路径替换为本仓库 `mcp/server.mjs` 的实际路径：

```json
{
  "mcpServers": {
    "ai-tutor": {
      "command": "node",
      "args": ["/absolute/path/to/ai-tutor/mcp/server.mjs"],
      "env": {
        "AI_TUTOR_API": "http://127.0.0.1:8865"
      }
    }
  }
}
```

示例文件见 [config.example.json](config.example.json)。

## 各客户端接入

### Claude Desktop

编辑 `%APPDATA%\Claude\claude_desktop_config.json`（macOS 为 `~/Library/Application Support/Claude/claude_desktop_config.json`），合并 `mcpServers` 配置后重启 Claude Desktop：

```json
{
  "mcpServers": {
    "ai-tutor": {
      "command": "node",
      "args": ["C:/path/to/ai-tutor/mcp/server.mjs"]
    }
  }
}
```

同时把 `skills/ai-tutor/` 复制到 Claude 的技能目录（或项目 `.claude/skills/ai-tutor/`），Claude 会在合适场景自动加载技能说明。

### Claude Code

```bash
claude mcp add ai-tutor -- node /absolute/path/to/ai-tutor/mcp/server.mjs
# 技能：复制到项目或用户技能目录
mkdir -p .claude/skills && cp -r /absolute/path/to/ai-tutor/skills/ai-tutor .claude/skills/
```

### Cursor

在项目根目录创建 `.cursor/mcp.json`：

```json
{
  "mcpServers": {
    "ai-tutor": {
      "command": "node",
      "args": ["/absolute/path/to/ai-tutor/mcp/server.mjs"]
    }
  }
}
```

技能放置：`.cursor/skills/ai-tutor/` 或按 Cursor 当前版本的 Skills 目录说明放置。

### Codex

编辑 `~/.codex/config.toml`：

```toml
[mcp_servers.ai-tutor]
command = "node"
args = ["/absolute/path/to/ai-tutor/mcp/server.mjs"]
env = { AI_TUTOR_API = "http://127.0.0.1:8865" }
```

### Trae

方式一（MCP 配置）：在 Trae 的 MCP 设置中添加与上面相同的 `mcpServers` JSON，或把仓库 `.mcp.json` 模板中的路径改为绝对路径。

方式二（插件包）：运行 `python scripts/package_trae_plugin.py`，使用 `release/trae-ai-tutor-plugin-v1.1.0.zip`（含 `.trae-plugin/plugin.json`、技能与 MCP 服务）。

### 其他 MCP 客户端 / 自研 Agent

任何支持 stdio MCP 的客户端，只需启动命令：

```bash
node /absolute/path/to/ai-tutor/mcp/server.mjs
```

并通过环境变量 `AI_TUTOR_API` 指定后端地址即可。

## 工具列表

共 21 个工具：`health`、`list_documents`、`upload_document`、`ask`、`generate_quiz`、`submit_answer`、`due_reviews`、`wrongbook`、`create_tree`、`ask_tree_node`、`generate_code_exercise`、`grade_code`、`summarize_session`、`save_summary`、`study_logs`、`study_summary`、`explorer_projects`、`explore_project`、`explorer_report`、`explorer_upload`、`web_search`。

参数与说明见 [skills/ai-tutor/references/tools.md](../skills/ai-tutor/references/tools.md)。

## 自检

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}' '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | node mcp/server.mjs
```

应返回 `serverInfo.name = ai-tutor` 以及 21 个工具。
