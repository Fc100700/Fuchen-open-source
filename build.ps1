#requires -Version 5.1
# powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
[CmdletBinding()]
param(
    [string]$PythonExe,
    [string]$RarExe
)

$ErrorActionPreference = 'Stop'
$work = Join-Path $PSScriptRoot 'build'
$output = Join-Path $PSScriptRoot ('dist\' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
$icon = Join-Path $PSScriptRoot 'window\.ico'
if (-not (Test-Path -LiteralPath $icon -PathType Leaf)) {
    $icon = Join-Path $PSScriptRoot 'window.ico'
}
if (-not (Test-Path -LiteralPath $icon -PathType Leaf)) {
    throw '找不到图标，请检查项目中的 window\.ico 或 window.ico。'
}

if (-not $PythonExe) {
    $PythonExe = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) { $PythonExe = 'python.exe' }
}
$PythonExe = (Get-Command -Name $PythonExe -CommandType Application -ErrorAction Stop).Source

if (-not $RarExe) {
    $RarExe = @(
        "$env:ProgramFiles\WinRAR\Rar.exe"
        "${env:ProgramFiles(x86)}\WinRAR\Rar.exe"
        "$env:LOCALAPPDATA\Programs\WinRAR\Rar.exe"
        'rar.exe'
    ) | ForEach-Object { Get-Command -Name $_ -CommandType Application -ErrorAction SilentlyContinue } |
        Select-Object -First 1 -ExpandProperty Source
}
if (-not $RarExe) { throw '找不到 Rar.exe，请安装 WinRAR 或通过 -RarExe 指定路径。' }
$RarExe = (Get-Command -Name $RarExe -CommandType Application -ErrorAction Stop).Source

Push-Location -LiteralPath $PSScriptRoot
try {
    Write-Host "[1/4] 检查依赖和固件   $PythonExe"
    $version = & $PythonExe -B -c 'import PyInstaller, Fuchen; from fuchen_app.flasher import load_images; load_images(); print(Fuchen.VERSION)'
    if ($LASTEXITCODE -ne 0) {
        throw '检查失败。请查看上面的错误，确认固件完整，并在当前 Python 环境安装 PyInstaller 和 requirements.txt 中的依赖。'
    }

    # 从界面版本生成 Windows 文件属性，避免分开维护版本号。
    if ($version -notmatch '^V(\d+)\.(\d+)(?:\.(\d+))?$') { throw "无法识别版本号 $version。" }
    $numbers = ([int]$Matches[1], [int]$Matches[2], [int]$Matches[3], 0) -join ', '
    New-Item -ItemType Directory -Path $work -Force | Out-Null
    $versionFile = Join-Path $work 'version.txt'
    @"
VSVersionInfo(
    ffi=FixedFileInfo(filevers=($numbers), prodvers=($numbers)),
    kids=[
        StringFileInfo([StringTable('080404B0', [
            StringStruct('FileDescription', 'Fuchen 浮沉'),
            StringStruct('FileVersion', '$version'),
            StringStruct('OriginalFilename', 'Fuchen.exe'),
            StringStruct('ProductName', 'Fuchen'),
            StringStruct('ProductVersion', '$version')
        ])]),
        VarFileInfo([VarStruct('Translation', [2052, 1200])])
    ]
)
"@ | Set-Content -LiteralPath $versionFile -Encoding UTF8

    Write-Host "[2/4] 打包 Fuchen.exe $version   图标 $icon"
    # 每次使用新目录，避免覆盖旧版程序运行时保存的配置和脚本。
    New-Item -ItemType Directory -Path $output | Out-Null
    $options = @(
        '--name', 'Fuchen', '--onedir', '--windowed', '--noupx'
        '--icon', $icon, '--version-file', $versionFile
        '--specpath', $work, '--workpath', $work, '--distpath', $output
        '--add-data', "$PSScriptRoot\assets:assets"
        '--collect-data', 'esptool'
        '--hidden-import', 'pynput.keyboard._win32'
        '--hidden-import', 'pynput.mouse._win32'
        '--exclude-module', 'numpy'
        (Join-Path $PSScriptRoot 'Fuchen.py')
    )
    & $PythonExe -B -m PyInstaller @options
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败，退出码 $LASTEXITCODE。" }

    # 仅从新生成的程序目录压缩，保留顶层 Fuchen 文件夹。
    Set-Location -LiteralPath $output
    if (-not (Test-Path -LiteralPath 'Fuchen\Fuchen.exe' -PathType Leaf)) { throw '未生成 Fuchen.exe。' }
    if ((Get-Item -LiteralPath 'Fuchen\Fuchen.exe').VersionInfo.ProductVersion -ne $version) {
        throw '程序版本与打包版本不一致。'
    }
    Copy-Item -LiteralPath "$PSScriptRoot\LICENSE", "$PSScriptRoot\THIRD_PARTY_NOTICES.md", "$PSScriptRoot\licenses" -Destination 'Fuchen' -Recurse

    Write-Host '[3/4] 创建并校验 Fuchen.zip'
    & $PythonExe -m zipfile -c Fuchen.zip Fuchen
    if ($LASTEXITCODE -ne 0) { throw 'ZIP 压缩失败。' }
    & $PythonExe -c "import sys, zipfile; sys.exit(zipfile.ZipFile('Fuchen.zip').testzip())"
    if ($LASTEXITCODE -ne 0) { throw 'ZIP 完整性校验失败。' }

    Write-Host '[4/4] 创建并校验 Fuchen.rar'
    & $RarExe a -cfg- -idq -m3 -t Fuchen.rar Fuchen
    if ($LASTEXITCODE -ne 0) { throw "RAR 压缩或校验失败，退出码 $LASTEXITCODE。" }

    Write-Host "打包完成   $output" -ForegroundColor Green
    Get-Item -LiteralPath 'Fuchen\Fuchen.exe', 'Fuchen.zip', 'Fuchen.rar' | Select-Object FullName, Length
}
finally {
    Pop-Location
}
