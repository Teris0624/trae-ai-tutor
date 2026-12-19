@echo off
title Trae AI 学习助手
cd /d "%~dp0"
set PYTHONUTF8=1

if not exist "desktop\launcher.py" (
  echo [错误] 未找到 desktop\launcher.py，请确认解压完整。
  pause
  exit /b 1
)

set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo [错误] 未检测到 Python，请先安装 Python 3.10 或更高版本，
  echo        安装时勾选 "Add python.exe to PATH"，然后重新双击本文件。
  pause
  exit /b 1
)

%PY% "desktop\launcher.py"
echo.
echo [提示] 服务已退出。若上方有报错，请核对 backend\.env 中的 DEEPSEEK_API_KEY。
pause
