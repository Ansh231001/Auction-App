$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\frontend")
if (-not $env:NEXT_PUBLIC_API_URL) {
    $env:NEXT_PUBLIC_API_URL = "http://127.0.0.1:8000"
}
if (-not $env:NEXT_PUBLIC_WS_URL) {
    $env:NEXT_PUBLIC_WS_URL = "ws://127.0.0.1:8000"
}
Write-Host "Starting Next.js frontend on http://localhost:3000 (API: $env:NEXT_PUBLIC_API_URL)..." -ForegroundColor Cyan
npm.cmd run dev
