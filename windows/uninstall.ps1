<# Removes the program. The data folder with your progress stays unless -DeleteData is given. Your PDF and audio files are never touched. #>
param([switch]$DeleteData)
trap { Write-Host ''; Write-Host "Not finished: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
. (Join-Path $PSScriptRoot 'common.ps1')
Stop-EarshotServer
Set-Location $env:TEMP
foreach ($n in 'venv', 'app', 'app.new', 'earshot.log', 'earshot.log.err', 'ffmpeg-folder.txt') {
    $p = Join-Path $InstallDir $n
    if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force }
}
foreach ($d in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
    if ($d) { Remove-Item -LiteralPath (Join-Path $d 'Earshot.lnk') -Force -ErrorAction SilentlyContinue }
}
if ($DeleteData) { Remove-Item -LiteralPath $InstallDir -Recurse -Force; Write-Host 'Earshot and all its data were removed.' }
else { Write-Host "Earshot was removed. Your progress is still in $DataDir" }
