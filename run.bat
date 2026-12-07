@echo off
rem 无控制台窗口启动（托盘常驻）。调试请用 run_console.bat。
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m privacy_guard %*
) else (
    start "" pythonw -m privacy_guard %*
)
