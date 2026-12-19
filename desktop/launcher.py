r"""AI Tutor（Trae 学习助手）桌面启动器。
职责：
1. 将数据目录固定到用户目录（%APPDATA%\TraeAITutor1.1\data），避免写进安装目录；
2. 在本机启动 FastAPI 服务（默认 127.0.0.1:8865，被占用时自动顺延到 8884）；
3. 等待服务健康后，用 Edge / Chrome 的应用窗口模式打开界面，形成独立桌面应用体验。

关闭控制台窗口即可退出服务。
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False)) and hasattr(sys, "_MEIPASS")
ROOT = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
ENV_EXAMPLE_CANDIDATES = (
    BACKEND_DIR / ".env.example",
    ROOT / ".env.example",
)
APP_NAME = "TraeAITutor1.1"
DEFAULT_PORT = 8865
PORT_RANGE = 20
WINDOW_SIZE = "1360,900"

BROWSER_CANDIDATES = (
    ("PROGRAMFILES", "Microsoft/Edge/Application/msedge.exe"),
    ("PROGRAMFILES(X86)", "Microsoft/Edge/Application/msedge.exe"),
    ("LOCALAPPDATA", "Microsoft/Edge/Application/msedge.exe"),
    ("PROGRAMFILES", "Google/Chrome/Application/chrome.exe"),
    ("PROGRAMFILES(X86)", "Google/Chrome/Application/chrome.exe"),
    ("LOCALAPPDATA", "Google/Chrome/Application/chrome.exe"),
)


def say(message: str = "") -> None:
    print(message, flush=True)


def appdata_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


# 打包为 exe 后程序目录是只读临时目录，配置文件改存到用户数据目录
ENV_FILE = (appdata_dir() / ".env") if FROZEN else (BACKEND_DIR / ".env")


def read_env_keys() -> None:
    """从配置文件读取环境变量，供启动前校验。"""
    if not ENV_FILE.is_file():
        return
    for raw in ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def ensure_env_file() -> bool:
    """确保 backend/.env 存在；返回是否可以继续启动。"""
    if ENV_FILE.is_file():
        read_env_keys()
    else:
        template = next(
            (path for path in ENV_EXAMPLE_CANDIDATES if path.is_file()), None
        )
        if template is None:
            say("未找到 backend/.env，且缺少 .env.example 模板，无法继续。")
            return False
        ENV_FILE.write_text(
            template.read_text(encoding="utf-8", errors="replace"), encoding="utf-8"
        )
        read_env_keys()
        say(f"已根据模板生成配置文件：{ENV_FILE}")

    if os.environ.get("DEEPSEEK_API_KEY", "").strip() or os.environ.get(
        "DOUBAO_API_KEY", ""
    ).strip():
        return True

    say("")
    say("首次启动需要先填写模型 API Key：")
    say(f"  配置文件：{ENV_FILE}")
    say("  请把 DEEPSEEK_API_KEY=（或 DOUBAO_API_KEY=）填上并保存（Ctrl+S）。")
    say("")
    if os.environ.get("TRAE_TUTOR_NO_EDITOR", "").strip().lower() not in {
        "1",
        "true",
        "yes",
        "on",
    }:
        try:
            subprocess.Popen(["notepad.exe", str(ENV_FILE)])
        except OSError:
            pass

    while True:
        try:
            input("填好并保存后按回车继续启动（直接关闭本窗口则退出）：")
        except (EOFError, KeyboardInterrupt):
            return False
        for raw in ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ[key.strip()] = value.strip().strip('"').strip("'")
        if os.environ.get("DEEPSEEK_API_KEY", "").strip() or os.environ.get(
            "DOUBAO_API_KEY", ""
        ).strip():
            say("已检测到 API Key，继续启动。")
            return True
        say("仍未检测到 Key，请确认已在记事本中保存（Ctrl+S）后再按回车。")


def is_tutor_health(port: int) -> bool:
    url = f"http://127.0.0.1:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=0.8) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return "vector_backend" in payload
    except (urllib.error.URLError, OSError, ValueError):
        return False


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def preferred_port() -> int:
    try:
        return int(os.environ.get("TRAE_TUTOR_PORT", "") or DEFAULT_PORT)
    except ValueError:
        return DEFAULT_PORT


def server_host() -> str:
    return os.environ.get("TRAE_TUTOR_HOST", "").strip() or "127.0.0.1"


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return ""


def pick_port() -> int:
    preferred = preferred_port()
    for offset in range(PORT_RANGE):
        port = preferred + offset
        if port_free(port):
            return port
    raise RuntimeError(f"{preferred}~{preferred + PORT_RANGE} 端口都被占用，请先关闭其他实例")


def find_browser() -> Path | None:
    for env_name, relative in BROWSER_CANDIDATES:
        base = os.environ.get(env_name)
        if not base:
            continue
        candidate = Path(base) / relative
        if candidate.is_file():
            return candidate
    for name in ("msedge", "chrome"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def open_app_window(url: str) -> None:
    browser = find_browser()
    if browser:
        profile = appdata_dir() / "browser-profile"
        try:
            subprocess.Popen(
                [
                    str(browser),
                    f"--app={url}",
                    f"--window-size={WINDOW_SIZE}",
                    f"--user-data-dir={profile}",
                    "--no-first-run",
                    "--no-default-browser-check",
                ]
            )
            return
        except OSError:
            pass
    webbrowser.open(url)


def wait_and_open(port: int) -> None:
    url = f"http://127.0.0.1:{port}/"
    for _ in range(120):
        if is_tutor_health(port):
            say(f"已启动：{url}")
            if os.environ.get("TRAE_TUTOR_NO_BROWSER", "").strip().lower() in {
                "1",
                "true",
                "yes",
                "on",
            }:
                say("已按 TRAE_TUTOR_NO_BROWSER 跳过打开窗口")
                return
            open_app_window(url)
            return
        time.sleep(0.5)
    say("服务启动超时，请检查控制台日志。")


def main() -> int:
    try:
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass

    os.environ.setdefault("DATA_DIR", str(appdata_dir() / "data"))
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")

    say("=" * 52)
    say("  Trae AI 学习助手 · 桌面版")
    say("=" * 52)

    if not ensure_env_file():
        return 1

    preferred = preferred_port()
    if is_tutor_health(preferred):
        say(f"检测到已在运行的服务，直接打开窗口：http://127.0.0.1:{preferred}/")
        open_app_window(f"http://127.0.0.1:{preferred}/")
        return 0

    port = pick_port()
    sys.path.insert(0, str(BACKEND_DIR))

    try:
        import uvicorn

        from app.main import app
    except ImportError as exc:
        say(f"依赖缺失：{exc}")
        if FROZEN:
            say("程序包不完整，请重新下载完整的 TraeAITutor.exe。")
        else:
            say("请先双击「安装依赖.bat」或执行 pip install -r requirements-desktop.txt")
        return 1

    host = server_host()
    say(f"数据目录：{os.environ['DATA_DIR']}")
    say(f"服务地址：http://127.0.0.1:{port}/　（关闭本窗口即退出）")
    if host in {"0.0.0.0", "::"}:
        ip = lan_ip()
        if ip:
            say(f"手机访问：http://{ip}:{port}/（需与电脑处于同一局域网）")
    say("")

    threading.Thread(target=wait_and_open, args=(port,), daemon=True).start()

    server = uvicorn.Server(
        uvicorn.Config(app, host=host, port=port, log_level="info", access_log=False)
    )
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    say("服务已退出。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
