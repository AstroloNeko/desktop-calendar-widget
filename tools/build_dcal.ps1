[CmdletBinding()]
param([Parameter(Mandatory)][string]$PythonExe,[Parameter(Mandatory)][string]$AppDir,
      [Parameter(Mandatory)][string]$WorkDir)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$sdk=Join-Path $root 'build/oi3/sdk'
$oldPath=$env:PYTHONPATH
try {
    # --target directories do not automatically activate pywin32.pth.
    $env:PYTHONPATH="$sdk;$sdk\win32;$sdk\win32\lib;$sdk\pywin32_system32"
    $lock=Join-Path $root 'requirements-dcal.txt'
    & $PythonExe -c "import sys,importlib.metadata as m; assert sorted(x.metadata['Name'].lower()+'=='+x.version for x in m.distributions(path=[sys.argv[1]]))==sorted(s.strip().lower() for s in open(sys.argv[2]))" $sdk $lock
    if ($LASTEXITCODE) {throw 'Install requirements-dcal.txt into build/oi3/sdk first'}
    & $PythonExe -m PyInstaller --noconfirm --onedir --console --name dcal --distpath $AppDir --workpath $WorkDir --specpath $WorkDir --collect-data jsonschema_specifications --copy-metadata mcp --exclude-module tkinter --exclude-module sqlite3 --exclude-module calendar_runtime (Join-Path $root 'dcal.py')
    if ($LASTEXITCODE) {throw 'dcal build failed'}
    # Keep the SDK and transitive dependency notices alongside the independent tool.
    $notices = Join-Path $AppDir 'dcal/third-party'
    foreach ($package in Get-ChildItem -LiteralPath $sdk -Directory -Filter '*.dist-info') {
        $files = @(Get-ChildItem -LiteralPath $package.FullName -File -Recurse | Where-Object Name -Match 'license|copying|notice')
        if (!$files.Count) { throw "Missing notices for $($package.Name)" }
        foreach ($file in $files) {
            $dest = Join-Path $notices $file.FullName.Substring($sdk.Length + 1)
            New-Item -ItemType Directory -Path (Split-Path $dest) -Force | Out-Null
            Copy-Item -LiteralPath $file.FullName -Destination $dest
        }
    }
} finally {
    $env:PYTHONPATH=$oldPath
}
