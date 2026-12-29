<#
.SYNOPSIS
  Launch Skydive Pro using the isolated .venv interpreter.
.EXAMPLE
  .\launch.ps1
  .\launch.ps1 --open-practice
  .\launch.ps1 doctor
  .\launch.ps1 --fake --open-practice
#>
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPy)) {
    Write-Error ".venv not found. Run .\setup.ps1 first."
    exit 1
}

& $VenvPy -m skydive_pro @args
