# 参与贡献

感谢关注 AI Tutor！欢迎提交 Issue、Pull Request 或改进文档。

## 开发环境

1. 按 [README.md](README.md)「方式二」配置后端与前端；建议使用独立虚拟环境。
2. 前端开发时可分别启动：

```bash
# 终端 1：后端
cd backend && python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8865

# 终端 2：前端（Vite 开发服务器）
cd frontend && npm run dev
```

3. Python 语法自检：`python -m py_compile backend/app/*.py`
4. MCP 服务自检：`node --check mcp/server.mjs`

## 风格约定

- Python：4 空格缩进，类型注解，注释用中文，保持现有模块职责清晰。
- 前端：函数组件 + Hooks，沿用 `frontend/src/styles.css` 的 CSS 变量与现有类名风格。
- 文案：界面与文档以中文为主，关键入口保留英文关键词，便于搜索。
- 不要提交 `backend/.env`、`backend/data/`、`frontend/node_modules/`、`frontend/dist/`、`release/`。

## 提交 PR

1. 从 `main` 新建分支：`feat/xxx` 或 `fix/xxx`。
2. 说明改动内容、验证方式与影响范围；界面改动建议附截图。
3. 若改动 MCP 工具或技能说明，同步更新：
   - `mcp/server.mjs`（工具定义与实现）
   - `skills/ai-tutor/SKILL.md` 与 `skills/ai-tutor/references/tools.md`
4. 若改动 API，同步更新 `docs/ARCHITECTURE.md`。
5. 确认 `python -m py_compile backend/app/*.py`、`node --check mcp/server.mjs` 与 `npm run build` 通过。

## 报告问题

- 功能缺陷请附操作系统、Python / Node 版本、复现步骤与报错日志（注意隐去 API Key 与个人资料）。
- 安全问题请按 [SECURITY.md](SECURITY.md) 私下报告。
