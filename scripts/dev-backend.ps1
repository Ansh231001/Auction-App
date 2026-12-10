$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\backend")
if (-not $env:DATABASE_URL) {
    $env:DATABASE_URL = "sqlite+aiosqlite:///./local_auction.db"
}
if (-not $env:ENVIRONMENT) {
    $env:ENVIRONMENT = "development"
}
Write-Host "Starting FastAPI backend on http://127.0.0.1:8000 (DB: $env:DATABASE_URL)..." -ForegroundColor Cyan
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
