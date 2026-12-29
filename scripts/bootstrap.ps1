$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Venv = Join-Path $Root ".venv"
$Py = Join-Path $Venv "Scripts\python.exe"

if (-not (Test-Path $Py)) {
    Write-Host "creating $Venv"
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 -m venv $Venv
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        & python -m venv $Venv
    } else {
        throw "Python 3.11 or later was not found. Install Python first."
    }
    if ($LASTEXITCODE -ne 0) {
        throw "venv creation failed with exit status $LASTEXITCODE"
    }
}

& $Py -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if ($LASTEXITCODE -ne 0) {
    throw "Python 3.11 or later is required."
}

& $Py -m pip install --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    throw "dependency install failed with exit status $LASTEXITCODE"
}

& $Py -m pip install --disable-pip-version-check --no-deps -e .
if ($LASTEXITCODE -ne 0) {
    throw "package install failed with exit status $LASTEXITCODE"
}

Write-Host "bootstrap complete"
Write-Host "activate: . .venv\Scripts\Activate.ps1"
Write-Host "next: copy .env.example to .env and fill your API keys"
