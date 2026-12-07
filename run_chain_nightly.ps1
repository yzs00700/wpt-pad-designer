# WPT Pad scheduled chain smoke test (daily, default 12:00).
# Starts the AEDT bridge if needed, checks stored evidence, re-runs the two 2D
# cases, writes a timestamped log, and stops the bridge it started.
# Schedule with Windows Task Scheduler:
#   schtasks /Create /SC DAILY /ST 12:00 /TN "WPT Pad Chain" /TR ^
#     "powershell -NoProfile -ExecutionPolicy Bypass -File E:\Personal\Documents\Trae-CN\default\run_chain_nightly.ps1" /F
param([string]$Bridge = "http://127.0.0.1:8765")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$logDir = Join-Path $PSScriptRoot "simulation_outputs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$log = Join-Path $logDir ("chain_nightly_" + $stamp + ".log")
$bridgePy = "D:\ANSYS2025R2\ANSYS Inc\v252\AnsysEM\commonfiles\CPython\3_10\winx64\Release\python\python.exe"
$started = $null

function Write-Log($text) {
    $line = "[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $text
    $line | Tee-Object -FilePath $log -Append
}

function Test-Bridge {
    try {
        $h = Invoke-RestMethod -Uri ($Bridge + "/health") -TimeoutSec 3
        return [bool]$h.ok
    } catch {
        return $false
    }
}

try {
    if (-not (Test-Bridge)) {
        if (-not (Test-Path $bridgePy)) { throw "AEDT CPython not found: $bridgePy" }
        Write-Log "starting bridge"
        $started = Start-Process -FilePath $bridgePy -ArgumentList "wpt_bridge.py", "8765" `
            -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru
        $ready = $false
        for ($i = 0; $i -lt 30; $i++) {
            Start-Sleep -Seconds 2
            if (Test-Bridge) { $ready = $true; break }
        }
        if (-not $ready) { throw "bridge did not become ready" }
    }

    Write-Log "check stored chain evidence"
    python wpt_chain_regression.py --check 2>&1 | Tee-Object -FilePath $log -Append
    if ($LASTEXITCODE -ne 0) { throw "chain --check failed" }

    Write-Log "re-run 2D gap30/gap20"
    python wpt_chain_regression.py --run-2d --bridge $Bridge 2>&1 | Tee-Object -FilePath $log -Append
    if ($LASTEXITCODE -ne 0) { throw "chain --run-2d failed" }

    Write-Log "PASS"
    exit 0
}
catch {
    Write-Log ("FAIL: " + $_.Exception.Message)
    exit 1
}
finally {
    if ($started) {
        Write-Log "stopping bridge"
        Stop-Process -Id $started.Id -Force -ErrorAction SilentlyContinue
    }
}
