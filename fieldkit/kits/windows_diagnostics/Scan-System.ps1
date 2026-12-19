<#
.SYNOPSIS
    Read-only health + attack-surface scan of this Windows machine.

.DESCRIPTION
    Takes a full, non-destructive snapshot: services, processes, WebView2
    sprawl, Copilot footprint, Windows Defender load and configuration,
    startup items, and telemetry scheduled tasks. Writes a human-readable
    report and a machine-readable JSON snapshot to .\output\ so later runs
    (and other tooling) can diff against it.

    NOTHING here changes system state. Safe to run any time, elevated or not.
    A few sections (Defender preferences, some service ACLs) return more
    detail when run elevated; the script says so rather than failing.

.NOTES
    Part of Windows.11.tweaks.optimisation. Run this FIRST, before any
    change script, and AGAIN after, to measure the effect.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Scan-System.ps1
#>

[CmdletBinding()]
param(
    [string]$OutDir
)

$ErrorActionPreference = 'Continue'
$ProgressPreference    = 'SilentlyContinue'

# $PSScriptRoot is not usable in param() defaults under Windows PowerShell 5.1
if (-not $OutDir) {
    $scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
    $OutDir = Join-Path $scriptDir 'output'
}

if (-not (Test-Path $OutDir)) { New-Item -ItemType Directory -Path $OutDir -Force | Out-Null }
$stamp   = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'
$txtPath = Join-Path $OutDir "scan_$stamp.txt"
$jsonPath= Join-Path $OutDir "scan_$stamp.json"

$snap = [ordered]@{}
$lines = New-Object System.Collections.Generic.List[string]
function W([string]$s='') { $lines.Add($s); Write-Host $s }
function Section($t) { W ''; W ('=' * 74); W $t; W ('=' * 74) }

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
           ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

# ------------------------------------------------------------------ system
Section 'SYSTEM'
$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
$cpu = (Get-CimInstance Win32_Processor | Select-Object -First 1).Name
W ("Host          : {0}" -f $env:COMPUTERNAME)
W ("OS            : {0} build {1}" -f $os.Caption, $os.BuildNumber)
W ("CPU           : {0}" -f $cpu)
W ("RAM           : {0:N1} GB total, {1:N1} GB free" -f ($os.TotalVisibleMemorySize/1MB), ($os.FreePhysicalMemory/1MB))
W ("Last boot     : {0}" -f $os.LastBootUpTime)
W ("Elevated scan : {0}" -f $(if ($isAdmin) {'yes'} else {'NO - some fields limited'}))
$snap.system = [ordered]@{
    host=$env:COMPUTERNAME; os=$os.Caption; build=$os.BuildNumber; cpu=$cpu
    ram_gb=[math]::Round($os.TotalVisibleMemorySize/1MB,1)
    ram_free_gb=[math]::Round($os.FreePhysicalMemory/1MB,1)
    last_boot=$os.LastBootUpTime.ToString('s'); elevated=$isAdmin; scanned=$stamp
}

# ---------------------------------------------------------------- services
Section 'SERVICES'
$svc = Get-CimInstance Win32_Service
$byState = $svc | Group-Object State    | Sort-Object Count -Descending
$byStart = $svc | Group-Object StartMode| Sort-Object Count -Descending
W ("Total services : {0}" -f $svc.Count)
W "By state:";      $byState | ForEach-Object { W ("  {0,-12} {1}" -f $_.Name, $_.Count) }
W "By start mode:"; $byStart | ForEach-Object { W ("  {0,-12} {1}" -f $_.Name, $_.Count) }
$autoRunning = $svc | Where-Object { $_.StartMode -eq 'Auto' -and $_.State -eq 'Running' }
W ("Auto + Running : {0}" -f $autoRunning.Count)
W ''
W "Auto-start services running under a NON-system account (review these):"
$autoRunning | Where-Object { $_.StartName -and $_.StartName -notmatch 'LocalSystem|LocalService|NetworkService|NT AUTHORITY|NT SERVICE' } |
    Sort-Object Name | ForEach-Object { W ("  {0,-40} {1}" -f $_.Name, $_.StartName) }
