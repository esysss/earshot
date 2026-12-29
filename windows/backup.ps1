<# Saves a verified copy of the database. -To: folder or drive for the copy, for example a USB stick. #>
param([string]$To)
trap { Write-Host ''; Write-Host "Not finished: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
. (Join-Path $PSScriptRoot 'common.ps1')
if (-not $To) { $To = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Earshot backups' }
New-Item -ItemType Directory -Force -Path $To | Out-Null
Invoke-EarshotCli backup (Join-Path (Resolve-Path -LiteralPath $To).Path ("earshot-backup-{0:yyyy-MM-dd-HHmmss}.db" -f (Get-Date)))
