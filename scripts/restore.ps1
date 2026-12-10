param(
    [Parameter(Mandatory=$true)]
    [string]$BackupFile
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path $BackupFile)) {
    Write-Error "Backup file not found: $BackupFile"
    exit 1
}
Write-Host "Restoring PostgreSQL database from $BackupFile..." -ForegroundColor Yellow
Get-Content $BackupFile -Raw | docker compose exec -T postgres psql -U auction -d sdcc_auction
Write-Host "Restore complete." -ForegroundColor Green
