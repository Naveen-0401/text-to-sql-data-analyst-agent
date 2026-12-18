# ==============================================================================
# Text-to-SQL Data Analyst Agent - Windows PowerShell Startup Script
# Launches FastAPI backend (port 8000) and Streamlit frontend (port 8501).
# ==============================================================================

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Error "Virtual environment not found at .venv. Run .\scripts\setup.ps1 first."
}

Write-Host "Starting FastAPI backend at http://127.0.0.1:8000 ..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath $VenvPython `
    -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory $ProjectRoot `
    -PassThru

Start-Sleep -Seconds 2

Write-Host "Starting Streamlit frontend at http://127.0.0.1:8501 ..." -ForegroundColor Cyan
try {
    & $VenvPython -m streamlit run frontend/app.py --server.address 127.0.0.1 --server.port 8501
} finally {
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Write-Host "Stopping FastAPI backend..." -ForegroundColor Yellow
        Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
    }
}
