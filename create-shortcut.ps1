# Creates a "Whisper Dictation" shortcut on the Desktop
# Run: powershell -ExecutionPolicy Bypass -File create-shortcut.ps1

$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$DesktopPath = [Environment]::GetFolderPath("Desktop")
$ShortcutPath = Join-Path $DesktopPath "Whisper Dictation.lnk"

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = Join-Path $AppDir "run.vbs"
$Shortcut.WorkingDirectory = $AppDir
$Shortcut.IconLocation = Join-Path $AppDir "assets\icon.ico"
$Shortcut.Description = "Whisper Dictation - Speech to Text with Copilot cleanup"
$Shortcut.WindowStyle = 7  # Minimized
$Shortcut.Save()

Write-Host "Shortcut created: $ShortcutPath"
Write-Host ""
Write-Host "To pin to taskbar: Right-click the shortcut on your Desktop, select Show more options, then Pin to taskbar"
