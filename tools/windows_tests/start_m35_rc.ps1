# Manual acceptance of the frozen local RC with a fresh synthetic profile.
param(
    [switch]$LegacyJson
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$build = Join-Path $root 'build/phase5/rc-d2291466806c4cc993ad91b82abae2e8'
$archive = Join-Path $build 'release/DesktopCalendar-win64.zip'
if ((Get-FileHash $archive).Hash -ne '86210939d1b6058a42ee562199b1fa9dbc638f2886a6f7e3420fb260bbffa215') { throw 'RC checksum mismatch' }
if (Get-Process DesktopCalendar,CalendarRuntime -ErrorAction SilentlyContinue) { throw 'Exit the running calendar before manual acceptance.' }
$qa = (New-Item -ItemType Directory (Join-Path $root ('build/phase5/manual-' + [guid]::NewGuid()))).FullName
Expand-Archive -LiteralPath $archive -DestinationPath $qa
$exe = Join-Path $qa 'DesktopCalendar/DesktopCalendar.exe'
$start = New-Object Diagnostics.ProcessStartInfo
$start.FileName = $exe
$start.WorkingDirectory = Split-Path $exe
$start.UseShellExecute = $false
foreach ($name in 'APPDATA','LOCALAPPDATA','TMP','TEMP') {
    $start.EnvironmentVariables[$name] = (New-Item -ItemType Directory (Join-Path $qa $name)).FullName
}
$start.EnvironmentVariables.Remove('ELECTRON_RUN_AS_NODE')
$start.EnvironmentVariables['HTTP_PROXY'] = $start.EnvironmentVariables['HTTPS_PROXY'] = 'http://127.0.0.1:1'
$start.Arguments = '--disable-background-networking --proxy-server=http://127.0.0.1:1'
if ($LegacyJson) {
    $profile = New-Item -ItemType Directory (Join-Path $qa 'APPDATA/DesktopCalendar')
    '{"version":9,"events":[],"settings":{"global_view_hotkey":"","assistant_hotkey":"","native_reminders":{"enabled":false,"windows":false,"qq":false}}}' | Set-Content -LiteralPath (Join-Path $profile.FullName 'calendar_data.json') -Encoding ascii
}
Write-Output "Isolated acceptance directory: $qa"
$instance = [Diagnostics.Process]::Start($start)
$instance.WaitForExit()
exit $instance.ExitCode
