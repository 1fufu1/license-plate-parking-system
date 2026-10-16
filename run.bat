@echo off
title 车牌识别与停车场管理系统
cd /d %~dp0

set "PY="

if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if not defined PY if exist "%~dp0..\_env\Scripts\python.exe" set "PY=%~dp0..\_env\Scripts\python.exe"

if not defined PY (
    python -c "import sys" >nul 2>nul
    if not errorlevel 1 set "PY=python"
)

if not defined PY (
    echo.
    echo [错误] 没有找到可用的 Python 解释器。
    echo 系统里的 python 可能是微软应用商店的占位程序，无法直接运行。
    echo 请安装 Python 3.10 及以上版本，安装时勾选 Add Python to PATH，
    echo 或者在本目录执行 python -m venv .venv 后重新双击本文件。
    echo.
    pause
    exit /b 1
)

echo 使用解释器: %PY%
"%PY%" -c "import PyQt5, cv2, numpy" >nul 2>nul
if errorlevel 1 (
    echo [提示] 正在安装依赖，请稍候...
    "%PY%" -m pip install -r requirements.txt
)

"%PY%" main.py
if errorlevel 1 pause