# WPT Pad nightly chain smoke test.
# Requires the bridge to be running (AEDT CPython):
#   & 'D:\ANSYS2025R2\...\python.exe' wpt_bridge.py 8765
# Schedule with Windows Task Scheduler, for example:
#   schtasks /Create /SC DAILY /ST 03:00 /TN "WPT Pad Chain" ^
#     /TR "powershell -NoProfile -ExecutionPolicy Bypass -File E:\Personal\Documents\Trae-CN\default\run_chain_nightly.ps1"
param([string]$Bridge = "http://127.0.0.1:8765")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python wpt_chain_regression.py --check
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python wpt_chain_regression.py --run-2d --bridge $Bridge
exit $LASTEXITCODE
