# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 单文件 exe 打包配置（免装 Python 桌面包）。

在项目根目录执行：
    python desktop/build_exe.py
或直接：
    python -m PyInstaller --noconfirm --clean desktop/TraeAITutor.spec
"""

from pathlib import Path

SPEC_DIR = Path(SPECPATH).resolve()
ROOT = SPEC_DIR.parent
BACKEND = ROOT / "backend"
FRONTEND_DIST = ROOT / "frontend" / "dist"

if not (FRONTEND_DIST / "index.html").is_file():
    raise SystemExit("缺少 frontend/dist/index.html，请先在 frontend 目录执行 npm run build")

a = Analysis(
    [str(SPEC_DIR / "launcher.py")],
    pathex=[str(BACKEND)],
    binaries=[],
    datas=[
        (str(FRONTEND_DIST), "frontend/dist"),
        (str(BACKEND / ".env.example"), "backend"),
    ],
    hiddenimports=[
        "app.main",
        "multipart",
        "python_multipart",
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.http.h11_impl",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "uvicorn.lifespan.off",
        "uvicorn.middleware",
        "uvicorn.middleware.wsgi",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # 桌面轻量版不打包 chromadb（体积大），向量检索自动降级为 SQLite + NumPy；
    # 其余为 pymupdf / onnxruntime 静态分析带出的重型可选依赖，本程序运行不需要
    excludes=[
        "chromadb",
        "torch",
        "torchvision",
        "torchaudio",
        "scipy",
        "pandas",
        "cv2",
        "transformers",
        "tensorflow",
        "onnxruntime",
        "sympy",
        "PIL",
        "sounddevice",
        "pygame",
        "skimage",
        "matplotlib",
        "tkinter",
        "IPython",
        "pytest",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="TraeAITutor",
    icon=str(SPEC_DIR / "assets" / "TraeAITutor.ico"),
    version=str(SPEC_DIR / "version_info.txt"),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
