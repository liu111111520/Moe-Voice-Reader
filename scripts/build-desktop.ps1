param(
    [string]$PythonPath,
    [string]$DistPath
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
if (-not $PythonPath) { $PythonPath = Join-Path $project '.venv-desktop\Scripts\python.exe' }
if (-not $DistPath) { $DistPath = Join-Path $project 'dist' }
$python = (Resolve-Path -LiteralPath $PythonPath -ErrorAction Stop).Path
if (-not (Test-Path -LiteralPath $python)) { throw '桌面构建环境不存在。' }
Set-Location -LiteralPath $project
$env:PIP_CACHE_DIR = Join-Path $project 'data\pip-cache'
$readerOriginalPath = $env:PATH
try {
    $basePython = & $python -c 'import sys; print(sys.base_prefix)'
    if ($LASTEXITCODE -ne 0) { throw '无法找到 Python 安装目录。' }
    $env:PATH = (Split-Path -Parent $python),$basePython,(Join-Path $env:SystemRoot 'System32'),$env:SystemRoot -join ';'
    & $python -X utf8 scripts\make_icon.py
    if ($LASTEXITCODE -ne 0) { throw '图标生成失败。' }
    $bundleDir = Join-Path $DistPath 'FishVoiceReader'
    $bundlePrefix = ([IO.Path]::GetFullPath($bundleDir)).TrimEnd('\') + '\'
    $lockedProc = Get-Process -Name 'FishVoiceReader*' -ErrorAction SilentlyContinue | Where-Object {
        $_.Path -and ([IO.Path]::GetFullPath($_.Path)).StartsWith($bundlePrefix, [StringComparison]::OrdinalIgnoreCase)
    } | Select-Object -First 1
    if ($lockedProc) {
        throw "检测到正在运行的 FishVoiceReader.exe（PID $($lockedProc.Id)），请先从系统托盘彻底退出程序后再重新打包。"
    }
    if (Test-Path -LiteralPath $bundleDir) { Remove-Item -LiteralPath $bundleDir -Recurse -Force }
    & $python -X utf8 -m PyInstaller --clean --noconfirm --distpath $DistPath --workpath (Join-Path $project 'build') FishVoiceReader.spec
    if ($LASTEXITCODE -ne 0) { throw '打包失败。' }
} finally { $env:PATH = $readerOriginalPath }
