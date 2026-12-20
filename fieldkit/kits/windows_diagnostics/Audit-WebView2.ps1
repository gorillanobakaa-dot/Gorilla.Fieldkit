<#
.SYNOPSIS
    Maps every live WebView2 process to the app that spawned it. Read-only.

.DESCRIPTION
    "19 msedgewebview2 processes" is useless until you know WHO owns them.
    Each WebView2 child carries its host's identity in its command line
    (--user-data-dir=...\<HostApp>\EBWebView\...) and its parent PID. This
    script walks all msedgewebview2 processes, resolves both, and prints a
    per-host tally of instance count + RAM so you can decide which HOST APPS
    to remove or stop autostarting. It changes nothing.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Audit-WebView2.ps1
#>

$ErrorActionPreference = 'SilentlyContinue'

$wv = Get-CimInstance Win32_Process -Filter "Name = 'msedgewebview2.exe'"
if (-not $wv) { Write-Host "No WebView2 processes running."; return }

$all = Get-CimInstance Win32_Process | Group-Object ProcessId -AsHashTable -AsString

$rows = foreach ($p in $wv) {
    # host identity from --user-data-dir path (most reliable)
    $hostApp = $null
    if ($p.CommandLine -match '--user-data-dir=([^\s"]+|"[^"]+")') {
        $udd = $Matches[1].Trim('"')
        # typical: ...\AppData\Local\<Vendor>\<App>\EBWebView or ...\Packages\<PkgFamily>\...
        if ($udd -match '\\Packages\\([^\\]+)\\') { $hostApp = $Matches[1] }
        elseif ($udd -match '\\AppData\\Local\\(.+?)\\EBWebView') { $hostApp = $Matches[1] }
        else { $hostApp = Split-Path $udd -Leaf }
    }
    # fall back to parent process name
    $parent = $all["$($p.ParentProcessId)"]
    $parentName = if ($parent) { $parent.Name } else { "<gone:$($p.ParentProcessId)>" }
    if (-not $hostApp) { $hostApp = $parentName }

    $proc = Get-Process -Id $p.ProcessId -ErrorAction SilentlyContinue
    [pscustomobject]@{
        HostApp  = $hostApp
        Parent   = $parentName
        PID      = $p.ProcessId
        Type     = if ($p.CommandLine -match '--type=(\w+)') { $Matches[1] } else { 'browser' }
        RAM_MB   = if ($proc) { [math]::Round($proc.WorkingSet64/1MB,0) } else { 0 }
    }
}

Write-Host "`n=== WebView2 processes by host app ===`n"
$rows | Group-Object HostApp | Sort-Object { ($_.Group | Measure-Object RAM_MB -Sum).Sum } -Descending |
    ForEach-Object {
        $sum = ($_.Group | Measure-Object RAM_MB -Sum).Sum
        Write-Host ("{0,6:N0} MB  {1,2} proc  {2}" -f $sum, $_.Count, $_.Name)
    }

Write-Host "`n=== detail ===`n"
$rows | Sort-Object HostApp, RAM_MB -Descending | Format-Table HostApp, Parent, PID, Type, RAM_MB -AutoSize

$total = ($rows | Measure-Object RAM_MB -Sum).Sum
Write-Host ("TOTAL: {0} processes, {1:N0} MB" -f $rows.Count, $total)
Write-Host "`nTo act on a host app: remove/disable THAT APP (see README.md)."
Write-Host "Removing the WebView2 runtime itself breaks every host app - don't."
