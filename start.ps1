$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8 = "1"
$env:OMP_NUM_THREADS = "2"
$env:OPENBLAS_NUM_THREADS = "2"
if (-not $env:BANK_JUDGE_DIR) {
    $env:BANK_JUDGE_DIR = Join-Path $env:LOCALAPPDATA 'QuestionBank\judge'
}

# Reuse the signed-in Harness gateway. A started gateway can be shared with other clients.
$gatewayPort = if ($env:DSH_OPENAI_GATEWAY_PORT) { [int]$env:DSH_OPENAI_GATEWAY_PORT } else { 8326 }
function Test-BankGateway {
    $client = [System.Net.Sockets.TcpClient]::new()
    try {
        $client.Connect("127.0.0.1", $gatewayPort)
        return $true
    } catch {
        return $false
    } finally {
        $client.Dispose()
    }
}
if (-not (Test-BankGateway)) {
    $cli = Get-Command dsh.cmd -ErrorAction SilentlyContinue
    $launcher = if ($cli) { $cli.Source } elseif ($env:DSH_HOME) {
        Join-Path (Split-Path -Parent $env:DSH_HOME) 'DeepSeek Harness\resources\runtime\cli\bin\dsh.cmd'
    }
    if ($launcher -and (Test-Path -LiteralPath $launcher -PathType Leaf)) {
        $env:DSH_OPENAI_GATEWAY_HOST = "127.0.0.1"
        $env:DSH_OPENAI_GATEWAY_PORT = "$gatewayPort"
        Start-Process -FilePath $launcher -WindowStyle Hidden -ArgumentList @('web','--host','127.0.0.1','--port','8123','--no-open')
        for ($i = 0; $i -lt 45 -and -not (Test-BankGateway); $i++) {
            Start-Sleep -Milliseconds 500
        }
    }
    if (-not (Test-BankGateway)) {
        Write-Warning "DeepSeek Harness gateway unavailable. Check Harness login, Jet Hub and DSH_HOME."
    }
}
$webIndex = Get-Item -LiteralPath 'web\dist\index.html' -ErrorAction SilentlyContinue
$webInputs = Get-ChildItem -LiteralPath @('web\src','web\index.html','web\vite.config.ts','web\package.json','web\package-lock.json') -File -Recurse
if (-not $webIndex -or ($webInputs | Where-Object LastWriteTimeUtc -GT $webIndex.LastWriteTimeUtc)) {
    Push-Location web
    try {
        $installed = Get-Item -LiteralPath 'node_modules\.package-lock.json' -ErrorAction SilentlyContinue
        if (-not $installed -or (Get-Item -LiteralPath 'package-lock.json').LastWriteTimeUtc -gt $installed.LastWriteTimeUtc) {
            npm ci --no-fund --no-audit
            if ($LASTEXITCODE) { throw 'npm ci failed' }
        }
        npm run build
        if ($LASTEXITCODE) { throw 'Web build failed' }
    } finally { Pop-Location }
}
$url = 'http://127.0.0.1:8765'
$listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
if ($listeners.Port -contains 8765) {
    try {
        $meta = Invoke-RestMethod -Uri "$url/api/meta" -TimeoutSec 5 -MaximumRedirection 0
    } catch {
        throw "Port 8765 is busy. Cannot reach the question bank at $url."
    }
    if (-not ($meta.model -and $meta.judge -and $meta.tree)) {
        throw 'Port 8765 is in use by another application.'
    }
    Write-Host "Already running: $url"
    return
}
Write-Host "Starting $url (Ctrl+C to stop)"
# Let Uvicorn handle Ctrl+C when NumPy loads Intel's Fortran runtime.
$env:FOR_DISABLE_CONSOLE_CTRL_HANDLER = '1'
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765 --workers 1
exit $LASTEXITCODE
