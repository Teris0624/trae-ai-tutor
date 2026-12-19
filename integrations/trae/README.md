# Trae 学习助手（Trae 插件包装）

本目录是 AI Tutor 的 Trae 插件包装层：把通用的 `skills/ai-tutor/` 技能与 `mcp/server.mjs` 服务组装成 Trae 插件清单（`.trae-plugin/plugin.json`）与市场提交包。

- 通用技能说明：`skills/ai-tutor/SKILL.md`
- 通用 MCP 服务：`mcp/server.mjs`
- 安装与使用：见仓库根目录 [README.md](../../README.md) 与 [mcp/README.md](../../mcp/README.md)

## 打包 Trae 插件

在仓库根目录执行：

```bash
python scripts/package_trae_plugin.py
```

产物位于 `release/`：

- `trae-ai-tutor-plugin-v1.1.0.zip`：Trae 插件包（含 `.trae-plugin/plugin.json`、`.mcp.json`、`server/main.mjs`、`skills/ai-tutor/`、图标与说明）
- `ai-tutor-skill-v1.1.0.zip`：通用技能包（任何支持 Agent Skills 的客户端都可使用）

打包脚本会自动校验 `plugin.json` 中引用的图标、技能目录与 MCP 配置均存在。

## 说明

- Trae CN 3.4.36 的插件市场当前只提供「从市场添加」，没有本地插件导入入口；在当前版本请使用通用技能 + MCP 配置，或等待市场审核通过。
- 其他客户端（Claude Desktop / Claude Code / Cursor / Codex 等）请直接复用 `skills/ai-tutor/` 与 `mcp/server.mjs`，配置方式见 [mcp/README.md](../../mcp/README.md)。
