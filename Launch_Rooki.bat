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
    if not exist ".venv\.edge_tts_checked" (
        ".venv\Scripts\python.exe" -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('edge_tts') else 1)" >nul 2>&1
        if errorlevel 1 (
            echo Checking optional Expressive Human Neural Voice ^(edge-tts^)...
            ".venv\Scripts\python.exe" -m pip install -q --retries 1 --timeout 4 edge-tts >nul 2>&1
        )
        type nul > ".venv\.edge_tts_checked"
    )
)

".venv\Scripts\python.exe" -m rooki %*
if errorlevel 1 (
    echo Rooki exited with an error. Press any key to close.
    pause >nul
)
