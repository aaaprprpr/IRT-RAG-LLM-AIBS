[CmdletBinding()]
param(
    [string] $ISCC = $env:ISCC
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $root '.runtime\desktop\QuestionBank\QuestionBank.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
    throw "请先生成桌面程序，未找到 $exe"
}

if (-not $ISCC) {
    $ISCC = (Get-Command ISCC.exe -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1).Source
    if (-not $ISCC) {
        $ISCC = @(
            "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
            "$([Environment]::GetFolderPath('ProgramFilesX86'))\Inno Setup 6\ISCC.exe"
        ) | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
    }
}
if (-not $ISCC -or -not (Test-Path -LiteralPath $ISCC -PathType Leaf)) {
    throw '找不到 Inno Setup 编译器，请用 -ISCC 传入 ISCC.exe 的完整路径。'
}

$version = (Get-Content -LiteralPath (Join-Path $root 'web\package.json') -Encoding UTF8 -Raw |
    ConvertFrom-Json).version
if ($version -notmatch '^\d+\.\d+\.\d+$') {
    throw "不支持的应用版本 $version"
}
& $ISCC "/DProductVersion=$version" (Join-Path $PSScriptRoot 'questionbank.iss')
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup 编译失败，退出码 $LASTEXITCODE"
}
Get-Item -LiteralPath (Join-Path $root '发布\算法题库-Setup.exe')
