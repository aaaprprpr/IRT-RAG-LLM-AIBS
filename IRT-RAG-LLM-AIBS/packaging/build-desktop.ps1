param(
    [string]$Python = "python",
    [string]$WorkPath = ".runtime\pyinstaller",
    [switch]$ReuseWeb
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$env:PYTHONUTF8 = '1'
if (!$ReuseWeb) {
    npm --prefix web run build
    if ($LASTEXITCODE) { throw "Web build failed" }
}
if (!(Test-Path ".runtime\judge\python-3.12.0.wasm")) {
    & $Python -m app.judge_setup
    if ($LASTEXITCODE) { throw "WASI setup failed" }
}
& $Python -m PyInstaller --noconfirm --distpath .runtime\desktop --workpath $WorkPath packaging\questionbank.spec
if ($LASTEXITCODE) { throw "PyInstaller failed" }
