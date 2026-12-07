# WPT Pad Designer installer / shortcut helper.
# Checks the launcher and AEDT CPython, then creates Desktop and Start Menu
# shortcuts. It does not bundle AEDT or Python.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File install_wpt.ps1
#   powershell -ExecutionPolicy Bypass -File install_wpt.ps1 -NoShortcut
#   powershell -ExecutionPolicy Bypass -File install_wpt.ps1 -Uninstall
param(
  [switch]$NoShortcut,
  [switch]$Uninstall,
  [string]$ShortcutDir = ""
)
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$bat = Join-Path $dir "launch_wpt.bat"
$bridge = Join-Path $dir "wpt_bridge.py"
$py = "D:\ANSYS2025R2\ANSYS Inc\v252\AnsysEM\commonfiles\CPython\3_10\winx64\Release\python\python.exe"
$name = "WPT Pad Designer.lnk"

function Get-Targets {
  if ($ShortcutDir) {
    if (-not (Test-Path $ShortcutDir)) { New-Item -ItemType Directory -Force -Path $ShortcutDir | Out-Null }
    return @($ShortcutDir)
  }
  $desktop = [Environment]::GetFolderPath("Desktop")
  $programs = [Environment]::GetFolderPath("Programs")
  return @($desktop, $programs)
}

if ($Uninstall) {
  foreach ($t in (Get-Targets)) {
    $lnk = Join-Path $t $name
    if (Test-Path $lnk) { Remove-Item $lnk -Force; Write-Host "[WPT] removed $lnk" }
  }
  exit 0
}

if (-not (Test-Path $bat)) { throw "launcher missing: $bat" }
if (-not (Test-Path $bridge)) { throw "bridge missing: $bridge" }
if (-not (Test-Path $py)) {
  Write-Warning "AEDT CPython not found: $py"
  Write-Warning "launch_wpt.bat will fall back to python on PATH, but AEDT jobs need the AEDT CPython."
} else {
  Write-Host "[WPT] AEDT CPython: $py"
}

if ($NoShortcut) {
  Write-Host "[WPT] checks passed; shortcut creation skipped (-NoShortcut)."
  exit 0
}

$shell = New-Object -ComObject WScript.Shell
foreach ($t in (Get-Targets)) {
  $lnkPath = Join-Path $t $name
  $lnk = $shell.CreateShortcut($lnkPath)
  $lnk.TargetPath = $bat
  $lnk.WorkingDirectory = $dir
  $lnk.Description = "WPT Pad Designer - local AEDT bridge launcher"
  $lnk.Save()
  Write-Host "[WPT] shortcut: $lnkPath"
}
Write-Host "[WPT] done. Double-click the shortcut, then use http://127.0.0.1:8765/."
