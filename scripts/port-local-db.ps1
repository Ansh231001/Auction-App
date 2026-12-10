param(
    [string]$SqlitePath = ".\backend\local_auction.db"
)
$ErrorActionPreference = "Stop"

if (-not (Test-Path $SqlitePath)) {
    Write-Error "Local SQLite database not found at: $SqlitePath"
    exit 1
}

Write-Host "Ensuring PostgreSQL and Backend containers are running..." -ForegroundColor Cyan
docker compose up -d postgres backend

Write-Host "Waiting for backend container to become healthy..." -ForegroundColor Cyan
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    try {
        $res = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 2
        if ($res.database -eq "connected") {
            $ready = $true
            break
        }
    } catch {}
    Start-Sleep -Seconds 2
}
if (-not $ready) {
    Write-Error "Backend did not become healthy in time. Check 'docker compose logs backend'."
    exit 1
}

Write-Host "Copying $SqlitePath into backend container and importing into PostgreSQL..." -ForegroundColor Cyan
docker compose cp $SqlitePath backend:/tmp/local_auction.db
docker compose exec -T backend python -m app.migrate_sqlite /tmp/local_auction.db --replace
docker compose exec -T backend rm -f /tmp/local_auction.db

foreach ($uploadDir in @(".\backend\uploads", ".\uploads")) {
    if (Test-Path $uploadDir) {
        $files = Get-ChildItem -Path $uploadDir -File -ErrorAction SilentlyContinue
        if ($files.Count -gt 0) {
            Write-Host "Copying uploaded media files from $uploadDir into Docker volume..." -ForegroundColor Cyan
            foreach ($f in $files) {
                docker compose cp $f.FullName "backend:/app/uploads/$($f.Name)"
            }
        }
    }
}

Write-Host "Porting complete! All players, teams, users, and media are now in Docker." -ForegroundColor Green
