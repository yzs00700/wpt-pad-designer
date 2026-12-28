@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0collect_wpt_startup_diagnostics.ps1"
if errorlevel 1 (
  echo.
  echo Diagnostic collection failed. Please send a photo of this window.
  pause
)
