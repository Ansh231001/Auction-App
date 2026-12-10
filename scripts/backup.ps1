param(
    [string]$BackupDir = ".\backups"
)
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$ts = Get-Date -Format "yyyyMMdd_HHmmss"
$outFile = Join-Path $BackupDir "sdcc_auction_$ts.sql"
Write-Host "Creating PostgreSQL backup at $outFile..." -ForegroundColor Cyan
docker compose exec -T postgres pg_dump -U auction -d sdcc_auction --clean --if-exists > $outFile
Write-Host "Backup complete: $outFile" -ForegroundColor Green
