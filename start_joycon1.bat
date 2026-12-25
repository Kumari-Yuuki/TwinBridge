@echo off
chcp 65001 >nul
cd /d "%~dp0"
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo 正在请求管理员权限以创建 HIDMaestro 虚拟 Joy-Con 1 设备...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -Verb RunAs"
    exit /b
)
call "%~dp0scripts\find_python.cmd"
if errorlevel 1 (
    pause
    exit /b 1
)
"%HYPERION_PY%" hyperion3_pc.py --mode joycon1 %*
pause
