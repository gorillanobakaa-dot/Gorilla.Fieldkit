<#
.SYNOPSIS
    Run every module's read-only check and SAVE the whole thing to a file.

.DESCRIPTION
    Changes nothing. It exists because console output vanishes when the window
    closes, and copying it out of a console is genuinely awkward - conhost only
    honours Ctrl+Shift+C while a selection exists, and any stray click clears
    the selection.

    So instead of fighting the terminal: this writes a timestamped transcript
    to logs\, prints the path, and you open the file.

    It also closes a real gap. When the MODERATE services profile was applied
    on 2026-08-27 at 16:15, nothing recorded what it printed. Reconstructing
    whether it had exited 5 meant reading the source to work out which branch
    it must have taken. A tool that cannot show you what it did last time is
    missing something.

.PARAMETER Open
    Open the finished report in Notepad.

.PARAMETER Quiet
    Write the file without echoing every line to the screen.

.NOTES
    Read-only. Writes exactly one thing: a log file under logs\.
    Exit codes: 0 written   5 the report could not be written
#>
[CmdletBinding()]
param(
    [switch]$Open,
    [switch]$Quiet
)

$ErrorActionPreference = 'Continue'

$here = $PSScriptRoot
$root = Split-Path $here -Parent
$logs = Join-Path $root 'logs'

if (-not (Test-Path $logs)) {
    try { New-Item -ItemType Directory -Path $logs -Force -ErrorAction Stop | Out-Null }
    catch {
        Write-Host "  Could not create the logs folder: $($_.Exception.Message)"
        exit 5
    }
}

$stamp = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'
$path  = Join-Path $logs ("state_{0}.txt" -f $stamp)

# The checks, in module order. Each runs in its own process, exactly as the
# control panel runs them, so nothing one module defines can affect another.
$checks = @(
    @{ Name = '01 visual effects';    Script = 'modules\01-visual-effects\Test-VisualEffects.ps1' }
    @{ Name = '02 update sharing';    Script = 'modules\02-update-distribution\Test-UpdateDistribution.ps1' }
    @{ Name = '03 copilot';           Script = 'modules\03-copilot\Test-Copilot.ps1' }
    @{ Name = '04 suggestions/ads';   Script = 'modules\04-recommendations\Test-Recommendations.ps1' }
    @{ Name = '05 xbox services';     Script = 'modules\05-xbox-services\Test-XboxServices.ps1' }
    @{ Name = '06 services profiles'; Script = 'modules\06-services\Test-Services.ps1' }
    @{ Name = '07 update deferral';   Script = 'modules\07-update-deferral\Test-UpdateDeferral.ps1' }
    @{ Name = '08 app de-bloat';      Script = 'modules\08-app-debloat\Test-Apps.ps1' }
    @{ Name = 'alt-tab (no keypress)'; Script = 'READ-ONLY-diagnostics\Test-AltTab.ps1'; Args = @('-NoPress') }
)

try { Start-Transcript -Path $path -Force -ErrorAction Stop | Out-Null }
catch {
    Write-Host "  Could not start the transcript: $($_.Exception.Message)"
    exit 5
}

$failed = 0
try {
    Write-Host ""
    Write-Host "  ======================================================================"
    Write-Host "   STATE REPORT"
    Write-Host ("   taken     : {0}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'))
    Write-Host ("   machine   : {0}" -f $env:COMPUTERNAME)
    Write-Host ("   edition   : {0}" -f (Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue).Caption)
    Write-Host ("   build     : {0} ({1})" -f [Environment]::OSVersion.Version,
                    (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -ErrorAction SilentlyContinue).DisplayVersion)
    Write-Host ("   elevated  : {0}" -f (New-Object Security.Principal.WindowsPrincipal(
                    [Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole(
                    [Security.Principal.WindowsBuiltInRole]::Administrator))
    Write-Host "  ======================================================================"
    Write-Host ""
    Write-Host "   Every check below is read-only. Nothing in this run changed anything."
    Write-Host ""

    foreach ($c in $checks) {
        $full = Join-Path $root $c.Script
        Write-Host ""
        Write-Host "  ######################################################################"
        Write-Host ("  #  {0}" -f $c.Name)
        Write-Host "  ######################################################################"
        if (-not (Test-Path $full)) {
            Write-Host ("     SKIPPED - not found: {0}" -f $c.Script)
            $failed++
            continue
        }
        $argv = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $full)
        if ($c.Args) { $argv += $c.Args }
        & powershell.exe @argv 2>&1 | ForEach-Object { Write-Host $_ }
        if ($LASTEXITCODE -ne 0) {
            Write-Host ("     [this check exited {0}]" -f $LASTEXITCODE)
        }
    }

    Write-Host ""
    Write-Host "  ======================================================================"
    Write-Host "   END OF REPORT - nothing above changed anything on this machine."
    Write-Host "  ======================================================================"
}
finally {
    try { Stop-Transcript -ErrorAction SilentlyContinue | Out-Null } catch { }
}

Write-Host ""
Write-Host "  ----------------------------------------------------------------------"
if (Test-Path $path) {
    $kb = [math]::Round((Get-Item $path).Length / 1KB, 1)
    Write-Host "   Saved. The whole report is in this file:"
    Write-Host ""
    Write-Host ("     {0}" -f $path)
    Write-Host ""
    Write-Host ("   {0} KB. Open it, Ctrl+A, Ctrl+C - no fighting the console." -f $kb)
    if ($Open) { Start-Process notepad.exe $path }
}
else {
    Write-Host "   The report file was not written."
    exit 5
}
Write-Host ""
exit 0
