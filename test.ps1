# Run the automated test-suite:  .\test.ps1
Set-Location $PSScriptRoot
& (Join-Path $PSScriptRoot ".venv\Scripts\python.exe") -m pytest -v
