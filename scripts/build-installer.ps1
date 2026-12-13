param(
    [Parameter(Mandatory = $true)][string]$MakeNsisPath,
    [string]$PythonPath
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
if (-not $PythonPath) { $PythonPath = Join-Path $project '.venv-desktop\Scripts\python.exe' }
$python = (Resolve-Path -LiteralPath $PythonPath).Path
$compiler = (Resolve-Path -LiteralPath $MakeNsisPath).Path
$bundle = (Resolve-Path -LiteralPath (Join-Path $project 'dist\FishVoiceReader')).Path
$exe = Get-Item -LiteralPath (Join-Path $bundle 'FishVoiceReader.exe')
$runtime = Get-Item -LiteralPath (Join-Path $bundle '_internal')
$outputDir = Join-Path $project 'dist\installer'
$workDir = Join-Path $project 'build\installer'
$licenses = Join-Path $workDir 'licenses'
New-Item -ItemType Directory -Path $outputDir, $licenses -Force | Out-Null

$versionFile = Get-Content -LiteralPath (Join-Path $project 'reader_app\__init__.py') -Raw
if ($versionFile -notmatch '(?m)^VERSION = "(\d+\.\d+\.\d+)"\r?$') { throw 'App version was not found.' }
$version = $Matches[1]
$envInfo = @'
import pathlib, sys, PyInstaller
print(pathlib.Path(sys.base_prefix))
print(pathlib.Path(PyInstaller.__file__).parent.parent / f"pyinstaller-{PyInstaller.__version__}.dist-info" / "licenses" / "COPYING.txt")
'@ | & $python -
if ($LASTEXITCODE -ne 0) { throw 'Could not locate upstream licenses in the build environment.' }

$nsisRoot = Split-Path -Parent $compiler
$nsisLicense = Join-Path $nsisRoot 'COPYING'
if (!(Test-Path -LiteralPath $nsisLicense)) { $nsisLicense = Join-Path (Split-Path -Parent $nsisRoot) 'COPYING' }
Copy-Item -LiteralPath $nsisLicense -Destination (Join-Path $licenses 'NSIS.txt')
Copy-Item -LiteralPath (Join-Path $envInfo[0] 'LICENSE.txt') -Destination (Join-Path $licenses 'Python.txt')
Copy-Item -LiteralPath $envInfo[1] -Destination (Join-Path $licenses 'PyInstaller.txt')
Copy-Item -LiteralPath (Join-Path $project 'LICENSE') -Destination (Join-Path $licenses 'Moe-Voice-Reader.txt')
Copy-Item -LiteralPath (Join-Path $project 'installer\THIRD-PARTY-NOTICES.txt') -Destination $licenses
Get-ChildItem -LiteralPath (Join-Path $project 'installer\licenses') -File | Copy-Item -Destination $licenses

# Delete only the files shipped by setup. Keep unrelated files in custom install folders.
$uninstall = @('Delete "$INSTDIR\FishVoiceReader.exe"')
foreach ($file in (Get-ChildItem -LiteralPath $runtime.FullName -Recurse -File)) {
    $relative = $file.FullName.Substring($bundle.Length + 1)
    $uninstall += 'Delete "$INSTDIR\' + $relative + '"'
}
foreach ($folder in (Get-ChildItem -LiteralPath $runtime.FullName -Recurse -Directory | Sort-Object { $_.FullName.Length } -Descending)) {
    $relative = $folder.FullName.Substring($bundle.Length + 1)
    $uninstall += 'RMDir "$INSTDIR\' + $relative + '"'
}
$uninstall += 'RMDir "$INSTDIR\_internal"'
foreach ($file in (Get-ChildItem -LiteralPath $licenses -File)) { $uninstall += 'Delete "$INSTDIR\licenses\' + $file.Name + '"' }
$uninstall += 'RMDir "$INSTDIR\licenses"'
$manifest = Join-Path $workDir 'uninstall.nsh'
[IO.File]::WriteAllLines($manifest, $uninstall, [Text.UTF8Encoding]::new($true))

$output = Join-Path $outputDir 'Moe-Voice-Reader-Setup.exe'
$icon = Join-Path $project 'assets\reader.ico'
& $compiler /WX /INPUTCHARSET UTF8 "/DAPP_VERSION=$version" "/DBUNDLE_DIR=$bundle" "/DOUTPUT_FILE=$output" `
    "/DAPP_ICON=$icon" "/DLICENSE_DIR=$licenses" "/DUNINSTALL_MANIFEST=$manifest" (Join-Path $project 'installer\MoeVoiceReader.nsi')
if ($LASTEXITCODE -ne 0) { throw 'NSIS compilation failed.' }
$digest = (Get-FileHash -LiteralPath $output -Algorithm SHA256).Hash.ToLowerInvariant()
[IO.File]::WriteAllText((Join-Path $outputDir 'SHA256SUMS.txt'), "$digest  Moe-Voice-Reader-Setup.exe`n", [Text.Encoding]::ASCII)
Get-Item -LiteralPath $output
