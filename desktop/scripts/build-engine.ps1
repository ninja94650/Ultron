$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$desktopDir = Join-Path $repoRoot 'desktop'
$engineOutput = Join-Path $desktopDir 'engine-build'
$entryPoint = Join-Path $repoRoot 'main.py'

if (-not (Test-Path $entryPoint)) {
  throw "ULTRON entry point not found: $entryPoint"
}

if (Test-Path $engineOutput) {
  Remove-Item -LiteralPath $engineOutput -Recurse -Force
}
New-Item -ItemType Directory -Path $engineOutput -Force | Out-Null

$pyinstallerArgs = @(
  '--noconfirm', '--clean', '--onedir',
  '--name', 'ultron-engine',
  '--distpath', $engineOutput,
  '--workpath', (Join-Path $desktopDir '.pyinstaller-work'),
  '--specpath', (Join-Path $desktopDir '.pyinstaller-work'),
  '--collect-submodules', 'langgraph',
  '--collect-submodules', 'langchain',
  '--collect-submodules', 'langchain_core',
  '--collect-submodules', 'langgraph.checkpoint.sqlite',
  '--hidden-import', 'mission_control_api',
  '--collect-all', 'fastapi',
  '--collect-all', 'starlette',
  '--collect-all', 'uvicorn',
  '--collect-all', 'pydantic',
  '--collect-all', 'keyring',
  '--collect-submodules', 'openai',
  '--collect-all', 'pystray',
  '--collect-all', 'PIL',
  '--collect-all', 'whisper',
  '--collect-all', 'sounddevice',
  '--collect-all', 'google.genai',
  $entryPoint
)

$skillsDir = Join-Path $repoRoot 'skills'
if (Test-Path $skillsDir) {
  $pyinstallerArgs = @('--add-data', "$skillsDir;skills") + $pyinstallerArgs
}

Push-Location $repoRoot
try {
  & python -m PyInstaller @pyinstallerArgs
  if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
  }
  $builtExe = Join-Path $engineOutput 'ultron-engine\ultron-engine.exe'
  if (-not (Test-Path $builtExe)) {
    throw "Expected bundled engine was not produced: $builtExe"
  }
  Write-Host "Bundled engine ready: $builtExe"
}
finally {
  Pop-Location
}
