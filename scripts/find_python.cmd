@echo off
set "HYPERION_PY="
set "HYPERION_PYW="
for %%I in ("%~dp0..") do set "_HP_ROOT=%%~fI"

if defined HYPERION_PYTHON (
    if exist "%HYPERION_PYTHON%" (
        set "HYPERION_PY=%HYPERION_PYTHON%"
        set "HYPERION_PYW=%HYPERION_PYTHON%"
        goto :resolved
    )
    for /f "delims=" %%P in ('where "%HYPERION_PYTHON%" 2^>nul') do (
        set "HYPERION_PY=%%P"
        set "HYPERION_PYW=%%P"
        goto :resolved
    )
)

if exist "%_HP_ROOT%\.venv\Scripts\python.exe" (
    set "HYPERION_PY=%_HP_ROOT%\.venv\Scripts\python.exe"
    if exist "%_HP_ROOT%\.venv\Scripts\pythonw.exe" (
        set "HYPERION_PYW=%_HP_ROOT%\.venv\Scripts\pythonw.exe"
    ) else (
        set "HYPERION_PYW=%_HP_ROOT%\.venv\Scripts\python.exe"
    )
    goto :resolved
)

if exist "%_HP_ROOT%\venv\Scripts\python.exe" (
    set "HYPERION_PY=%_HP_ROOT%\venv\Scripts\python.exe"
    if exist "%_HP_ROOT%\venv\Scripts\pythonw.exe" (
        set "HYPERION_PYW=%_HP_ROOT%\venv\Scripts\pythonw.exe"
    ) else (
        set "HYPERION_PYW=%_HP_ROOT%\venv\Scripts\python.exe"
    )
    goto :resolved
)

where py >nul 2>&1
if not errorlevel 1 (
    for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable) if sys.version_info >= (3, 11) else None" 2^>nul') do (
        if exist "%%P" (
            set "HYPERION_PY=%%P"
            for %%D in ("%%~dpPpythonw.exe") do (
                if exist "%%~fD" (
                    set "HYPERION_PYW=%%~fD"
                ) else (
                    set "HYPERION_PYW=%%P"
                )
            )
            goto :resolved
        )
    )
)

for /f "delims=" %%P in ('where python 2^>nul') do (
    if exist "%%P" (
        set "HYPERION_PY=%%P"
        for %%D in ("%%~dpPpythonw.exe") do (
            if exist "%%~fD" (
                set "HYPERION_PYW=%%~fD"
            ) else (
                set "HYPERION_PYW=%%P"
            )
        )
        goto :resolved
    )
)

echo [错误] 未找到可用的 Python 3.11+ 环境。请先安装 Python 3.11/3.12 或创建 .venv 并安装 requirements.txt。
set "_HP_ROOT="
exit /b 1

:resolved
set "_HP_ROOT="
exit /b 0
