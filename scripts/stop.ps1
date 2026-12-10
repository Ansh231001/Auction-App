$ErrorActionPreference = "Stop"
Write-Host "Stopping SDCC Cricket Auction services (PostgreSQL data and uploads volumes are preserved)..." -ForegroundColor Yellow
docker compose --profile named-tunnel down
