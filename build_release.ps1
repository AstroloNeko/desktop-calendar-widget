[CmdletBinding()]
param()
$ErrorActionPreference = "Stop"
# Python paths may contain Chinese characters. PowerShell 5.1 otherwise decodes
# redirected Python UTF-8 output using a legacy console code page.
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false

$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$buildDir = (New-Item -ItemType Directory (Join-Path $projectDir ("build/phase5/rc-" + [guid]::NewGuid().ToString('N')))).FullName
$distDir = Join-Path $buildDir 'dist'
$releaseDir = Join-Path $buildDir 'release'
$appDir = Join-Path $distDir "DesktopCalendar"
$manifestPath = Join-Path $projectDir "windows_per_monitor_v2.manifest"
$pythonSelector = if ($env:CALENDAR_BUILD_PYTHON) { $env:CALENDAR_BUILD_PYTHON } else { "py" }
$env:PYTHONIOENCODING = 'utf-8'
$pythonSelectorArguments = if ($env:CALENDAR_BUILD_PYTHON) { @() } else { @("-3") }
$resolveArguments = @($pythonSelectorArguments) + @("-c", "import sys; print(sys.executable)")
$pythonOutput = @(& $pythonSelector @resolveArguments)
if ($LASTEXITCODE -ne 0 -or $pythonOutput.Count -eq 0) {
    throw "Unable to resolve the selected Python interpreter"
}
$pythonExe = $pythonOutput[-1].Trim()
if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    throw "Resolved Python interpreter does not exist: $pythonExe"
}

function Invoke-PythonBuild {
    param(
        [Parameter(Mandatory = $true)]
        [string[]] $Arguments,
        [Parameter(Mandatory = $true)]
        [string] $FailureMessage
    )

    & $pythonExe @Arguments
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) {
        throw "$FailureMessage with exit code $exitCode"
    }
}

Set-Location $projectDir
Invoke-PythonBuild -Arguments @("-c", "import requests") -FailureMessage "Install requirements-remote.txt before building DesktopCalendar"
New-Item -ItemType Directory -Path (Join-Path $buildDir "spec") -Force | Out-Null

# Build the small in-box WinRT transport with the existing Windows SDK/MSVC.
# Nothing is downloaded or installed; fail clearly if a toolchain is missing.
& (Join-Path $projectDir "build_native_notifications.ps1")

Write-Host "Python interpreter: $pythonExe"
$shellDir = Join-Path $projectDir 'experiments/windows-shell'
New-Item -ItemType Directory -Path $distDir | Out-Null
Copy-Item -LiteralPath (Join-Path $shellDir 'node_modules/electron/dist') -Destination $appDir -Recurse
Rename-Item -LiteralPath (Join-Path $appDir 'electron.exe') -NewName 'DesktopCalendar.exe'
$defaultApp = Join-Path $appDir 'resources/default_app.asar'
if (Test-Path -LiteralPath $defaultApp) { Remove-Item -LiteralPath $defaultApp }
$app = (New-Item -ItemType Directory (Join-Path $appDir 'resources/app')).FullName
Copy-Item -LiteralPath (Join-Path $projectDir 'assets/calendar.ico') -Destination $app
Invoke-PythonBuild -Arguments @((Join-Path $projectDir 'tools/set_electron_icon.py'),(Join-Path $appDir 'DesktopCalendar.exe'),(Join-Path $app 'calendar.ico')) -FailureMessage 'Cannot apply product executable icon'
foreach ($file in 'product-main.js','main.js','instance-guard.js','bridge.js','bridge-panel.js','bridge-preload.js','shortcut-bindings.js','tray-badge.js','window-material.js','edge-panel.js','approval-window.js','approval-preload.js','approval.html','approval.css') {
    Copy-Item -LiteralPath (Join-Path $shellDir $file) -Destination $app
}
$version = & $pythonExe -c "from version import __version__; print(__version__)"
if ($LASTEXITCODE) { throw 'Cannot read application version' }
@{name='desktop-calendar';version=$version;main='product-main.js';license='PolyForm-Noncommercial-1.0.0'} | ConvertTo-Json | Set-Content -Encoding ascii (Join-Path $app 'package.json')
Push-Location (Join-Path $shellDir 'calendar')
try {
    & npm.cmd exec --offline -- tsc --noEmit
    if ($LASTEXITCODE) { throw 'TypeScript check failed' }
    & npm.cmd exec --offline -- vite build --mode product --outDir (Join-Path $app 'calendar/dist')
    if ($LASTEXITCODE) { throw 'Production renderer build failed' }
    Copy-Item -LiteralPath (Join-Path $shellDir 'calendar/tokens.css') -Destination (Join-Path $app 'calendar/tokens.css')
} finally { Pop-Location }
$common = @('-m','PyInstaller','--noconfirm','--onedir','--console','--paths',$projectDir,'--workpath',(Join-Path $buildDir 'helpers'),'--specpath',(Join-Path $buildDir 'spec'))
Invoke-PythonBuild -Arguments ($common + @('--name','CalendarWindowProbe','--distpath',(Join-Path $appDir 'resources/helpers'),(Join-Path $shellDir 'window_probe.py'))) -FailureMessage 'Window helper build failed'
Invoke-PythonBuild -Arguments ($common + @('--name','CalendarRuntime','--exclude-module','agent_fixture','--distpath',(Join-Path $appDir '_internal'),'--add-data',"$projectDir/assets;assets",'--add-data',"$projectDir/CHANGELOG.md;.",'--add-data',"$projectDir/build/native-notifications/DesktopCalendarNotifications.dll;.",(Join-Path $shellDir 'product_backend.py'))) -FailureMessage 'Runtime build failed'

