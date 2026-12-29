<# Restores a backup after checking it. The current state is copied to the backups folder first. #>
param([string]$File)
trap { Write-Host ''; Write-Host "Not finished: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
. (Join-Path $PSScriptRoot 'common.ps1')
if (-not $File) { $File = Read-Host 'Backup file (you can drag it into this window)' }
$p = (Resolve-Path -LiteralPath $File.Trim().Trim('"')).Path
$run = Test-Earshot
if ($run) { Stop-EarshotServer }
try { Invoke-EarshotCli restore $p } finally { if ($run) { Start-EarshotServer } }
