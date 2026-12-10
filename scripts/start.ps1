param(
    [switch]$LocalOnly,
    [switch]$NamedTunnel
)
$ErrorActionPreference = "Stop"

Write-Host "Starting SDCC Cricket Auction (PostgreSQL + Backend + Frontend + Proxy)..." -ForegroundColor Cyan

if ($NamedTunnel) {
    docker compose --profile named-tunnel up -d --build postgres backend frontend proxy cloudflared-named
} elseif ($LocalOnly) {
    docker compose up -d --build postgres backend frontend proxy
} else {
    docker compose up -d --build postgres backend frontend proxy cloudflared
}

docker compose ps

if (-not $LocalOnly -and -not $NamedTunnel) {
    & (Join-Path $PSScriptRoot "link.ps1") -WaitSeconds 25
} else {
    $appPort = "8080"
    if (Test-Path ".env") {
        $portLine = Get-Content ".env" | Where-Object { $_ -match "^APP_PORT=(\d+)" } | Select-Object -First 1
        if ($portLine -and $portLine -match "^APP_PORT=(\d+)") {
            $appPort = $Matches[1]
        }
    }
    Write-Host "`nAuction ready at: http://localhost:${appPort}" -ForegroundColor Green
}
