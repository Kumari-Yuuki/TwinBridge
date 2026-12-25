@echo off
chcp 65001 >nul
cd /d "%~dp0"
call "%~dp0scripts\find_python.cmd"
if errorlevel 1 (
    pause
    exit /b 1
)
"%HYPERION_PY%" hyperion3_pc.py --mode xbox %*
pause
