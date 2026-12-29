<#
.SYNOPSIS
  Optional standalone Windows executable build via PyInstaller.
  Run only after pytest passes. Unsigned builds may trigger Windows SmartScreen.
#>
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot
$VenvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$PyInstaller = Join-Path $RepoRoot ".venv\Scripts\pyinstaller.exe"

if (-not (Test-Path $VenvPy)) {
    Write-Error ".venv not found. Run .\setup.ps1 first."
    exit 1
}

& $VenvPy -m pytest -q
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if (-not (Test-Path $PyInstaller)) {
    & $VenvPy -m pip install --only-binary=:all: "pyinstaller>=6.6"
}

& $PyInstaller --noconfirm skydive_pro.spec
Write-Host "Packaged build ready in dist\SkydivePro\SkydivePro.exe" -ForegroundColor Green
