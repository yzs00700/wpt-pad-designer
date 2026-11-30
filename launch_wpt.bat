@echo off
setlocal EnableExtensions
rem ===== WPT Pad Designer launcher =====
rem 1) start the local ANSYS bridge backend (port 8765)
rem 2) wait until the backend is ready
rem 3) open the default browser at http://127.0.0.1:8765/
cd /d "%~dp0"

rem Use python.exe (console) - pythonw.exe silently fails to init AEDT and hangs.
rem Open window minimized so it does not disturb; the backend needs a console
rem to initialise the AEDT desktop.
set "PYEXE=D:\ANSYS2025R2\ANSYS Inc\v252\AnsysEM\commonfiles\CPython\3_10\winx64\Release\python\python.exe"
if not exist "%PYEXE%" (
  echo [WPT] AEDT python not found. Check ANSYS/AEDT install.
  pause
  exit /b 1
)

rem --- if port 8765 is already listening, the backend is already up ---
powershell -NoProfile -Command "if(Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue){exit 0}else{exit 1}" >nul 2>nul
if not "%ERRORLEVEL%"=="0" (
  rem start supervisor (keeps the bridge alive, auto-restart on crash)
  powershell -NoProfile -Command "$s=Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object {$_.CommandLine -match 'wpt_supervisor.ps1'}; if($s){exit 0}else{exit 1}" >nul 2>nul
  if not "%ERRORLEVEL%"=="0" (
    start "" /min powershell -NoProfile -ExecutionPolicy Bypass -File "%CD%\wpt_supervisor.ps1"
  )
)

rem --- wait for backend ready (max 120s) ---
set /a tries=0
:wait
powershell -NoProfile -Command "try{$r=Invoke-RestMethod 'http://127.0.0.1:8765/health' -TimeoutSec 1; if($r.ok){exit 0}}catch{}; exit 1" >nul 2>nul
if "%ERRORLEVEL%"=="0" goto ready
set /a tries+=1
if %tries% geq 120 (
  echo [WPT] backend start timeout. Check ANSYS/AEDT.
  pause
  exit /b 1
)
timeout /t 1 /nobreak >nul
goto wait

:ready
echo [WPT] backend ready, opening interface ...
start "" "http://127.0.0.1:8765/"
endlocal