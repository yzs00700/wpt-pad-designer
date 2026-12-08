param(
    [int]$Port = 8899,
    [switch]$Full,
    [int]$TimeoutSec = 240
)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$exe = Join-Path $root "WPT Pad.exe"
if (-not (Test-Path $exe)) { throw "WPT Pad.exe not found in $root" }
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$data = Join-Path $env:TEMP ("WPT-Pad-smoke-" + $stamp)
New-Item -ItemType Directory -Path $data -Force | Out-Null

$proc = Start-Process -FilePath $exe -PassThru -WindowStyle Hidden -ArgumentList @(
    "--no-gui", "--no-browser", "--data-dir", "`"$data`"", "--port", "$Port"
)
$ok = $false
try {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 3
            $ok = $true
            break
        } catch {
            Start-Sleep -Seconds 2
        }
    }
    if (-not $ok) { throw "health timeout on port $Port" }
    Write-Host "HEALTH OK" -ForegroundColor Green

    $det = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/detect" -TimeoutSec 30
    Write-Host ("AEDT: found={0} version={1} pyaedt={2}" -f $det.found, $det.version, $det.pyaedt)
    Write-Host ("OUTDIR: " + $det.outdir)
    if (-not $det.found -or -not $det.pyaedt) { throw "AEDT/PyAEDT not detected" }
    if (-not ([string]$det.outdir).StartsWith($data)) { throw "outdir is not under data dir" }

    $page = (Invoke-WebRequest -Uri "http://127.0.0.1:$Port/" -TimeoutSec 30).Content
    if ($page -notmatch "runSelectedBtn") { throw "page missing runSelectedBtn" }
    if ($page -match "simMasterSel") { throw "page still contains removed master switch" }
    Write-Host "PAGE OK" -ForegroundColor Green

    if ($Full) {
        $reqPath = Join-Path $root "smoke_2d_request.json"
        if (-not (Test-Path $reqPath)) { throw "smoke_2d_request.json not found" }
        $body = Get-Content $reqPath -Raw -Encoding UTF8
        $t0 = Get-Date
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/solve" -Method Post -ContentType "application/json" -Body $body -TimeoutSec 900
        $sec = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1)
        if ($null -eq $r.L) { throw "2D solve returned no L" }
        Write-Host ("2D OK: {0} s, L={1} uH, M={2} uH, k={3}" -f $sec, $r.L, $r.M, $r.k) -ForegroundColor Green
    }
    Write-Host "RELEASE SMOKE PASS" -ForegroundColor Green
    Write-Host ("DATA: " + $data)
} finally {
    if ($proc -and -not $proc.HasExited) {
        & taskkill /PID $proc.Id /T /F *> $null
    }
    Start-Sleep -Seconds 2
    try {
        $null = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2
        Write-Host "WARNING: port still open" -ForegroundColor Yellow
    } catch {
        Write-Host "PORT CLOSED"
    }
}
