trap { Write-Host ''; Write-Host "Not finished: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
. (Join-Path $PSScriptRoot 'common.ps1')
Stop-EarshotServer
Write-Host 'Earshot has stopped. Your progress is saved.'
