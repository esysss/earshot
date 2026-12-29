param([switch]$NoBrowser)
. (Join-Path $PSScriptRoot 'common.ps1')
try { Start-EarshotServer }
catch {
    # The shortcut runs without a window, so the message needs its own.
    try { Add-Type -AssemblyName System.Windows.Forms; [void][System.Windows.Forms.MessageBox]::Show("$_", 'Earshot') } catch { }
    throw
}
if (-not $NoBrowser) { Start-Process $Url }
