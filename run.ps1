# Start EventSync:  .\run.ps1   ->  http://127.0.0.1:5000
Set-Location $PSScriptRoot
$env:FLASK_APP = "run.py"
& (Join-Path $PSScriptRoot ".venv\Scripts\python.exe") run.py
