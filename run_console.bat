@echo off
rem 带控制台启动，能看到日志（Ctrl+C 退出）。
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m privacy_guard %*
) else (
    python -m privacy_guard %*
)
pause
