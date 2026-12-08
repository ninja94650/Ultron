<#
.SYNOPSIS
Launch ULTRON as a background Windows tray application with encrypted Remote PWA enabled.

.PARAMETER InstallStartup
Create a Windows Startup shortcut so ULTRON launches automatically in the background on login.
#>
param(
    [switch]$InstallStartup,
    [switch]$NoVoice,
    [switch]$NoGreeting
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$PythonW = Join-Path $Root ".venv\Scripts\pythonw.exe"
$PythonExe = Join-Path $Root ".venv\Scripts\python.exe"
$Runner = if (Test-Path $PythonW) { $PythonW } else { $PythonExe }

if (-not (Test-Path $Runner)) {
    throw "Virtual environment Python not found at $Runner"
}

$ArgsList = @("main.py", "--remote", "--show-hud")
if ($NoVoice) { $ArgsList += "--no-voice" }
if ($NoGreeting) { $ArgsList += "--no-greeting" }

if ($InstallStartup) {
    $StartupDir = [Environment]::GetFolderPath("Startup")
    $ShortcutPath = Join-Path $StartupDir "ULTRON Remote Background.lnk"
    $WshShell = New-Object -ComObject WScript.Shell
    $Shortcut = $WshShell.CreateShortcut($ShortcutPath)
    $Shortcut.TargetPath = $Runner
    $Shortcut.Arguments = ($ArgsList -join " ")
    $Shortcut.WorkingDirectory = $Root
    $Shortcut.WindowStyle = 7
    $Shortcut.Description = "ULTRON Background Assistant & Private Remote PWA"
    $Shortcut.Save()
    Write-Host "Installed Startup shortcut: $ShortcutPath"
}

Start-Process -FilePath $Runner -ArgumentList $ArgsList -WorkingDirectory $Root -WindowStyle Hidden
Write-Host "ULTRON started in the background with Remote PWA enabled (--remote). Look for the ULTRON icon in your system tray."
