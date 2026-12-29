# Shared by all Earshot scripts. Works with Windows PowerShell 5.1 and PowerShell 7. ASCII only on purpose.
$ErrorActionPreference = 'Stop'
$InstallDir = if ($env:EARSHOT_INSTALL_DIR) { $env:EARSHOT_INSTALL_DIR } else { Join-Path $env:LOCALAPPDATA 'Earshot' }
$AppDir = Join-Path $InstallDir 'app'
$DataDir = Join-Path $InstallDir 'data'
$LogFile = Join-Path $InstallDir 'earshot.log'
$PidFile = Join-Path $InstallDir 'earshot.pid'
$FfmpegFile = Join-Path $InstallDir 'ffmpeg-folder.txt'
$Python = Join-Path $InstallDir 'venv\Scripts\python.exe'
$Port = if ($env:EARSHOT_PORT) { [int]$env:EARSHOT_PORT } else { 8765 }
$Url = "http://127.0.0.1:$Port"

function Use-EarshotEnvironment {
    $env:EARSHOT_DATA_DIR = $DataDir
    $env:PYTHONUTF8 = '1'
    if (Test-Path -LiteralPath $FfmpegFile) {
        $d = (Get-Content -LiteralPath $FfmpegFile -TotalCount 1).Trim()
        if ($d -and (Test-Path -LiteralPath $d)) { $env:PATH = "$d;$env:PATH" }
    }
}

function Test-Earshot {
    try { return (Invoke-RestMethod -Uri "$Url/api/health" -TimeoutSec 2).ok -eq $true } catch { return $false }
}

function Invoke-EarshotCli {
    Use-EarshotEnvironment
    Push-Location (Join-Path $AppDir 'backend')
    try { & $Python -m app.cli @args; if ($LASTEXITCODE -ne 0) { throw "The command did not finish. See the message above." } }
    finally { Pop-Location }
}

function Start-EarshotServer {
    if (Test-Earshot) { return }
    if (-not (Test-Path -LiteralPath $Python)) { throw "Earshot is not installed in $InstallDir. Run 'Install Earshot.bat' first." }
    Use-EarshotEnvironment
    $p = Start-Process -FilePath $Python -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$Port" `
        -WorkingDirectory (Join-Path $AppDir 'backend') -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $LogFile -RedirectStandardError "$LogFile.err"
    Set-Content -LiteralPath $PidFile -Value $p.Id
    for ($i = 0; $i -lt 60; $i++) {
        if (Test-Earshot) { return }
        if ($p.HasExited) { break }
        Start-Sleep -Milliseconds 500
    }
    Get-Content -LiteralPath "$LogFile.err" -Tail 15 -ErrorAction SilentlyContinue | Write-Host
    throw "Earshot did not start. If another program uses port $Port, set EARSHOT_PORT to a different number. Log: $LogFile.err"
}

function Stop-EarshotServer {
    if (Test-Path -LiteralPath $PidFile) {
        $id = [int](Get-Content -LiteralPath $PidFile -TotalCount 1)
        $p = Get-Process -Id $id -ErrorAction SilentlyContinue
        # Windows reuses process numbers, so make sure this one is still Python before stopping it.
        if ($p -and $p.ProcessName -like 'python*') { & taskkill.exe /PID $id /T /F | Out-Null }
        Remove-Item -LiteralPath $PidFile -Force
    }
    for ($i = 0; $i -lt 20 -and (Test-Earshot); $i++) { Start-Sleep -Milliseconds 250 }
    if (Test-Earshot) { throw "Earshot is still running, but it was not started by these scripts. Close it in Task Manager." }
}