W ''
W "Non-Microsoft / third-party services (path not under C:\Windows):"
$thirdParty = $svc | Where-Object { $_.PathName -and $_.PathName -notmatch 'C:\\Windows' } | Sort-Object Name
$thirdParty | ForEach-Object {
    $p = ($_.PathName -replace '^"([^"]+)".*','$1') -replace '\s+/.*$',''
    W ("  {0,-14} {1,-38} {2}" -f $_.State, $_.Name, $p)
}
$snap.services = [ordered]@{
    total=$svc.Count
    by_state=@{}; by_start=@{}
    auto_running=$autoRunning.Count
    third_party=@($thirdParty | ForEach-Object { @{name=$_.Name; state=$_.State; start=$_.StartMode; path=$_.PathName; account=$_.StartName} })
    all=@($svc | ForEach-Object { @{name=$_.Name; display=$_.DisplayName; state=$_.State; start=$_.StartMode; account=$_.StartName; pid=$_.ProcessId} })
}
$byState | ForEach-Object { $snap.services.by_state[$_.Name] = $_.Count }
$byStart | ForEach-Object { $snap.services.by_start[$_.Name] = $_.Count }

# --------------------------------------------------------------- processes
Section 'PROCESSES'
$procs = Get-Process
W ("Total processes: {0}" -f $procs.Count)
$wv = $procs | Where-Object { $_.ProcessName -match 'msedgewebview2|WebView' }
W ("WebView2 processes (msedgewebview2): {0}, total {1:N0} MB" -f $wv.Count, (($wv | Measure-Object WorkingSet64 -Sum).Sum/1MB))
$copilotProc = $procs | Where-Object { $_.ProcessName -match 'copilot|Cortana|Windows.?AI' }
W ("Copilot/Cortana/AI processes: {0}" -f $copilotProc.Count)
W ''
W "Top 15 by memory (working set):"
$procs | Sort-Object WorkingSet64 -Descending | Select-Object -First 15 | ForEach-Object {
    W ("  {0,10:N0} MB  {1}" -f ($_.WorkingSet64/1MB), $_.ProcessName)
}
# group webview parents to see what is spawning them
$wvGroups = $wv | Group-Object ProcessName
$snap.processes = [ordered]@{
    total=$procs.Count
    webview2_count=$wv.Count
    webview2_mb=[math]::Round((($wv | Measure-Object WorkingSet64 -Sum).Sum/1MB),0)
    copilot_count=$copilotProc.Count
    top_mem=@($procs | Sort-Object WorkingSet64 -Descending | Select-Object -First 15 |
        ForEach-Object { @{name=$_.ProcessName; mb=[math]::Round($_.WorkingSet64/1MB,0); id=$_.Id} })
}

# ----------------------------------------------------------------- appx
Section 'APPX PACKAGES (Copilot / Edge / WebView / telemetry-adjacent)'
$pat = 'Copilot|Cortana|BingSearch|BingWeather|BingNews|WebExperience|Feedback|GetHelp|WindowsAI|Recall|edge|Xbox|Clipchamp|PowerAutomate'
$appx = Get-AppxPackage -ErrorAction SilentlyContinue | Where-Object { $_.Name -match $pat } | Sort-Object Name
if ($appx) { $appx | ForEach-Object { W ("  {0,-55} {1}" -f $_.Name, $_.Version) } }
else { W "  (none matched, or Appx module unavailable in this shell)" }
# provisioned (per-machine, needs elevation to enumerate fully)
$prov = @()
try { $prov = Get-AppxProvisionedPackage -Online -ErrorAction Stop | Where-Object { $_.DisplayName -match $pat } } catch { W "  [provisioned packages need an elevated run]" }
$snap.appx = [ordered]@{
    installed=@($appx | ForEach-Object { @{name=$_.Name; version=$_.Version.ToString(); full=$_.PackageFullName} })
    provisioned=@($prov | ForEach-Object { @{name=$_.DisplayName; version=$_.Version} })
}

