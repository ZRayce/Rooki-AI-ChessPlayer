@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8:replace

if not exist ".venv\Scripts\python.exe" (
    echo First-time setup detected. Running setup_rooki.ps1...
    powershell -ExecutionPolicy Bypass -File "%~dp0setup_rooki.ps1"
    if errorlevel 1 (
        echo Setup failed. Press any key to close.
        pause >nul
        exit /b 1
    )
) else (
    ".venv\Scripts\python.exe" -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('edge_tts') else 1)" >nul 2>&1
    if errorlevel 1 (
        echo Installing Microsoft Neural Anime Girl Voice ^(edge-tts^)...
        ".venv\Scripts\python.exe" -m pip install -q edge-tts >nul 2>&1
    )
)

".venv\Scripts\python.exe" -m rooki %*
if errorlevel 1 (
    echo Rooki exited with an error. Press any key to close.
    pause >nul
)
