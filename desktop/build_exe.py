# -*- coding: utf-8 -*-
"""构建免装 Python 的单个 exe，并整理到 release 目录。

用法（项目根目录）：
    python desktop/build_exe.py
产物：
    release/TraeAITutor-exe-v1.1.0/TraeAITutor.exe
    release/TraeAITutor-exe-v1.1.0/使用说明.txt
    release/TraeAITutor-exe-v1.1.0.zip
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "desktop" / "TraeAITutor.spec"
RELEASE_DIR = ROOT / "release" / "TraeAITutor-exe-v1.1.0"
ZIP_PATH = ROOT / "release" / "TraeAITutor-exe-v1.1.0.zip"

USAGE_TEXT = """Trae AI 学习助手 · 免安装版 v1.1.0

【使用步骤】
1. 双击 TraeAITutor.exe（无需安装 Python，首次启动需等待几秒解压）。
2. 首次运行会在 %APPDATA%\\TraeAITutor1.1\\.env 生成配置文件并自动用记事本打开，
   填入 DEEPSEEK_API_KEY=（或 DOUBAO_API_KEY=）保存后，回到控制台按回车继续。
3. 控制台打印服务地址后会自动打开应用窗口；关闭控制台窗口即退出。

【数据位置】
- 资料、题目、日志等数据保存在 %APPDATA%\\TraeAITutor1.1\\data
- 配置文件：%APPDATA%\\TraeAITutor1.1\\.env

【说明】
- 默认端口 8865，被占用时自动顺延到 8884。
- 本包使用 SQLite + NumPy 向量检索（不含 chromadb），功能与桌面版一致。
- 联网搜索、模型调用需要本机可访问外网。
- 若 SmartScreen 提示未知发布者，请选择「更多信息」→「仍要运行」。
"""


def main() -> int:
    if not (ROOT / "frontend" / "dist" / "index.html").is_file():
        print("[错误] 缺少 frontend/dist/index.html，请先构建前端：npm run build")
        return 1

    work_root = Path(tempfile.mkdtemp(prefix="trae_tutor_exe_"))
    dist_out = work_root / "dist"
    work_dir = work_root / "build"
    print(f"[1/3] PyInstaller 构建中，临时目录：{work_root}")
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        str(dist_out),
        "--workpath",
        str(work_dir),
        str(SPEC),
    ]
    result = subprocess.run(command, cwd=str(ROOT))
    if result.returncode != 0:
        print("[错误] PyInstaller 构建失败")
        return result.returncode

    built = dist_out / "TraeAITutor.exe"
    if not built.is_file():
        print("[错误] 未找到生成的 TraeAITutor.exe")
        return 1

    print("[2/3] 整理发布目录")
    if RELEASE_DIR.exists():
        shutil.rmtree(RELEASE_DIR)
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    target = RELEASE_DIR / "TraeAITutor.exe"
    shutil.copy2(built, target)
    (RELEASE_DIR / "使用说明.txt").write_text(USAGE_TEXT, encoding="utf-8-sig")
    print(f"  {target.name}: {target.stat().st_size / 1024 / 1024:.1f} MB")

    print("[3/3] 打包 zip")
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(RELEASE_DIR.rglob("*")):
            if path.is_file():
                archive.write(path, f"TraeAITutor-exe/{path.relative_to(RELEASE_DIR).as_posix()}")
    print(f"  {ZIP_PATH.name}: {ZIP_PATH.stat().st_size / 1024 / 1024:.1f} MB")

    shutil.rmtree(work_root, ignore_errors=True)
    print("[完成] 免安装 exe 已生成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
