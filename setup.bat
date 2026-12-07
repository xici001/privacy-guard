@echo off
rem 创建本地虚拟环境并安装依赖（只需运行一次）。
setlocal
cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% -m venv .venv || goto :err
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :err
echo.
echo 安装完成。双击 run.bat 启动，或运行 run_console.bat 查看日志。
pause
exit /b 0

:err
echo.
echo 安装失败，请确认已安装 64 位 Python 3.9+ 并加入 PATH。
pause
exit /b 1
