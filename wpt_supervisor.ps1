# -*- coding: utf-8 -*-
"""WPT Pad Designer bridge supervisor.
Keeps wpt_bridge.py alive: if port 8765 stops listening, restart it.
Run minimized; stop by closing this window (the bridge keeps running).
"""
$ErrorActionPreference = 'SilentlyContinue'
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$py  = 'D:\ANSYS2025R2\ANSYS Inc\v252\AnsysEM\commonfiles\CPython\3_10\winx64\Release\python\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }
$log = Join-Path $env:TEMP 'wpt_supervisor.log'

function Write-Log($m) {
  try {
    Add-Content -LiteralPath $log -Value ("[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m)
  } catch {}
}

Write-Log "supervisor start (pid=$PID)"
while ($true) {
  $listen = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue
  if (-not $listen) {
    Write-Log 'bridge down -> start'
    Start-Process -FilePath $py `
      -ArgumentList ('"{0}"' -f (Join-Path $dir 'wpt_bridge.py')) `
      -WorkingDirectory $dir -WindowStyle Minimized
    Start-Sleep -Seconds 8
  }
  Start-Sleep -Seconds 4
}
