param([string]$Folder)
trap { Write-Host ''; Write-Host "Not finished: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
. (Join-Path $PSScriptRoot 'common.ps1')
if (-not $Folder) { $Folder = Read-Host 'Folder with your PDF and audiobook files (you can drag it into this window)' }
Invoke-EarshotCli relink $Folder.Trim().Trim('"')
