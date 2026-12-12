# Creates "Recap Studio.lnk" on the Desktop. It starts START_UI.bat in a minimised console window.
# Run it through CREATE_SHORTCUT.bat (double-click), or:  powershell -ExecutionPolicy Bypass -File make_shortcut.ps1
$ErrorActionPreference = 'Stop'
$root    = Split-Path -Parent $MyInvocation.MyCommand.Path
$target  = Join-Path $root 'START_UI.bat'
$icon    = Join-Path $root 'recap_studio.ico'
if (-not (Test-Path $target)) { Write-Host "START_UI.bat was not found next to this script ($root)."; exit 1 }

$desktop = [Environment]::GetFolderPath('Desktop')
if (-not $desktop -or -not (Test-Path $desktop)) { $desktop = Join-Path $env:USERPROFILE 'Desktop' }
$lnkPath = Join-Path $desktop 'Recap Studio.lnk'

$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut($lnkPath)
$lnk.TargetPath       = $target
$lnk.WorkingDirectory = $root
$lnk.WindowStyle      = 7          # 7 = minimised: the console stays in the taskbar, the browser opens on top
$lnk.Description      = 'Recap Studio'
if (Test-Path $icon) { $lnk.IconLocation = "$icon,0" }
$lnk.Save()
Write-Host "Shortcut created: $lnkPath"