# --------------------------------------------------------------- defender
Section 'WINDOWS DEFENDER'
try {
    $mp = Get-MpComputerStatus -ErrorAction Stop
    W ("Real-time protection : {0}" -f $mp.RealTimeProtectionEnabled)
    W ("Behavior monitoring  : {0}" -f $mp.BehaviorMonitorEnabled)
    W ("Tamper protection    : {0}" -f $mp.IsTamperProtected)
    W ("Antivirus signature  : {0}" -f $mp.AntivirusSignatureVersion)
    $snap.defender = [ordered]@{
        realtime=$mp.RealTimeProtectionEnabled; behavior=$mp.BehaviorMonitorEnabled
        tamper=$mp.IsTamperProtected; signature=$mp.AntivirusSignatureVersion
    }
} catch { W "  [Get-MpComputerStatus unavailable: $($_.Exception.Message)]"; $snap.defender=@{error=$_.Exception.Message} }
$msmp = Get-Process MsMpEng -ErrorAction SilentlyContinue
if ($msmp) { W ("MsMpEng (engine)     : PID {0}, {1:N0} MB working set" -f $msmp.Id, ($msmp.WorkingSet64/1MB)); if($snap.defender){$snap.defender.msmpeng_mb=[math]::Round($msmp.WorkingSet64/1MB,0)} }
try {
    $pref = Get-MpPreference -ErrorAction Stop
    W ("Exclusion paths      : {0}" -f (@($pref.ExclusionPath).Count))
    @($pref.ExclusionPath) | Where-Object {$_} | ForEach-Object { W ("    $_") }
    W ("Exclusion processes  : {0}" -f (@($pref.ExclusionProcess).Count))
    @($pref.ExclusionProcess) | Where-Object {$_} | ForEach-Object { W ("    $_") }
    if ($snap.defender) {
        $snap.defender.exclusion_paths=@($pref.ExclusionPath | Where-Object {$_})
        $snap.defender.exclusion_processes=@($pref.ExclusionProcess | Where-Object {$_})
    }
} catch { W "  [Get-MpPreference needs an elevated run for full exclusion list]" }

# ---------------------------------------------------------------- startup
Section 'STARTUP ITEMS'
$startup = @()
try { $startup = Get-CimInstance Win32_StartupCommand } catch {}
$startup | Sort-Object Location, Name | ForEach-Object { W ("  {0,-22} {1}" -f $_.Location, $_.Command) }
$snap.startup = @($startup | ForEach-Object { @{name=$_.Name; command=$_.Command; location=$_.Location} })

# -------------------------------------------------------- scheduled tasks
Section 'TELEMETRY / COPILOT SCHEDULED TASKS'
$taskPat = 'Copilot|Consolidator|Compatibility|CEIP|Customer Experience|Feedback|DiagTrack|Application Experience|WindowsAI|Recall'
$tasks = @()
try {
    $tasks = Get-ScheduledTask -ErrorAction Stop | Where-Object { $_.TaskName -match $taskPat -or $_.TaskPath -match $taskPat }
    $tasks | Sort-Object TaskPath, TaskName | ForEach-Object { W ("  [{0,-8}] {1}{2}" -f $_.State, $_.TaskPath, $_.TaskName) }
} catch { W "  [Get-ScheduledTask unavailable in this shell]" }
$snap.scheduled_tasks = @($tasks | ForEach-Object { @{name=$_.TaskName; path=$_.TaskPath; state=$_.State.ToString()} })

# -------------------------------------------------------- copilot registry
Section 'COPILOT / RECALL POLICY REGISTRY STATE'
function RegGet($path,$name) {
    try { (Get-ItemProperty -Path $path -Name $name -ErrorAction Stop).$name } catch { '<unset>' }
}
$keys = @(
    @('HKCU:\Software\Policies\Microsoft\Windows\WindowsCopilot','TurnOffWindowsCopilot'),
    @('HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsCopilot','TurnOffWindowsCopilot'),
    @('HKCU:\Software\Microsoft\Windows\Shell\Copilot','IsCopilotAvailable'),
    @('HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced','ShowCopilotButton'),
    @('HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsAI','DisableAIDataAnalysis')
)
foreach ($k in $keys) { W ("  {0}\{1} = {2}" -f $k[0], $k[1], (RegGet $k[0] $k[1])) }
$snap.copilot_registry = @{}
foreach ($k in $keys) { $snap.copilot_registry["$($k[0])\$($k[1])"] = (RegGet $k[0] $k[1]) }

# ------------------------------------------------------------------ write
$lines -join "`r`n" | Set-Content -Path $txtPath -Encoding UTF8
$snap | ConvertTo-Json -Depth 6 | Set-Content -Path $jsonPath -Encoding UTF8
Section 'DONE'
W ("Text report : {0}" -f $txtPath)
W ("JSON snapshot: {0}" -f $jsonPath)
