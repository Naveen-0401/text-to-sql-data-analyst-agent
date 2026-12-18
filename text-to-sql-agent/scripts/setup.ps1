# ==============================================================================
# Text-to-SQL Data Analyst Agent - Windows PowerShell Setup Script
# ==============================================================================

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "1. Checking Python installation..." -ForegroundColor Cyan
python --version

if (-not (Test-Path ".venv")) {
    Write-Host "2. Creating virtual environment (.venv)..." -ForegroundColor Cyan
    python -m venv .venv
} else {
    Write-Host "2. Virtual environment (.venv) already exists." -ForegroundColor Yellow
}

Write-Host "3. Installing Python dependencies..." -ForegroundColor Cyan
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt

if (-not (Test-Path ".env")) {
    Write-Host "4. Creating .env from .env.example..." -ForegroundColor Cyan
    Copy-Item ".env.example" ".env"
    Write-Host "   Please edit .env to set GEMINI_API_KEY, DATABASE_URL, and SETUP_DATABASE_URL." -ForegroundColor Yellow
} else {
    Write-Host "4. .env already exists (leaving untouched)." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Setup complete!" -ForegroundColor Green
Write-Host "Next steps:"
Write-Host "  1. Update .env with your PostgreSQL passwords and GEMINI_API_KEY."
Write-Host "  2. Initialize & seed PostgreSQL:"
Write-Host "     .\.venv\Scripts\python.exe database\seed_data.py --configure-role"
Write-Host "  3. Launch the application:"
Write-Host "     .\scripts\run.ps1"
