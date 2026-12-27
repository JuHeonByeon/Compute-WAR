$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    throw 'Run scripts/install-demo.ps1 first.'
}
if (-not (Test-Path -LiteralPath 'frontend\dist\index.html')) {
    throw 'Built frontend is missing. Run scripts/install-demo.ps1 -BuildFromSource.'
}
Write-Host 'Private local v4 city federation game: http://127.0.0.1:8000 (open in your browser). Ctrl+C stops server. Compute is OFF initially.'
& .\.venv\Scripts\python.exe -m uvicorn backend.city_main:app --host 127.0.0.1 --port 8000
exit $LASTEXITCODE
