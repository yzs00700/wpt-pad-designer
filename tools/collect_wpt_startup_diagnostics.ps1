param([string]$OutputDirectory = [Environment]::GetFolderPath('Desktop'))

$ErrorActionPreference = 'Continue'
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$work = Join-Path $env:TEMP ("WPT_Startup_Diagnostics_" + $stamp)
$zip = Join-Path $OutputDirectory ("WPT_startup_diagnostics_" + $stamp + '.zip')
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
New-Item -ItemType Directory -Path $work -Force | Out-Null

function Write-TextFile([string]$Path, [string]$Text) {
  [IO.File]::WriteAllText($Path, $Text, [Text.UTF8Encoding]::new($true))
}

$lines = [Collections.Generic.List[string]]::new()
$lines.Add('WPT Pad startup diagnostics')
$lines.Add(('Collected: ' + (Get-Date -Format o)))
$lines.Add(('Windows: ' + [Environment]::OSVersion.VersionString))
$lines.Add(('User profile: ' + $env:USERPROFILE))
$lines.Add('')
$lines.Add('Running WPT Pad processes:')
$appProcesses = @(Get-CimInstance Win32_Process -Filter "Name='WPT Pad.exe'" -ErrorAction SilentlyContinue)
if ($appProcesses.Count -eq 0) { $lines.Add('  None found. Keep the stuck WPT Pad window open while running this tool.') }
foreach ($process in $appProcesses) {
  $lines.Add(('  PID: ' + $process.ProcessId))
  $lines.Add(('  Path: ' + $process.ExecutablePath))
  try {
    $item = Get-Item -LiteralPath $process.ExecutablePath -ErrorAction Stop
    $lines.Add(('  Modified: ' + $item.LastWriteTime.ToString('o')))
    $lines.Add(('  File version: ' + $item.VersionInfo.FileVersion))
    $lines.Add(('  Product version: ' + $item.VersionInfo.ProductVersion))
    $lines.Add(('  SHA256: ' + (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash))
  } catch { $lines.Add(('  EXE metadata error: ' + $_.Exception.Message)) }
}

$lines.Add('')
$lines.Add('WebView2 runtime registry entries:')
$runtimeRoots = @(
  'HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients',
  'HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients',
  'HKCU:\SOFTWARE\Microsoft\EdgeUpdate\Clients'
)
$foundRuntime = $false
foreach ($root in $runtimeRoots) {
  if (-not (Test-Path -LiteralPath $root)) { continue }
  foreach ($key in Get-ChildItem -LiteralPath $root -ErrorAction SilentlyContinue) {
    $entry = Get-ItemProperty -LiteralPath $key.PSPath -ErrorAction SilentlyContinue
    if ($entry.name -match 'WebView2') {
      $lines.Add(('  ' + $entry.name + ' Version=' + $entry.pv))
      $foundRuntime = $true
    }
  }
}
if (-not $foundRuntime) { $lines.Add('  No runtime entry found at the checked locations.') }

$lines.Add('')
$lines.Add('Application log folders checked:')
$logRoots = @(
  (Join-Path $env:LOCALAPPDATA 'WPT Pad\logs'),
  (Join-Path $env:APPDATA 'WPT Pad\logs')
)
$copiedLogs = 0
foreach ($root in $logRoots) {
  $lines.Add(('  ' + $root))
  if (-not (Test-Path -LiteralPath $root -PathType Container)) { continue }
  $files = @(Get-ChildItem -LiteralPath $root -File -Filter '*.log' -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 8)
  foreach ($file in $files) {
    if ($file.Length -gt 20MB) {
      $lines.Add(('    Skipped over 20 MB: ' + $file.Name))
      continue
    }
    $safeRoot = if ($root -eq $logRoots[0]) { 'local_logs' } else { 'roaming_logs' }
    $target = Join-Path (Join-Path $work $safeRoot) $file.Name
    New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force | Out-Null
    Copy-Item -LiteralPath $file.FullName -Destination $target -Force
    $lines.Add(('    Copied: ' + $file.Name + ' (' + $file.LastWriteTime.ToString('o') + ')'))
    $copiedLogs++
  }
}
if ($copiedLogs -eq 0) { $lines.Add('  No log files were found in the checked folders.') }

Write-TextFile -Path (Join-Path $work 'diagnostics.txt') -Text ($lines -join [Environment]::NewLine)
Compress-Archive -Path (Join-Path $work '*') -DestinationPath $zip -Force
Remove-Item -LiteralPath $work -Recurse -Force

Write-Host ''
Write-Host 'WPT startup diagnostics are ready:' -ForegroundColor Green
Write-Host $zip
Write-Host ''
Write-Host 'The ZIP includes process paths and recent application logs. Review it before sharing.'
Start-Process explorer.exe -ArgumentList "/select,`"$zip`""
Read-Host 'Press Enter to close this window' | Out-Null
