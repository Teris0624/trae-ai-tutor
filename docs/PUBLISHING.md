# 发布到 GitHub 的完整步骤

本仓库目录已经是清理后的「可提交」形态：不包含 API Key、本地数据、依赖目录、前端构建产物与二进制发布包。下面是从本地目录到公开 GitHub 仓库的建议流程。

## 1. 发布前检查

```bash
# 确认没有敏感文件或本地数据
find . -name ".env" -o -name "*.pyc" -o -name "node_modules" -o -name "dist" -o -name "data" -o -name "release"

# 确认没有硬编码密钥（正常应无输出）
grep -rn "sk-[A-Za-z0-9]" --include="*.py" --include="*.js" --include="*.jsx" --include="*.mjs" --include="*.json" --include="*.md" .
```

- [ ] `backend/.env` 未被复制（只保留 `backend/.env.example`）
- [ ] `backend/data/`、`frontend/node_modules/`、`frontend/dist/`、`release/` 不存在或未被跟踪
- [ ] `LICENSE` 中的版权人已改为你的名字或组织（如果愿意）
- [ ] `README.md` 中的 GitHub 地址占位符 `<your-name>` 已替换
- [ ] `integrations/trae/.trae-plugin/plugin.json` 的开发者名称可按需修改

## 2. 初始化 Git 仓库

当前目录**尚未**初始化 git，也未创建任何提交。确认后执行：

```bash
git init -b main
git add .
git status                      # 目视确认没有 .env / data / node_modules / release
git commit -m "feat: AI Tutor v1.1.0 with portable skill, MCP server and PWA"
git tag -a v1.1.0 -m "AI Tutor v1.1.0"
```

建议提交身份（如未全局配置）：

```bash
git config user.name "你的名字"
git config user.email "you@example.com"
```

## 3. 创建 GitHub 仓库并推送

在 GitHub 网页新建空仓库，例如 `trae-ai-tutor`（**不要**勾选 README / .gitignore / License，避免首次推送冲突），然后：

```bash
git remote add origin https://github.com/<your-name>/trae-ai-tutor.git
git push -u origin main
git push origin v1.1.0
```

更推荐使用 SSH 或 `gh repo create`：

```bash
gh repo create trae-ai-tutor --public --source=. --remote=origin --push
```

## 4. 创建 Release 并上传附件

二进制包不进入 Git 仓库，作为 Release 附件发布：

```bash
# 在原始开发目录构建，而非在发布仓库里提交产物
# 1) 前端
cd frontend && npm ci && npm run build
# 2) 免安装 exe（需 pip install pyinstaller pillow）
python desktop/build_exe.py
# 3) Trae 插件包 + 通用技能包（也可在发布仓库执行）
python scripts/package_trae_plugin.py
```

把以下文件上传到 Release `v1.1.0`：

- `TraeAITutor-exe-v1.1.0.zip`
- `TraeAITutor-desktop-v1.1.0.zip`
- `trae-ai-tutor-plugin-v1.1.0.zip`
- `ai-tutor-skill-v1.1.0.zip`

Release 说明可直接参考 [docs/CHANGELOG.md](CHANGELOG.md) 的 v1.1.0 段落。

## 5. 仓库设置建议

- **Description**：`Local-first AI study assistant: cited Q&A, quizzes, spaced repetition, portable skill + MCP server.`
- **Topics**：`ai-tutor`、`learning`、`mcp`、`agent-skills`、`fastapi`、`react`、`rag`、`pwa`、`web-search`、`local-first`
- **Website**：可填 Releases 地址或暂时留空
- **Social preview**：上传一张 1280×640 的界面截图或项目宣传图
- **功能开关**：如不需要 Discussions / Wiki 可保持关闭；Issues 建议开启
- **分支保护**：个人项目可暂不设置；团队协作可要求 PR 审核
- **SECURITY**：GitHub 会自动识别 `SECURITY.md`

## 6. 通用 Skill 的分发

- 本仓库的 `skills/ai-tutor/` 本身就是标准 Agent Skills 目录，可直接被支持该标准的客户端加载。
- 在 Releases 提供 `ai-tutor-skill-v1.1.0.zip` 供用户下载后放入自己的技能目录。
- 任何 MCP 客户端都可用 `mcp/server.mjs`；配置示例见 [mcp/README.md](../mcp/README.md)。
- Trae 用户额外提供 `trae-ai-tutor-plugin-v1.1.0.zip`；如需上架 Trae 市场，使用 `integrations/trae/提交说明.md` 中的材料。

## 7. 后续版本流程

1. 更新版本号：`integrations/trae/.trae-plugin/plugin.json`、`desktop/build_exe.py` 与 `mcp/server.mjs`（如需要）。
2. 更新 `docs/CHANGELOG.md` 与 `README.md`。
3. 提交代码并打标签：`git tag -a v1.2.0 -m "..." && git push origin v1.2.0`。
4. 重新构建前端 / exe / 插件包，并创建新的 GitHub Release 上传附件。

## 8. 常见问题

- **误提交了 `.env` 或 Key**：立即在对应平台吊销 Key；若已推送，需重写历史（`git filter-repo`）并强制推送，且通知协作者重新克隆。
- **仓库体积过大**：确认没有提交 `node_modules/`、`frontend/dist/`、`release/` 或 `backend/data/`；它们都已在 `.gitignore` 中。
- **中文文件名**：仓库使用 UTF-8；`integrations/trae/提交说明.md` 等中文文件名在 GitHub 可正常显示。
- **模型 Key 泄露在截图中**：发布截图前遮挡配置面板中的 Key。
