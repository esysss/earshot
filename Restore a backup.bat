@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\restore.ps1" %*
echo.
pause
