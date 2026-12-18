# One-time setup for Windows PowerShell:  .\setup.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python 3.10+ was not found. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH')."
}

Write-Host "1/5  Creating virtual environment (.venv)..." -ForegroundColor Yellow
python -m venv .venv
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

Write-Host "2/5  Installing dependencies..." -ForegroundColor Yellow
& $py -m pip install --upgrade pip
& $py -m pip install -r requirements.txt

Write-Host "3/5  Creating .env with a random SECRET_KEY..." -ForegroundColor Yellow
if (-not (Test-Path ".env")) {
    $key = (& $py -c "import secrets; print(secrets.token_hex(32))").Trim()
    (Get-Content ".env.example") -replace "change-me-to-a-long-random-string", $key | Set-Content ".env" -Encoding ascii
}

$env:FLASK_APP = "run.py"
Write-Host "4/5  Creating database tables (migrations)..." -ForegroundColor Yellow
& $py -m flask db upgrade

Write-Host "5/5  Loading demo data..." -ForegroundColor Yellow
& $py -m flask seed

Write-Host ""
Write-Host "Setup complete. Start the app with:  .\run.ps1" -ForegroundColor Green
