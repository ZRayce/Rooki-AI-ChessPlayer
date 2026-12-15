<#
.SYNOPSIS
    Launch Rooki.exe modules cleanly from PowerShell.
#>
param(
    [switch]$Play,
    [switch]$VisionTarget,
    [switch]$Setup,
    [switch]$Check,
    [switch]$Smoke
)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8:replace"
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "Virtual environment not found. Running setup_rooki.ps1 first..." -ForegroundColor Yellow
    & (Join-Path $repoRoot "setup_rooki.ps1")
}

if ($Play) {
    & $venvPython -m rooki --play
} elseif ($VisionTarget) {
    & $venvPython -m rooki --vision-target
} elseif ($Setup) {
    & $venvPython -m rooki --setup
} elseif ($Check) {
    & $venvPython -m rooki --check
} elseif ($Smoke) {
    & $venvPython -m rooki --smoke
} else {
    & $venvPython -m rooki
}
