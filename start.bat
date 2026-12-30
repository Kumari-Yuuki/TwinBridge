@echo off
chcp 65001 >nul
cd /d "%~dp0"
if "%~1"=="" (
    if exist "dist\TwinBridge\TwinBridge.exe" (
        start "" "dist\TwinBridge\TwinBridge.exe"
        exit /b
    )
    if exist "dist\Hyperion3PC\Hyperion3PC.exe" (
        start "" "dist\Hyperion3PC\Hyperion3PC.exe"
        exit /b
    )
)
call "%~dp0scripts\find_python.cmd"
if errorlevel 1 (
    pause
    exit /b 1
)
if not exist "%~dp0.venv\Scripts\python.exe" (
    "%HYPERION_PY%" -c "import PyQt6, bleak, vgamepad" >nul 2>&1
    if errorlevel 1 (
        if exist "%~dp0requirements.txt" (
            echo [首次运行] 未检测到运行环境，正在自动创建 .venv 并安装依赖，请稍候...
            "%HYPERION_PY%" -m venv "%~dp0.venv"
            if errorlevel 1 (
                echo [错误] 自动创建 .venv 失败。
                pause
                exit /b 1
            )
            set "VGAMEPAD_SKIP_VIGEMBUS_INSTALL=true"
            "%~dp0.venv\Scripts\python.exe" -m pip install -r "%~dp0requirements.txt"
            if errorlevel 1 (
                echo [错误] 自动安装依赖失败，请检查网络连接。
                pause
                exit /b 1
            )
            call "%~dp0scripts\find_python.cmd"
            if errorlevel 1 (
                pause
                exit /b 1
            )
        )
    )
)
if "%~1"=="" (
    powershell -NoProfile -Command "Start-Process -FilePath $env:HYPERION_PYW -ArgumentList '"%~dp0gui_main.py"' -WorkingDirectory '%~dp0' -Verb RunAs"
    exit /b
)
"%HYPERION_PY%" hyperion3_pc.py %*
pause
