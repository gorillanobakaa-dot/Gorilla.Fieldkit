<#
.SYNOPSIS
    Read-only sweep for leftover/stacked installs on C: - Windows.old-class
    upgrade debris, stacked Edge/EdgeCore/Defender versions, installer temp.

.DESCRIPTION
    Checks, with sizes:
      - classic upgrade leftovers: C:\Windows.old, $Windows.~BT/~WS,
        $WinREAgent, ESD, Windows10Upgrade, $GetCurrent
      - root-level *.old / *.bak items
      - Windows Update download cache
      - Defender platform folder (old engine versions linger beside current)
      - Edge / EdgeCore / EdgeUpdate / EdgeWebView stacked version folders
      - Copilot's Edge-style Program Files install (feeds copilot-excision)
      - user temp size
    Changes nothing. Some sizes read low without elevation; it says so.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Scan-StaleInstalls.ps1
#>

$ErrorActionPreference = 'SilentlyContinue'
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
           ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) { Write-Host "(not elevated - sizes inside protected folders may read low)`n" }

function SizeMB($path) {
    if (-not (Test-Path $path)) { return $null }
    [math]::Round(((Get-ChildItem $path -Recurse -Force -ErrorAction SilentlyContinue |
        Measure-Object Length -Sum).Sum) / 1MB, 1)
}

Write-Host "=== classic upgrade leftovers ==="
foreach ($t in 'C:\Windows.old','C:\$Windows.~BT','C:\$Windows.~WS','C:\$WinREAgent',
               'C:\ESD','C:\Windows10Upgrade','C:\$GetCurrent',
               'C:\Windows\SoftwareDistribution\Download') {
    $s = SizeMB $t
    if ($null -eq $s) { Write-Host ("  absent      {0}" -f $t) }
    else { Write-Host ("  {0,9:N1} MB {1}" -f $s, $t) }
}

Write-Host "`n=== root-level *.old / *.bak ==="
$old = Get-ChildItem 'C:\' -Force | Where-Object Name -match '\.(old|bak)$'
if ($old) { $old | ForEach-Object { Write-Host "  $($_.FullName)" } } else { Write-Host "  none" }

Write-Host "`n=== Defender platform versions (current = highest; older are stale) ==="
Get-ChildItem 'C:\ProgramData\Microsoft\Windows Defender\Platform' -Directory |
    Sort-Object Name | ForEach-Object {
        Write-Host ("  {0,7:N0} MB  {1}" -f (SizeMB $_.FullName), $_.Name)
    }

Write-Host "`n=== Edge-family stacked versions ==="
foreach ($p in 'C:\Program Files (x86)\Microsoft\Edge\Application',
               'C:\Program Files (x86)\Microsoft\EdgeCore',
               'C:\Program Files (x86)\Microsoft\EdgeUpdate',
               'C:\Program Files (x86)\Microsoft\EdgeWebView\Application',
               'C:\Program Files (x86)\Microsoft\Copilot\Application') {
    if (-not (Test-Path $p)) { continue }
    Write-Host ("  {0,7:N0} MB  {1}" -f (SizeMB $p), $p)
    Get-ChildItem $p -Directory | Where-Object Name -match '^\d' |
        ForEach-Object { Write-Host ("             v {0}" -f $_.Name) }
}

Write-Host "`n=== is anything actually running from EdgeCore? ==="
$ec = Get-Process | Where-Object { $_.Path -like '*EdgeCore*' }
if ($ec) { $ec | ForEach-Object { Write-Host "  $($_.Name) ($($_.Id))  $($_.Path)" } }
else { Write-Host "  nothing - EdgeCore is idle weight right now" }

Write-Host "`n=== user temp ==="
Write-Host ("  {0,7:N0} MB  {1}" -f (SizeMB $env:TEMP), $env:TEMP)

Write-Host "`n=== disk ==="
$d = Get-PSDrive C
Write-Host ("  free {0:N1} GB / used {1:N1} GB" -f ($d.Free/1GB), ($d.Used/1GB))

Write-Host @"

NOTES
- Stacked Edge/EdgeUpdate versions: the updater keeps one previous version for
  rollback and cleans it on its own schedule. Manual deletion inside these
  folders is NOT recommended (breaks updater bookkeeping) - not worth it
  unless disk-starved.
- Old Defender platform versions are removed by the platform on its own cycle.
- EdgeCore v152.x matches the Copilot install: run the copilot-excision kit
  first, then re-run this scan - Copilot's uninstaller should take its
  EdgeCore payload with it; whatever remains is a candidate for review.
- WinSxS component-store cleanup is a separate, supported operation:
    Dism /Online /Cleanup-Image /AnalyzeComponentStore   (read-only, elevated)
    Dism /Online /Cleanup-Image /StartComponentCleanup   (cleanup, elevated)
"@
