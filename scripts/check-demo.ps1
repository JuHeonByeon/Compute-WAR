$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) { throw 'Run install-demo.ps1 first.' }
& .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
& .\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v
if ($LASTEXITCODE -ne 0) { throw 'Backend checks failed.' }
& .\.venv\Scripts\python.exe tests/qa_cities.py
exit $LASTEXITCODE
