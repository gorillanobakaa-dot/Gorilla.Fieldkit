<#
.SYNOPSIS
    Read-only. Answers "is this machine an update distribution node, and what
    does the update stack cost/expose?" - the surface a resting snapshot hides.

.DESCRIPTION
    A trigger-start service consuming nothing at rest is not benign: the
    question is what it does once ACTIVATED. Delivery Optimization is the
    sharpest example - by default (DODownloadMode = 1/LAN, and 3 = Internet)
    Windows uploads update content to OTHER machines using YOUR bandwidth.
    This probe reports:
      1. Effective DODownloadMode (policy vs default) + decoded meaning
      2. Delivery Optimization peer transfer stats (bytes you've SENT to peers)
      3. The update/distribution service cluster (DoSvc, BITS, UsoSvc,
         WaaSMedicSvc, wuauserv, uhssvc) with account + state
      4. Metered-connection / pause / active-hours posture
    Grounded in win32/.../delivery_optimization/downloadmode.md and
    windows-itpro-docs/deployment/do/waas-delivery-optimization-reference.md.
#>

$ErrorActionPreference = 'SilentlyContinue'

function DecodeMode($m) {
    switch ([string]$m) {
        '0'   { 'CdnOnly - NO peering, Microsoft CDN only  (HARDENED TARGET)' }
        '1'   { 'LAN - uploads to peers on your local network  (Windows DEFAULT)' }
        '2'   { 'Group - uploads across subnets in your group' }
        '3'   { 'Internet - uploads to STRANGERS on the internet  (WORST)' }
        '99'  { 'Simple - no cloud, no peering (offline)' }
        '100' { 'Bypass - use BITS instead' }
        default { "unset (Windows uses default = 1/LAN)" }
    }
}

Write-Host "=== 1. Delivery Optimization download mode ==="
$polMode = (Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization' -Name 'DODownloadMode' -EA SilentlyContinue).DODownloadMode
$cfgMode = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\DeliveryOptimization\Config' -Name 'DODownloadMode' -EA SilentlyContinue).DODownloadMode
$effective = if ($null -ne $polMode) { $polMode } elseif ($null -ne $cfgMode) { $cfgMode } else { $null }
Write-Host ("  policy   DODownloadMode : {0}" -f $(if ($null -eq $polMode) {'<unset>'} else {$polMode}))
Write-Host ("  config   DODownloadMode : {0}" -f $(if ($null -eq $cfgMode) {'<unset>'} else {$cfgMode}))
Write-Host ("  EFFECTIVE               : {0}  ->  {1}" -f $(if ($null -eq $effective){'default'}else{$effective}), (DecodeMode $effective))
try {
    $doc = Get-DOConfig -Verbose:$false
    if ($doc) { Write-Host ("  Get-DOConfig DownloadMode: {0}" -f $doc.DownloadMode) }
} catch {}

Write-Host "`n=== 2. Have you already been seeding to peers? ==="
try {
    $st = Get-DeliveryOptimizationStatus -EA Stop | Where-Object { $_.BytesFromPeers -gt 0 -or $_.BytesToPeers -gt 0 -or $_.TotalBytesDownloaded -gt 0 }
    if ($st) {
        $st | ForEach-Object {
            Write-Host ("  file {0}: down {1:N1} MB (peers {2:N1} MB)  UP-TO-PEERS {3:N1} MB" -f `
                $_.FileId.Substring(0,[Math]::Min(8,$_.FileId.Length)), ($_.TotalBytesDownloaded/1MB), ($_.BytesFromPeers/1MB), ($_.BytesToPeers/1MB))
        }
    } else { Write-Host "  no active DO transfers in the current cache window" }
    $perf = Get-DeliveryOptimizationPerfSnap -EA SilentlyContinue
    if ($perf) {
        Write-Host ("  lifetime this period: uploaded to peers = {0:N1} MB, downloaded from peers = {1:N1} MB" -f `
            ($perf.UploadBytesToPeers/1MB), ($perf.DownloadBytesFromPeers/1MB))
    }
} catch { Write-Host "  (Get-DeliveryOptimizationStatus needs the DoSvc up / may need elevation)" }

Write-Host "`n=== 3. Update / distribution service cluster ==="
$cluster = @(
    @{N='DoSvc';         D='Delivery Optimization (the P2P up/downloader)'},
    @{N='BITS';          D='Background Intelligent Transfer (bulk download, abusable for exfil)'},
    @{N='wuauserv';      D='Windows Update'},
    @{N='UsoSvc';        D='Update Orchestrator (schedules, wakes the machine)'},
    @{N='WaaSMedicSvc';  D='Update Medic - REVERTS your update tweaks'},
    @{N='uhssvc';        D='Update Health / MS update health tools'},
    @{N='MicrosoftEdgeUpdate'; D='Edge auto-updater'}
)
"{0,-22} {1,-9} {2,-11} {3}" -f 'SERVICE','STATE','START','ACCOUNT' | Write-Host
('-'*90) | Write-Host
foreach ($c in $cluster) {
    $w = Get-CimInstance Win32_Service -Filter "Name='$($c.N)'" -EA SilentlyContinue
    if ($w) { "{0,-22} {1,-9} {2,-11} {3}" -f $c.N, $w.State, $w.StartMode, $w.StartName | Write-Host }
    else    { "{0,-22} absent" -f $c.N | Write-Host }
}

Write-Host "`n=== 4. Update posture (deferral / metered / pause) ==="
$au = 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings'
foreach ($v in 'DeferFeatureUpdatesPeriodInDays','DeferQualityUpdatesPeriodInDays','PauseFeatureUpdatesStartTime','PauseQualityUpdatesStartTime','ActiveHoursStart','ActiveHoursEnd') {
    $val = (Get-ItemProperty $au -Name $v -EA SilentlyContinue).$v
    Write-Host ("  {0,-34} {1}" -f $v, $(if ($null -eq $val){'<unset>'}else{$val}))
}
$doPol = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization'
foreach ($v in 'DOMaxUploadBandwidth','DOPercentageMaxBackgroundBandwidth','DOMaxBackgroundDownloadBandwidth') {
    $val = (Get-ItemProperty $doPol -Name $v -EA SilentlyContinue).$v
    Write-Host ("  {0,-34} {1}" -f $v, $(if ($null -eq $val){'<unset>'}else{$val}))
}

Write-Host "`nSummary: if EFFECTIVE mode is 1/2/3 you are (or can be) an upload node."
Write-Host "Hardened target = 0 (CdnOnly): full Microsoft-CDN downloads, zero peer uploads."
