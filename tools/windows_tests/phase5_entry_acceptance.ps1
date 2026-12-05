param(
    [Parameter(Mandatory=$true)][ValidateSet('Electron','Tk','Status')][string]$Client,
    [Parameter(Mandatory=$true)][switch]$DisposableSession
)
$ErrorActionPreference = 'Stop'
if (!$DisposableSession) { throw 'Use an offline disposable Windows session.' }
$bundle = $PSScriptRoot
$run = Join-Path $bundle 'acceptance-data'
$marker = Join-Path $run 'phase5-entry-smoke.marker'
if (!(Test-Path -LiteralPath $run)) {
    New-Item -ItemType Directory -Path $run | Out-Null
    New-Item -ItemType File -Path $marker | Out-Null
}
if (!(Test-Path -LiteralPath $marker -PathType Leaf)) { throw 'Unrecognized QA directory.' }
$env:DESKTOP_CALENDAR_QA_ROOT = $run
foreach ($key in 'APPDATA','LOCALAPPDATA','TEMP','TMP') {
    $folder = Join-Path $run $key
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    [Environment]::SetEnvironmentVariable($key,$folder,'Process')
}
if ($Client -eq 'Status') {
    $processes = @(Get-CimInstance Win32_Process | Where-Object {
        $_.ExecutablePath -and $_.ExecutablePath.StartsWith(
            ($bundle + [IO.Path]::DirectorySeparatorChar),[StringComparison]::OrdinalIgnoreCase)
    } | Select-Object Name,ProcessId,ParentProcessId)
    $record = [ordered]@{time=(Get-Date).ToString('o');processes=$processes}
    $record | ConvertTo-Json -Depth 4 -Compress | Add-Content -Encoding utf8 -LiteralPath (Join-Path $run 'processes.jsonl')
    $processes
    return
}
$exe = if ($Client -eq 'Electron') {
    Join-Path $bundle 'DesktopCalendarPhase5QA/DesktopCalendarPhase5QA.exe'
} else {
    Join-Path $bundle 'DesktopCalendar/DesktopCalendar.exe'
}
Start-Process -FilePath $exe -WorkingDirectory (Split-Path -Parent $exe)
