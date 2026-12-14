$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Install Python 3.11 or newer and run this script again."
}

$version = python -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"
$parts = $version.Split(".")
if ([int]$parts[0] -lt 3 -or ([int]$parts[0] -eq 3 -and [int]$parts[1] -lt 11)) {
    throw "Python 3.11 or newer is required. This shell has $version."
}

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create .venv" }
}

& $Python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed" }

& $Python -m pip install -e ".[dev]"
if ($LASTEXITCODE -ne 0) { throw "Dependency install failed" }

Write-Host "Virtual environment ready: .\.venv\Scripts\python.exe"
