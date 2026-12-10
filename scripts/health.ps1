$ErrorActionPreference = "Stop"

$appPort = "8080"
if (Test-Path ".env") {
    $portLine = Get-Content ".env" | Where-Object { $_ -match "^APP_PORT=(\d+)" } | Select-Object -First 1
    if ($portLine -and $portLine -match "^APP_PORT=(\d+)") {
        $appPort = $Matches[1]
    }
}

Write-Host "=== Docker Services ===" -ForegroundColor Cyan
docker compose ps

Write-Host "`n=== PostgreSQL Health ===" -ForegroundColor Cyan
docker compose exec -T postgres pg_isready -U auction -d sdcc_auction

Write-Host "`n=== Unified Proxy & Backend Health (http://127.0.0.1:${appPort}/api/health) ===" -ForegroundColor Cyan
try {
    $res = Invoke-RestMethod -Uri "http://127.0.0.1:${appPort}/api/health" -TimeoutSec 5
    $res | ConvertTo-Json
} catch {
    Write-Host "Proxy/Backend health check failed: $_" -ForegroundColor Red
    exit 1
}

& (Join-Path $PSScriptRoot "link.ps1") -WaitSeconds 2
