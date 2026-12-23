<#
.SYNOPSIS
    One-command Windows setup for Rooki.exe AI Chess Streamer.
.DESCRIPTION
    Creates/updates .venv, installs Rooki with voice + Twitch/OBS WebSocket + dev extras,
    creates .env, runs auto-discovery for Stockfish/Vosk, and verifies preflight + offline smoke tests.
#>
param(
    [switch]$SkipInstall,
    [switch]$Interactive
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  ROOKI.exe v2.4  -  Easy Windows Setup" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "[1/4] Creating Python virtual environment (.venv)..." -ForegroundColor Yellow
    if (Get-Command py -ErrorAction SilentlyContinue) {
        py -3 -m venv .venv
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        python -m venv .venv
    } else {
        throw "Python 3.10+ was not found on PATH. Install Python from python.org and re-run setup_rooki.ps1."
    }
} else {
    Write-Host "[1/4] Using existing virtual environment (.venv)." -ForegroundColor Green
}

if (-not $SkipInstall) {
    Write-Host "[2/4] Installing Rooki and optional Voice / OBS / Twitch packages..." -ForegroundColor Yellow
    & $venvPython -m pip install --upgrade pip
    & $venvPython -m pip install -e ".[voice,twitch,dev]"
} else {
    Write-Host "[2/4] Skipping package installation (-SkipInstall)." -ForegroundColor Yellow
}

Write-Host "[3/4] Running Rooki setup wizard & auto-discovery..." -ForegroundColor Yellow
if ($Interactive) {
    & $venvPython -m rooki.setup_wizard
} else {
    & $venvPython -m rooki.setup_wizard --non-interactive
}

Write-Host "[4/4] Running unit test verification..." -ForegroundColor Yellow
& $venvPython -m unittest discover -s tests -q

Write-Host ""
Write-Host "All set! Double-click Launch_Rooki.bat or run:" -ForegroundColor Green
Write-Host "  .\scripts\launch_rooki.ps1          # Open Rooki Control Center" -ForegroundColor White
Write-Host "  .\scripts\launch_rooki.ps1 -Play    # Instant Play vs Rooki (built-in board)" -ForegroundColor White
