@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\relink.ps1" %*
echo.
pause
