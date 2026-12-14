# Adds Claude Voice to the Start menu, from where it can be pinned to the taskbar.
# Windows lets only the user pin an app, so this script cannot do that last step.
param([string]$Folder = [Environment]::GetFolderPath('Programs'))
$ErrorActionPreference = 'Stop'

$exe = Join-Path $PSScriptRoot 'app\src-tauri\target\release\claude-voice.exe'
if (-not (Test-Path -LiteralPath $exe)) {
    throw "The app is not built yet. Run: npm --prefix app run tauri build -- --no-bundle"
}

$path = Join-Path $Folder 'Claude Voice.lnk'
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$shortcut.TargetPath = $exe
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.IconLocation = "$exe,0"
$shortcut.Description = 'Talk with Claude'
$shortcut.Save()

Write-Output "Added $path"
Write-Output 'To pin it: open Start, type "Claude Voice", right-click it and choose "Pin to taskbar".'
