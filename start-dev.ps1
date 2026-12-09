# ListingFlow AI — Local Development Launcher (Windows PowerShell)
# Usage: .\start-dev.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Starting ListingFlow AI FastAPI Backend on http://127.0.0.1:8005 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Root\backend'; uv run uvicorn app.main:app --host 127.0.0.1 --port 8005 --reload"

Write-Host "Starting ListingFlow AI Next.js Frontend on http://localhost:3000 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$Root\frontend'; npm run dev"

Write-Host "ListingFlow AI is launching! Open http://localhost:3000 in your browser." -ForegroundColor Green
