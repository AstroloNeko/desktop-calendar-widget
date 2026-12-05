param(
    [Parameter(Mandatory=$true)][string]$Python,
    [ValidatePattern('^[A-Za-z0-9-]+$')][string]$Run = 'package-qa',
    [switch]$EntrySmoke
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$shell = Join-Path $repo 'experiments/windows-shell'
$pythonExe = (Resolve-Path -LiteralPath $Python).Path
$electron = Join-Path $shell 'node_modules/electron/dist'
if (!(Test-Path -LiteralPath (Join-Path $electron 'electron.exe'))) {
    throw 'Existing Electron runtime is required.'
}
& $pythonExe -c 'import PyInstaller, requests'
if ($LASTEXITCODE) { throw 'Select an existing Python environment with PyInstaller and requests.' }

$parent = New-Item -ItemType Directory -Force (Join-Path $repo 'build/phase5')
$work = (New-Item -ItemType Directory (Join-Path $parent.FullName $Run)).FullName
$package = Join-Path $work 'DesktopCalendarPhase5QA'
$resources = Join-Path $package 'resources'
$app = Join-Path $resources 'app'
$helpers = Join-Path $resources 'helpers'
Copy-Item -LiteralPath $electron -Destination $package -Recurse
Rename-Item -LiteralPath (Join-Path $package 'electron.exe') -NewName 'DesktopCalendarPhase5QA.exe'
New-Item -ItemType Directory -Path $app,$helpers | Out-Null

$files = @('package.json','main.js','bridge.js','bridge-panel.js','bridge-preload.js',
    'bridge-renderer.js','bridge.html','index.html','preload.js','renderer.js','shell.css','shortcut-bindings.js')
foreach ($file in $files) { Copy-Item -LiteralPath (Join-Path $shell $file) -Destination $app }
if ($EntrySmoke) {
    foreach ($file in 'product-main.js','instance-guard.js') {
        Copy-Item -LiteralPath (Join-Path $shell $file) -Destination $app
    }
    $manifest = Get-Content -LiteralPath (Join-Path $app 'package.json') -Raw | ConvertFrom-Json
    $manifest.main = 'product-main.js'
    $manifest | Add-Member -NotePropertyName phase5EntrySmoke -NotePropertyValue $true
    [IO.File]::WriteAllText((Join-Path $app 'package.json'), ($manifest | ConvertTo-Json))
}

$renderer = Join-Path $app 'calendar/dist'
Push-Location (Join-Path $shell 'calendar')
try {
    & npm.cmd exec --offline -- tsc --noEmit
    if ($LASTEXITCODE) { throw 'TypeScript check failed.' }
    & npm.cmd exec --offline -- vite build --outDir $renderer
    if ($LASTEXITCODE) { throw 'Renderer build failed.' }
} finally { Pop-Location }

foreach ($helper in @(
    @{Name='CalendarBackend'; Source='backend.py'},
    @{Name='CalendarWindowProbe'; Source='window_probe.py'}
)) {
    $arguments = @('-m','PyInstaller','--onedir','--console','--name',$helper.Name,
        '--paths',$repo,'--distpath',$helpers,'--workpath',(Join-Path $work 'pyinstaller'),
        '--specpath',$work,(Join-Path $shell $helper.Source))
    & $pythonExe @arguments
    if ($LASTEXITCODE) { throw "$($helper.Name) build failed." }
}
Write-Output $package
