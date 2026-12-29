<#
Installs or updates Earshot for the current Windows user. No administrator rights are needed for Earshot itself.
  -AudioFolder   folder with your PDF and audiobook files (asked for when left out)
  -PythonExe     use this python.exe instead of searching
  -FfmpegDir     folder that contains ffmpeg.exe and ffprobe.exe, instead of searching
  -Unattended    never ask; fail when something is missing
  -NoShortcuts   do not create Start menu and desktop shortcuts
Your data folder is never overwritten: updating keeps your progress.
#>
param([string]$AudioFolder, [string]$PythonExe, [string]$FfmpegDir, [switch]$Unattended, [switch]$NoShortcuts)
trap { Write-Host ''; Write-Host "Not finished: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
. (Join-Path $PSScriptRoot 'common.ps1')
$Source = Split-Path -Parent $PSScriptRoot

function Step($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }
function Confirm-Step($q) { if ($Unattended) { return $false }; return (Read-Host "$q [Y/n]") -notmatch '^\s*[nN]' }
function Update-Path {
    $env:PATH = (@([Environment]::GetEnvironmentVariable('PATH', 'Machine'), [Environment]::GetEnvironmentVariable('PATH', 'User'),
        (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links'), $env:PATH) | Where-Object { $_ }) -join ';'
}
function Test-Python($exe) {
    # 64-bit Python 3.12 to 3.14: every pinned package has a ready-made Windows build for these.
    try { $r = & $exe -c "import sys,struct;print(sys.version_info[0]*100+sys.version_info[1], struct.calcsize('P')*8, sys.executable, sep='|')" 2>$null } catch { return $null }
    if ($LASTEXITCODE -ne 0 -or -not $r) { return $null }
    $a = "$r".Trim().Split('|')
    if ([int]$a[0] -ge 312 -and [int]$a[0] -le 314 -and $a[1] -eq '64') { return $a[2] }
    return $null
}
function Find-Python {
    if ($PythonExe) { return Test-Python $PythonExe }
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        foreach ($v in '3.13', '3.12', '3.14') {
            try { $e = & py.exe "-$v" -c "import sys;print(sys.executable)" 2>$null } catch { $e = $null }
            if ($e -and ($ok = Test-Python "$e".Trim())) { return $ok }
        }
    }
    foreach ($n in 'python.exe', 'python3.exe') {
        foreach ($c in @(Get-Command $n -All -ErrorAction SilentlyContinue)) {
            # The WindowsApps entry is only a link to the Store, not Python.
            if ($c.Source -notlike '*\WindowsApps\*' -and ($ok = Test-Python $c.Source)) { return $ok }
        }
    }
    foreach ($v in '313', '312', '314') {
        $e = Join-Path $env:LOCALAPPDATA "Programs\Python\Python$v\python.exe"
        if ((Test-Path -LiteralPath $e) -and ($ok = Test-Python $e)) { return $ok }
    }
    return $null
}
function Find-Ffmpeg {
    if ($FfmpegDir) { if ((Test-Path (Join-Path $FfmpegDir 'ffmpeg.exe')) -and (Test-Path (Join-Path $FfmpegDir 'ffprobe.exe'))) { return (Resolve-Path -LiteralPath $FfmpegDir).Path } else { return $null } }
    $a = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($a) { $d = Split-Path -Parent $a.Source; if (Test-Path (Join-Path $d 'ffprobe.exe')) { return $d } }
    $k = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
    $f = Get-ChildItem -Path $k -Filter ffprobe.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($f) { return $f.DirectoryName }
    return $null
}
function Install-WithWinget($id, $name) {
    if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) { return }
    if (-not (Confirm-Step "$name is needed and was not found. Install it now with the Windows package manager?")) { return }
    & winget.exe install --id $id --exact --source winget --accept-package-agreements --accept-source-agreements
    Update-Path
}

Step 'Checking this computer'
if (-not [Environment]::Is64BitOperatingSystem) { throw 'Earshot needs a 64-bit version of Windows.' }
foreach ($f in 'backend\app\main.py', 'backend\requirements.txt', 'frontend\dist\index.html') {
    if (-not (Test-Path -LiteralPath (Join-Path $Source $f))) { throw "The package is incomplete: $f is missing. Extract the whole ZIP file first, then run the installer from the extracted folder." }
}
$py = Find-Python
if (-not $py) { Install-WithWinget 'Python.Python.3.13' 'Python 3.13'; $py = Find-Python }
if (-not $py) { throw 'Python 3.12, 3.13 or 3.14 (64-bit) was not found. Install Python 3.13 from https://www.python.org/downloads/windows/ and run this installer again.' }
Write-Host "Python: $py"
$ff = Find-Ffmpeg
if (-not $ff) { Install-WithWinget 'Gyan.FFmpeg' 'FFmpeg'; $ff = Find-Ffmpeg }
if (-not $ff) { throw 'FFmpeg was not found. Install it with "winget install Gyan.FFmpeg", or see docs\WINDOWS.md, then run this installer again.' }
Write-Host "FFmpeg: $ff"

Step "Copying Earshot to $InstallDir"
New-Item -ItemType Directory -Force -Path $InstallDir, $DataDir | Out-Null
Stop-EarshotServer
$new = Join-Path $InstallDir 'app.new'
if (Test-Path -LiteralPath $new) { Remove-Item -LiteralPath $new -Recurse -Force }
New-Item -ItemType Directory -Force -Path $new, (Join-Path $new 'frontend') | Out-Null
Copy-Item -Path (Join-Path $Source 'backend') -Destination $new -Recurse
Copy-Item -Path (Join-Path $Source 'frontend\dist') -Destination (Join-Path $new 'frontend') -Recurse
Copy-Item -Path (Join-Path $Source 'windows') -Destination $new -Recurse
Copy-Item -Path (Join-Path $Source 'docs') -Destination $new -Recurse
if (Test-Path -LiteralPath $AppDir) { Remove-Item -LiteralPath $AppDir -Recurse -Force }
Move-Item -LiteralPath $new -Destination $AppDir
Set-Content -LiteralPath $FfmpegFile -Value $ff -Encoding UTF8

$db = Join-Path $DataDir 'earshot.db'
$shipped = Join-Path $Source 'data\earshot.db'
if (Test-Path -LiteralPath $db) { Write-Host 'Existing data found. It is kept as it is.' }
elseif (Test-Path -LiteralPath $shipped) {
    Copy-Item -Path (Join-Path $Source 'data\*') -Destination $DataDir -Recurse -Force
    Write-Host 'The processed book was copied.'
}

Step 'Installing Python packages (a few minutes the first time)'
$venv = Join-Path $InstallDir 'venv'
if (-not (Test-Path -LiteralPath $Python) -or -not (Test-Python $Python)) {
    if (Test-Path -LiteralPath $venv) { Remove-Item -LiteralPath $venv -Recurse -Force }
    & $py -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Python could not create its environment.' }
}
& $Python -m pip install --disable-pip-version-check --no-warn-script-location --quiet -r (Join-Path $AppDir 'backend\requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'The packages could not be installed. Check the internet connection and run the installer again.' }

Step 'Checking the database'
Invoke-EarshotCli backup
if (Test-Path -LiteralPath $db) { Invoke-EarshotCli check }

Step 'Finding your PDF and audiobook files'
if (-not $AudioFolder -and -not $Unattended) { $AudioFolder = Read-Host 'Folder with your PDF and audiobook files (drag it here, or press Enter to do this later)' }
$AudioFolder = "$AudioFolder".Trim().Trim('"')
if ($AudioFolder) {
    try { Invoke-EarshotCli relink $AudioFolder } catch { Write-Warning "Some files were not found. Run 'Find my audiobook files.bat' again with the right folder. $_" }
} else { Write-Host "Skipped. Run 'Find my audiobook files.bat' before you practise." }

Step 'Starting Earshot once to test it'
Start-EarshotServer
$page = (Invoke-WebRequest -Uri "$Url/" -UseBasicParsing).StatusCode
$books = @(Invoke-RestMethod -Uri "$Url/api/books" | ForEach-Object { $_ })
$sys = Invoke-RestMethod -Uri "$Url/api/system"
Write-Host "Page answers with $page. Books: $($books.Count). FFmpeg usable: $($sys.ffmpeg). Source files missing: $(@($sys.missing).Count)."

if (-not $NoShortcuts) {
    $sh = New-Object -ComObject WScript.Shell
    foreach ($d in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
        $l = $sh.CreateShortcut((Join-Path $d 'Earshot.lnk'))
        $l.TargetPath = 'powershell.exe'
        $l.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $AppDir 'windows\start.ps1')`""
        $l.WorkingDirectory = $InstallDir
        $l.Save()
    }
}
Write-Host ""
Write-Host "Earshot is installed. Address: $Url" -ForegroundColor Green
if (-not $Unattended) { Start-Process $Url }
