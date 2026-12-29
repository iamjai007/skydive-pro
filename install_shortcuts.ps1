<#
.SYNOPSIS
  Install Skydive Pro shortcuts on the Windows Desktop and Start Menu.
  Uses .venv\Scripts\pythonw.exe for clean windowless native app launch.
#>
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonW = Join-Path $RepoRoot ".venv\Scripts\pythonw.exe"
$IconPath = Join-Path $RepoRoot "assets\skydive_pro.ico"

if (-not (Test-Path $PythonW)) {
    Write-Error "pythonw.exe not found at $PythonW. Run .\setup.ps1 first."
    exit 1
}

$Shell = New-Object -ComObject WScript.Shell
$DesktopDir = [Environment]::GetFolderPath("Desktop")
$StartMenuDir = Join-Path ([Environment]::GetFolderPath("Programs")) ""

$Targets = @(
    (Join-Path $DesktopDir "Skydive Pro.lnk"),
    (Join-Path $StartMenuDir "Skydive Pro.lnk")
)

foreach ($LnkPath in $Targets) {
    $Shortcut = $Shell.CreateShortcut($LnkPath)
    $Shortcut.TargetPath = $PythonW
    $Shortcut.Arguments = "-m skydive_pro gui --open-practice"
    $Shortcut.WorkingDirectory = $RepoRoot
    $Shortcut.Description = "Skydive Pro — Local-first Voice & Vision Desktop Assistant"
    if (Test-Path $IconPath) {
        $Shortcut.IconLocation = "$IconPath,0"
    }
    $Shortcut.Save()
    Write-Host "Installed shortcut: $LnkPath" -ForegroundColor Green
}
