@echo off
rem 打包成免安装版：dist\PrivacyGuard\PrivacyGuard.exe + 同名 zip
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo 请先运行 setup.bat 创建虚拟环境。
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pyinstaller || goto :err
".venv\Scripts\python.exe" -m PyInstaller privacy_guard.spec --noconfirm --clean || goto :err
copy /y README.md "dist\PrivacyGuard\README.md" >nul
copy /y config.example.json "dist\PrivacyGuard\config.example.json" >nul
powershell -NoProfile -Command "Compress-Archive -Path 'dist\PrivacyGuard' -DestinationPath 'dist\PrivacyGuard-portable.zip' -Force"
echo.
echo 完成：dist\PrivacyGuard\PrivacyGuard.exe
echo 便携包：dist\PrivacyGuard-portable.zip
pause
exit /b 0

:err
echo.
echo 打包失败，请查看上面的错误信息。
pause
exit /b 1
