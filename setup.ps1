<#
.SYNOPSIS
  Reproducible Windows setup script for Skydive Pro.
  Creates .venv using compatible 64-bit Python 3.11+ (prefers 3.12 if installed)
  and installs reviewed dependencies without modifying shell execution policies.
#>
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

Write-Host "Skydive Pro — Windows Setup" -ForegroundColor Cyan

# Prefer Python 3.12 if available, otherwise fall back to 3.15 / 3.13 / 3.11
$PyCmd = $null
foreach ($ver in @("-3.12", "-3.13", "-3.14", "-3.15", "-3.11")) {
    try {
        $out = & py $ver --version 2>&1
        if ($LASTEXITCODE -eq 0) {
            $PyCmd = @("py", $ver)
            Write-Host "Using: $out (py $ver)"
            break
        }
    } catch {}
}

if (-not $PyCmd) {
    Write-Error "No compatible 64-bit Python 3.11+ found. Install Python 3.12 via: winget install --id Python.Python.3.12 -e --scope user"
    exit 1
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating virtual environment in .venv..."
    & $PyCmd[0] $PyCmd[1] -m venv .venv
}

$VenvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"
& $VenvPy -m pip install --only-binary=:all: setuptools -r requirements.txt
& $VenvPy -m pip install --only-binary=:all: "sounddevice>=0.4.6" "websockets>=13.0"
& $VenvPy -m pip install --no-deps --no-build-isolation -e .
& $VenvPy -m pip check
Write-Host "Setup complete! Launch with: .\launch.ps1" -ForegroundColor Green
