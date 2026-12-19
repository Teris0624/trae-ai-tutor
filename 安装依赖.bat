@echo off
title 安装 Trae 学习助手依赖
cd /d "%~dp0"

if not exist "requirements-desktop.txt" (
  echo [错误] 未找到 requirements-desktop.txt，请确认解压完整。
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

echo 正在安装依赖，首次安装可能需要几分钟...
%PY% -m pip install -r "requirements-desktop.txt"
if errorlevel 1 (
  echo.
  echo [错误] 依赖安装失败，请检查网络后重试。
  echo        国内网络可加镜像：%PY% -m pip install -r requirements-desktop.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
  pause
  exit /b 1
)

echo.
echo [完成] 依赖已安装，现在可以双击「启动 Trae 学习助手.bat」了。
pause
