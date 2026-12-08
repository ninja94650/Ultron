# ULTRON Windows local launcher
# Run from a PowerShell terminal in the repository root.
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$DesktopDir = Join-Path $RepoRoot "desktop_app"
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"

if (-not (Get-Command py -ErrorAction SilentlyContinue) -and -not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python 3.10+ is required. Install it from https://www.python.org/downloads/windows/ and enable the Python launcher."
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "Node.js LTS is required. Install it from https://nodejs.org/."
}
if (-not (Test-Path $VenvPython)) {
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3.12 -m venv (Join-Path $RepoRoot ".venv") }
    else { python -m venv (Join-Path $RepoRoot ".venv") }
}
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -e $RepoRoot
& $VenvPython -m pip install -r (Join-Path $RepoRoot "requirements-live.txt")
& $VenvPython -m pip install -r (Join-Path $RepoRoot "requirements-desktop.txt")

if (-not (Test-Path (Join-Path $DesktopDir "node_modules"))) {
    Push-Location $DesktopDir
    try { npm install } finally { Pop-Location }
}

if (-not (Test-Path (Join-Path $RepoRoot ".env"))) {
    Write-Warning "No .env file found. ULTRON can start, but cloud chat/vision/Live features need provider credentials in the OS secret store or local environment."
}
$env:ULTRON_PYTHON = $VenvPython
$env:ULTRON_MAX_SPEND = "0"
Push-Location $DesktopDir
try { npm start } finally { Pop-Location }
