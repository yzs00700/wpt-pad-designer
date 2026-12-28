@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0collect_wpt_startup_port_report.ps1"
if errorlevel 1 (
  echo Could not collect the report. Please send a photo of this window.
  pause
)
