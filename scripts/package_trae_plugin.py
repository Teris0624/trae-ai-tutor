# -*- coding: utf-8 -*-
"""组装 Trae 插件包与通用技能包。

用法（仓库根目录）：
    python scripts/package_trae_plugin.py

产物（release/ 已被 .gitignore 忽略，用于上传到 GitHub Releases）：
    release/trae-ai-tutor-plugin-v1.1.0.zip
    release/ai-tutor-skill-v1.1.0.zip
"""

from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
MCP = ROOT / "mcp" / "server.mjs"
TRAE = ROOT / "integrations" / "trae"
RELEASE = ROOT / "release"
SKIP_PARTS = {"__pycache__", "node_modules", ".git", ".DS_Store"}


def zip_folder(source: Path, target: Path, arc_root: str = "") -> None:
    if target.exists():
        target.unlink()
    files = []
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        if any(part in SKIP_PARTS for part in relative.parts):
            continue
        files.append((path, relative.as_posix()))
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, relative in files:
            archive.write(path, f"{arc_root}{relative}")
    print(f"{target.relative_to(ROOT)}: {len(files)} 个文件, {target.stat().st_size:,} 字节")


def main() -> int:
    manifest_path = TRAE / ".trae-plugin" / "plugin.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    version = manifest.get("version", "1.1.0")
    if manifest.get("name") != "trae-ai-tutor":
        raise SystemExit("plugin.json 的 name 必须为 trae-ai-tutor")
    for key, value in (
        ("logo", manifest.get("interface", {}).get("logo")),
        ("mcp", manifest.get("mcp")),
    ):
        cleaned = (value or "").removeprefix("./")
        target = (TRAE / cleaned).resolve() if cleaned else None
        if not target or not target.exists():
            raise SystemExit(f"plugin.json 的 {key} 引用不存在：{value}")
    skills_ref = (manifest.get("skills") or "").removeprefix("./").rstrip("/")
    if not (ROOT / skills_ref).is_dir():
        raise SystemExit(f"plugin.json 的 skills 引用不存在：{manifest.get('skills')}")
    if not (ROOT / "skills" / "ai-tutor" / "SKILL.md").is_file():
        raise SystemExit("缺少 skills/ai-tutor/SKILL.md")
    if not MCP.is_file():
        raise SystemExit("缺少 mcp/server.mjs")

    RELEASE.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="ai_tutor_plugin_"))
    try:
        build = work / "plugin"
        shutil.copytree(TRAE / ".trae-plugin", build / ".trae-plugin")
        shutil.copytree(TRAE / "assets", build / "assets")
        shutil.copy2(TRAE / ".mcp.json", build / ".mcp.json")
        (build / "server").mkdir()
        shutil.copy2(MCP, build / "server" / "main.mjs")
        shutil.copytree(
            SKILLS,
            build / "skills",
            ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"),
        )
        shutil.copy2(TRAE / "README.md", build / "README.md")
        shutil.copy2(TRAE / "提交说明.md", build / "提交说明.md")
        if (ROOT / "docs" / "CHANGELOG.md").is_file():
            shutil.copy2(ROOT / "docs" / "CHANGELOG.md", build / "CHANGELOG.md")
        zip_folder(build, RELEASE / f"trae-ai-tutor-plugin-v{version}.zip")
    finally:
        shutil.rmtree(work, ignore_errors=True)

    zip_folder(SKILLS, RELEASE / f"ai-tutor-skill-v{version}.zip")
    print("完成：可将 release/*.zip 上传到 GitHub Releases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
