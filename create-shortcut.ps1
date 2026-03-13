# Creates a "Whisper Dictation" shortcut on the Desktop that can be pinned to the taskbar.
# Run: powershell -ExecutionPolicy Bypass -File create-shortcut.ps1

$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$DesktopPath = [Environment]::GetFolderPath("Desktop")
$ShortcutPath = Join-Path $DesktopPath "Whisper Dictation.lnk"

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)

# Point directly to pythonw.exe (a real .exe) so Windows allows pinning to taskbar
$Shortcut.TargetPath = Join-Path $AppDir ".venv\Scripts\pythonw.exe"
$Shortcut.Arguments = "src\main.py"
$Shortcut.WorkingDirectory = $AppDir
$Shortcut.IconLocation = Join-Path $AppDir "assets\icon.ico"
$Shortcut.Description = "Whisper Dictation - Speech to Text with Copilot cleanup"
$Shortcut.Save()

Write-Host "Shortcut created: $ShortcutPath"
Write-Host ""
Write-Host "To pin to taskbar:"
Write-Host "  1. Right-click 'Whisper Dictation' on your Desktop"
Write-Host "  2. Select 'Show more options' (Windows 11)"
Write-Host "  3. Click 'Pin to taskbar'"
