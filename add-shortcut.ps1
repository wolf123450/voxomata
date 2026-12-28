# Adds Voxomata to the Start menu, from where it can be pinned to the taskbar.
# Windows lets only the user pin an app, so this script cannot do that last step.
param([string]$Folder = [Environment]::GetFolderPath('Programs'))
$ErrorActionPreference = 'Stop'

$exe = Join-Path $PSScriptRoot 'app\src-tauri\target\release\voxomata.exe'
if (-not (Test-Path -LiteralPath $exe)) {
    throw "The app is not built yet. Run: npm --prefix app run tauri build -- --no-bundle"
}

$path = Join-Path $Folder 'Voxomata.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($path)
$shortcut.TargetPath = $exe
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.IconLocation = "$exe,0"
$shortcut.Description = 'Talk with Claude'
$shortcut.Save()

Write-Output "Added $path"

# The app was called Claude Voice before. Remove that shortcut, but only if it opens the app in this folder.
$old = Join-Path $Folder 'Claude Voice.lnk'
if (Test-Path -LiteralPath $old) {
    $target = $shell.CreateShortcut($old).TargetPath
    if ($target.StartsWith("$PSScriptRoot\", [StringComparison]::OrdinalIgnoreCase)) {
        Remove-Item -LiteralPath $old
        Write-Output "Removed the old shortcut $old"
    } else {
        Write-Output "Kept $old, because it opens something outside this folder: $target"
    }
}
Write-Output 'To pin it: open Start, type "Voxomata", right-click it and choose "Pin to taskbar".'
