$ErrorActionPreference = 'Stop'

# Creates only the Python project environment. It never downloads or manages model files.
$python = Get-Command py -ErrorAction SilentlyContinue
if (-not $python) {
    throw 'Python launcher (py) was not found.'
}

if (-not (Test-Path '.venv')) {
    & py -3.11 -m venv .venv
}

& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -e '.[dev]'
Write-Host 'Environment ready. No model files were downloaded or changed.'