$licenseDir = Join-Path $appDir 'third-party-licenses'
Invoke-PythonBuild -Arguments @((Join-Path $projectDir 'tools/copy_release_licenses.py'),$licenseDir) -FailureMessage 'Unable to collect third-party licenses'
$notices = @("LICENSE", "NOTICE", "LICENSE-MIT-HISTORICAL", "THIRD_PARTY_NOTICES.md")
$embeddedNotices = @("--add-data", "$licenseDir\python;third-party-licenses/python")
foreach ($notice in $notices) {
    $embeddedNotices += @("--add-data", "$projectDir\$notice;.")
}
$updaterBuildArguments = @(
    "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onefile",
    "--name", "DesktopCalendarUpdater",
    "--icon", (Join-Path $projectDir "assets\calendar.ico"),
    "--manifest", $manifestPath,
    "--distpath", (Join-Path $buildDir "updater-dist"),
    "--workpath", (Join-Path $buildDir "updater"),
    "--specpath", (Join-Path $buildDir "spec")
) + $embeddedNotices + @("updater.py")
Invoke-PythonBuild -Arguments $updaterBuildArguments -FailureMessage "DesktopCalendarUpdater build failed"

$repairBuildArguments = @(
    "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onefile",
    "--name", "DesktopCalendarRepair",
    "--icon", (Join-Path $projectDir "assets\calendar.ico"),
    "--manifest", $manifestPath,
    "--add-data", "$projectDir\assets\calendar.ico;assets",
    "--distpath", (Join-Path $buildDir "repair-dist"),
    "--workpath", (Join-Path $buildDir "repair"),
    "--specpath", (Join-Path $buildDir "spec")
) + $embeddedNotices + @("repair_launcher.py")
Invoke-PythonBuild -Arguments $repairBuildArguments -FailureMessage "DesktopCalendarRepair build failed"

Copy-Item (Join-Path $buildDir "updater-dist\DesktopCalendarUpdater.exe") $appDir -Force
Copy-Item (Join-Path $buildDir "repair-dist\DesktopCalendarRepair.exe") $appDir -Force
Copy-Item (Join-Path $projectDir "README.md") $appDir -Force
Rename-Item -LiteralPath (Join-Path $appDir "LICENSE") -NewName "LICENSE.electron"
foreach ($notice in $notices) {
    Copy-Item -LiteralPath (Join-Path $projectDir $notice) -Destination $appDir
}
# Program metadata for standalone Repair; never inferred from user data.
$versionOutput = @(& $pythonExe -c "from version import __version__; print(__version__)")
if ($LASTEXITCODE -ne 0) { throw "Unable to read build version" }
$versionOutput[-1].Trim() | Set-Content -LiteralPath (Join-Path $appDir "app-version.txt") -Encoding ascii
$storageOutput = @(& $pythonExe -c "import json; from version import __version__; from desktop_calendar.updates.update_storage_guard import capabilities; print(json.dumps(capabilities(__version__)))")
if ($LASTEXITCODE -ne 0) { throw "Unable to read storage capabilities" }
$storageOutput[-1] | Set-Content -LiteralPath (Join-Path $appDir "storage-capabilities.json") -Encoding ascii

& (Join-Path $projectDir 'tools/build_dcal.ps1') -PythonExe $pythonExe -AppDir $appDir -WorkDir (Join-Path $buildDir 'dcal-work')
New-Item -ItemType Directory -Path $releaseDir -Force | Out-Null
$repairAsset = Join-Path $releaseDir "DesktopCalendarRepair.exe"
Copy-Item (Join-Path $buildDir "repair-dist\DesktopCalendarRepair.exe") $repairAsset -Force
$repairHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $repairAsset).Hash.ToLowerInvariant()
"$repairHash  DesktopCalendarRepair.exe" | Set-Content `
    -LiteralPath (Join-Path $releaseDir "DesktopCalendarRepair.exe.sha256") `
    -Encoding ascii

$archive = Join-Path $releaseDir "DesktopCalendar-win64.zip"
if (Test-Path $archive) {
    Remove-Item -LiteralPath $archive -Force
}
Compress-Archive -Path $appDir -DestinationPath $archive -CompressionLevel Optimal

$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant()
"$hash  DesktopCalendar-win64.zip" | Set-Content `
    -LiteralPath (Join-Path $releaseDir "DesktopCalendar-win64.zip.sha256") `
    -Encoding ascii

Write-Host "Release package: $archive"
Write-Host "SHA-256: $hash"
