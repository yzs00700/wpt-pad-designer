param(
  [string]$OutputDirectory = [Environment]::GetFolderPath('Desktop'),
  [switch]$NoOpen
)

$ErrorActionPreference = 'Stop'
$lines = [Collections.Generic.List[string]]::new()
function Add-Line([string]$line) { $lines.Add($line) }
Add-Line 'WPT Pad startup port diagnostics v2'
Add-Line ('Collected: ' + (Get-Date -Format o))
Add-Line ('Windows: ' + [Environment]::OSVersion.VersionString)

$exePids = @()
Add-Line ''
Add-Line 'WPT Pad process and package files:'
try {
  $procs = @(Get-CimInstance Win32_Process -Filter "Name='WPT Pad.exe'")
  if (-not $procs.Count) { Add-Line '  No WPT Pad.exe process. Keep the stuck window open.' }
  foreach ($p in $procs) {
    $exePids += [int]$p.ProcessId
    Add-Line ('  PID={0}; Started={1}; Path={2}' -f $p.ProcessId, $p.CreationDate, $p.ExecutablePath)
    if ($p.ExecutablePath) {
      $dir = Split-Path -Parent $p.ExecutablePath
      foreach ($relative in @('wpt-pad-designer.html', 'wpt_bridge.py', 'materials.json', '_internal', 'brand', 'vendor\docx.umd.js')) {
        $item = Get-Item -LiteralPath (Join-Path $dir $relative) -ErrorAction SilentlyContinue
        $state = if ($null -eq $item) {'missing or unreadable'} elseif ($item.PSIsContainer) {'directory present'} else { '{0} bytes' -f $item.Length }
        Add-Line ('    {0}: {1}' -f $relative, $state)
      }
    }
  }
  $wv = @(Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'" | Where-Object { $exePids -contains [int]$_.ParentProcessId })
  foreach ($p in $wv) {
    $version = if ($p.ExecutablePath) { (Get-Item -LiteralPath $p.ExecutablePath -ErrorAction SilentlyContinue).VersionInfo.FileVersion }
    Add-Line ('  WebView2 child: PID={0}; Parent={1}; Version={2}' -f $p.ProcessId, $p.ParentProcessId, $version)
  }
  if (-not $wv.Count) { Add-Line '  No direct WebView2 child process seen.' }
} catch { Add-Line ('  Process query failed: ' + $_.Exception.Message) }

[int[]]$ports = 8765..8785
Add-Line ''
Add-Line 'Launcher state (may be stale):'
$roots = @((Join-Path $env:LOCALAPPDATA 'WPT Pad'), (Join-Path $env:APPDATA 'WPT Pad'))
if ($env:WPT_DATA_DIR) { $roots += $env:WPT_DATA_DIR }
foreach ($dir in ($roots | Select-Object -Unique)) {
  $stateFile = Join-Path $dir 'launcher.json'
  if (-not (Test-Path -LiteralPath $stateFile -PathType Leaf)) {
    Add-Line ('  Not found: ' + $stateFile)
    continue
  }
  try {
    $state = Get-Content -LiteralPath $stateFile -Raw -Encoding UTF8 | ConvertFrom-Json
    Add-Line ('  {0}: pid={1}; port={2}; mode={3}; started={4}; url={5}' -f $stateFile, $state.pid, $state.port, $state.mode, $state.started, $state.url)
    if ($state.port -match '^\d{1,5}$' -and [int]$state.port -ge 1 -and [int]$state.port -le 65535 -and $ports -notcontains [int]$state.port) {
      $ports += [int]$state.port
    }
  } catch { Add-Line ('  State read failed: ' + $_.Exception.Message) }
}

function Read-LocalHttp([int]$port, [string]$path, [int]$maxChars) {
  $req = [Net.HttpWebRequest][Net.WebRequest]::Create(('http://127.0.0.1:{0}{1}' -f $port, $path))
  $req.Proxy = $null
  $req.AllowAutoRedirect = $false
  $req.Timeout = 1800
  $req.ReadWriteTimeout = 1800
  $res = $req.GetResponse()
  try {
    $body = ''
    if ($maxChars -gt 0) {
      $reader = [IO.StreamReader]::new($res.GetResponseStream())
      try { $buffer = [char[]]::new($maxChars); $count = $reader.ReadBlock($buffer, 0, $maxChars); $body = [string]::new($buffer, 0, $count) }
      finally { $reader.Dispose() }
    }
    [pscustomobject]@{ Status = [int]$res.StatusCode; Type = $res.ContentType; Length = $res.ContentLength; Body = $body }
  } finally { $res.Dispose() }
}

Add-Line ''
Add-Line ('Loopback listeners and HTTP probes (proxy bypassed): ' + ($ports -join ', '))
$listeners = @()
try {
  $listeners = @([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() |
    Where-Object { $ports -contains $_.Port } | Sort-Object Port)
  if (-not $listeners.Count) { Add-Line '  No TCP listeners detected on selected ports.' }
} catch { Add-Line ('  Listener query failed: ' + $_.Exception.Message) }
$owners = @()
if ($listeners.Count -gt 0) {
  try {
    $owners = @(Get-NetTCPConnection -State Listen -LocalPort @($listeners.Port | Select-Object -Unique) -ErrorAction Stop)
  } catch { Add-Line ('  Listener owners unavailable: ' + $_.Exception.Message) }
}
foreach ($listener in $listeners) {
  $matching = @($owners | Where-Object { $_.LocalPort -eq $listener.Port -and $_.LocalAddress -eq [string]$listener.Address })
  $ownerList = @($matching | ForEach-Object {
    $ownerName = (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName
    '{0} ({1})' -f $_.OwningProcess, $ownerName
  }) -join ', '
  Add-Line ('  Listen {0}; PID={1}' -f $listener, $ownerList)
}
foreach ($port in ($listeners.Port | Select-Object -Unique)) {
  try {
    $res = Read-LocalHttp $port '/health' 2048
    $health = $null
    try { $health = $res.Body | ConvertFrom-Json } catch {}
    if ($res.Status -eq 200 -and $health.ok -eq $true -and $health.api_version) {
      Add-Line ('  Port {0} /health: HTTP {1}; ok={2}; api_version={3}; mode={4}; busy={5}' -f $port, $res.Status, $health.ok, $health.api_version, $health.mode, $health.busy)
      try {
        $page = Read-LocalHttp $port '/' 0
        Add-Line ('  Port {0} /: HTTP {1}; type={2}; length={3}' -f $port, $page.Status, $page.Type, $page.Length)
      } catch { Add-Line ('  Port {0} /: {1}' -f $port, $_.Exception.Message) }
    } else { Add-Line ('  Port {0} /health: HTTP {1}; no WPT health signature' -f $port, $res.Status) }
  } catch { Add-Line ('  Port {0} /health: {1}' -f $port, $_.Exception.Message) }
}

if (-not $OutputDirectory) { throw 'Desktop folder unavailable.' }
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$report = Join-Path $OutputDirectory ('WPT_startup_port_report_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.txt')
[IO.File]::WriteAllLines($report, $lines.ToArray(), [Text.UTF8Encoding]::new($true))
Write-Output $report
if (-not $NoOpen) { Start-Process explorer.exe -ArgumentList ('/select,"{0}"' -f $report) }
