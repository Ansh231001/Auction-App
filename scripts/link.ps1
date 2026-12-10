param(
    [int]$WaitSeconds = 20
)
$ErrorActionPreference = "SilentlyContinue"

$appPort = "8080"
if (Test-Path ".env") {
    $portLine = Get-Content ".env" | Where-Object { $_ -match "^APP_PORT=(\d+)" } | Select-Object -First 1
    if ($portLine -and $portLine -match "^APP_PORT=(\d+)") {
        $appPort = $Matches[1]
    }
}

$lanIp = Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object {
        $_.IPAddress -notmatch "^127\." -and
        $_.IPAddress -notmatch "^169\.254\." -and
        $_.InterfaceAlias -notmatch "vEthernet|Loopback|WSL|Docker"
    } |
    Select-Object -First 1 -ExpandProperty IPAddress

$tunnelUrl = $null
$deadline = (Get-Date).AddSeconds($WaitSeconds)
do {
    $logs = docker compose logs --no-color cloudflared 2>$null
    if ($logs) {
        $match = ($logs | Select-String -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" -AllMatches).Matches | Select-Object -Last 1
        if ($match) {
            $tunnelUrl = $match.Value
            break
        }
    }
    if ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 2
    }
} while ((Get-Date) -lt $deadline)

Write-Host ""
Write-Host "================ SDCC AUCTION LINKS ================" -ForegroundColor Cyan
if ($tunnelUrl) {
    Write-Host "Public Spectator Link (Read-Only, No Login) : $tunnelUrl" -ForegroundColor Cyan
    Write-Host "Public Captain Login Link                  : $tunnelUrl/login" -ForegroundColor Green
} else {
    Write-Host "Public Tunnel Link        : Not ready yet (run .\scripts\link.ps1 in a few seconds, or check 'docker compose logs cloudflared')" -ForegroundColor Yellow
}
if ($lanIp) {
    Write-Host "Same Wi-Fi Spectator Link : http://${lanIp}:${appPort}" -ForegroundColor White
    Write-Host "Same Wi-Fi Captain Login  : http://${lanIp}:${appPort}/login" -ForegroundColor White
}
Write-Host "Localhost (Host / TV)     : http://localhost:${appPort}" -ForegroundColor White
Write-Host "====================================================" -ForegroundColor Cyan
Write-Host ""
