# Manual acceptance of the frozen local RC with a fresh synthetic profile.
param(
    [switch]$AllowNetwork
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$build = Join-Path $root 'build/phase5/rc-1f12a12349924658bee79e56a9ebd083'
$archive = Join-Path $build 'release/DesktopCalendar-win64.zip'
if ((Get-FileHash $archive).Hash -ne 'bc0163cd87db45eb325ec7105c7790419f037c5fe0497c38b8758f310316a7c9') { throw 'RC checksum mismatch' }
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
if (-not $AllowNetwork) {
    $start.EnvironmentVariables['HTTP_PROXY'] = $start.EnvironmentVariables['HTTPS_PROXY'] = 'http://127.0.0.1:1'
    $start.Arguments = '--disable-background-networking --proxy-server=http://127.0.0.1:1'
} else {
    foreach ($proxyVar in 'HTTP_PROXY','HTTPS_PROXY','http_proxy','https_proxy') {
        if ($start.EnvironmentVariables[$proxyVar] -eq 'http://127.0.0.1:1') {
            $start.EnvironmentVariables.Remove($proxyVar)
        }
    }
}
$profile = New-Item -ItemType Directory (Join-Path $qa 'APPDATA/DesktopCalendar')
'{"version":9,"events":[],"settings":{"global_view_hotkey":"","assistant_hotkey":"","native_reminders":{"enabled":false,"windows":false,"qq":false}}}' | Set-Content -LiteralPath (Join-Path $profile.FullName 'calendar_data.json') -Encoding ascii
$networkMode = if ($AllowNetwork) { 'networked (-AllowNetwork)' } else { 'offline (default)' }
Write-Output "Isolated acceptance directory [$networkMode]: $qa"
$instance = [Diagnostics.Process]::Start($start)
$instance.WaitForExit()
exit $instance.ExitCode
