@echo off
rem 打包安装包。默认用 Python 脚本生成自解压安装器（不需要额外工具）；
rem 若装了 Inno Setup 6，也会用 Inno 脚本再生成一份更小的安装包。
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo 请先运行 setup.bat 创建虚拟环境。
    pause
    exit /b 1
)
if not exist "dist\PrivacyGuard\PrivacyGuard.exe" (
    echo 缺少 dist\PrivacyGuard\PrivacyGuard.exe，请先运行 build_exe.bat
    pause
    exit /b 1
)

echo [1/2] 生成自解压安装器...
".venv\Scripts\python.exe" tools\build_installer.py || goto :err

set "ISCC="
for %%p in (
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    "C:\Program Files\Inno Setup 6\ISCC.exe"
    "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
) do if exist %%p set "ISCC=%%~p"
if "%ISCC%"=="" (
    echo [2/2] 未检测到 Inno Setup，跳过（自解压安装器已可用）。
) else (
    echo [2/2] 用 Inno Setup 生成安装包...
    "%ISCC%" /Qp "installer\privacy_guard.iss"
)

echo.
echo 完成：dist\inst\PrivacyGuard-Setup.exe
pause
exit /b 0

:err
echo 打包失败，请查看上面的错误信息。
pause
exit /b 1
