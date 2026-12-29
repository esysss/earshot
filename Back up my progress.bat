@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\backup.ps1" %*
echo.
pause
