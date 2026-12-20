<#
.SYNOPSIS
    Read-only. The ACTIVATED view of this machine: not "what runs now" but
    "what can be woken, by what trigger, at what privilege, exposing what."

.DESCRIPTION
    A Manual/trigger-start service is a loaded mechanism, not an absence: the
    Service Control Manager starts it - frequently as LocalSystem - the instant
    its registered trigger fires. This probe builds the real attack surface:

      1. Per-service TRIGGERS (read from registry TriggerInfo - fast, no 287
         process spawns), classified by how an adversary/environment can fire
         them. Network-class triggers (network endpoint / firewall port / IP
         availability) = remotely or environmentally wakeable.
      2. Run-as PRIVILEGE per service (LocalSystem services are the ones whose
         compromise is total).
      3. Live network LISTENERS mapped back to owning service(s).
      4. Firewall posture (profiles on? inbound allow-rule count).
      5. A named high-risk watch-list (WebClient/WebDAV, Spooler, RemoteRegistry,
         RasMan, UPnP/SSDP, RDP, WinRM, ICS, WSL, ...) with current state.

    Writes output\activated-surface_<stamp>.json and .csv for the threat model
    and before/after diffing. Changes nothing. Elevation optional (a few
    fields read fuller when elevated); it says so.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Probe-ActivatedSurface.ps1
#>

$ErrorActionPreference = 'SilentlyContinue'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$outDir = Join-Path $scriptDir 'output'
if (-not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir -Force | Out-Null }
$stamp = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'

$TRIGGER_TYPE = @{
    1='DeviceArrival'; 2='IpAddressAvailable'; 3='DomainJoin'; 4='FirewallPort';
    5='GroupPolicy'; 6='NetworkEndpoint'; 7='SystemStateChange'; 20='Custom(ETW)'
}
# which trigger classes mean "an outside/network event can start this":
$NETWORK_WAKE = @('IpAddressAvailable','FirewallPort','NetworkEndpoint')

function Get-ServiceTriggers($name) {
    $base = "HKLM:\SYSTEM\CurrentControlSet\Services\$name\TriggerInfo"
    if (-not (Test-Path $base)) { return @() }
    $out = @()
    foreach ($k in Get-ChildItem $base -EA SilentlyContinue) {
        $p = Get-ItemProperty $k.PSPath -EA SilentlyContinue
        $t = [int]$p.Type
        $a = [int]$p.Action   # 1 = start, 2 = stop
        $out += [pscustomobject]@{
            Type   = if ($TRIGGER_TYPE.ContainsKey($t)) { $TRIGGER_TYPE[$t] } else { "type$t" }
            Action = if ($a -eq 1) {'START'} elseif ($a -eq 2) {'STOP'} else {"act$a"}
        }
    }
    return $out
}

Write-Host "Enumerating services and their triggers..." -NoNewline
$svc = Get-CimInstance Win32_Service
$rows = foreach ($s in $svc) {
    $trg = Get-ServiceTriggers $s.Name
    $startTriggers = @($trg | Where-Object Action -eq 'START')
    $netWake = @($startTriggers | Where-Object { $_.Type -in $NETWORK_WAKE })
    $sys = $s.StartName -match 'LocalSystem'
    [pscustomobject]@{
        Name        = $s.Name
        Display     = $s.DisplayName
        State       = $s.State
        Start       = $s.StartMode
        Account     = $s.StartName
        IsSystem    = [bool]$sys
        PID         = $s.ProcessId
        Triggers    = ($startTriggers | ForEach-Object { $_.Type }) -join ','
        NetWakeable = [bool]$netWake.Count
        # risk score: system-priv AND network-wakeable is the sharp quadrant
        Risk        = (@($sys, [bool]$netWake.Count, ($s.State -eq 'Running')) | Where-Object {$_}).Count
    }
}
Write-Host " done ($($rows.Count) services)."

# ---------------------------------------------------------------- summaries
Write-Host "`n=== TRIGGER-START CENSUS (the 'loaded but silent' set) ==="
$withTrig = $rows | Where-Object { $_.Triggers }
Write-Host ("  services with a START trigger : {0}" -f $withTrig.Count)
Write-Host ("  of those, NETWORK-wakeable    : {0}" -f (@($rows | Where-Object NetWakeable).Count))
Write-Host ("  network-wakeable AND LocalSystem : {0}   <-- highest-impact quadrant" -f `
    (@($rows | Where-Object { $_.NetWakeable -and $_.IsSystem }).Count))
Write-Host "`n  trigger types in use:"
$rows | Where-Object Triggers | ForEach-Object { $_.Triggers -split ',' } | Group-Object |
    Sort-Object Count -Descending | ForEach-Object { Write-Host ("    {0,-20} {1}" -f $_.Name, $_.Count) }

Write-Host "`n=== NETWORK-WAKEABLE LocalSystem SERVICES (wake -> full-priv code path) ==="
$rows | Where-Object { $_.NetWakeable -and $_.IsSystem } | Sort-Object Name |
    ForEach-Object { Write-Host ("  {0,-26} [{1,-8}] {2,-8} trig: {3}" -f $_.Name, $_.State, $_.Start, $_.Triggers) }

Write-Host "`n=== HIGH-RISK WATCH-LIST (known-abused services) ==="
$watch = @(
    @{N='WebClient';    W='WebDAV client - enables NTLM coercion / relay (e.g. auth to attacker host)'}
    @{N='Spooler';      W='Print Spooler - PrintNightmare RCE + local privesc, SYSTEM, RPC-triggerable'}
    @{N='RemoteRegistry';W='Remote registry read/write - recon + persistence'}
    @{N='RasMan';       W='RAS connection mgr - CVE history, dialer abuse'}
    @{N='SessionEnv';   W='RDP session env'}
    @{N='TermService';  W='Remote Desktop - remote entry if enabled'}
    @{N='UmRdpService'; W='RDP redirector'}
    @{N='SSDPSRV';      W='SSDP discovery - UPnP attack surface'}
    @{N='upnphost';     W='UPnP host - port-mapping / device spoofing'}
    @{N='fdPHost';      W='Function Discovery provider - LAN enumeration'}
    @{N='FDResPub';     W='Function Discovery publish - advertises this host on LAN'}
    @{N='lltdsvc';      W='Link-Layer Topology - LAN mapping'}
    @{N='lfsvc';        W='Geolocation - location tracking'}
    @{N='WinRM';        W='Windows Remote Management - remote PowerShell if listener up'}
    @{N='SharedAccess'; W='Internet Connection Sharing - NAT/routing surface'}
    @{N='icssvc';       W='Mobile hotspot - shares your connection'}
    @{N='LxssManager';  W='WSL - Linux subsystem attack surface'}
    @{N='SNMP';         W='SNMP - legacy, community-string exposure'}
    @{N='TlntSvr';      W='Telnet server - cleartext remote shell'}
    @{N='sshd';         W='OpenSSH server - remote entry if enabled'}
    @{N='RemoteAccess'; W='Routing and Remote Access'}
    @{N='WMPNetworkSvc';W='WMP media sharing - UPnP media surface'}
    @{N='PushToInstall';W='Remote app push-install from Store'}
)
foreach ($w in $watch) {
    $r = $rows | Where-Object Name -eq $w.N
    if ($r) {
        $flag = if ($r.State -eq 'Running') {'** RUNNING **'} elseif ($r.NetWakeable) {'net-wakeable'} else {''}
        Write-Host ("  {0,-16} {1,-9} {2,-9} {3,-13} {4}" -f $r.Name, $r.State, $r.Start, $flag, $w.W)
    } else {
        Write-Host ("  {0,-16} absent" -f $w.N)
    }
}

Write-Host "`n=== LIVE NETWORK LISTENERS -> owning service ==="
$svcByPid = @{}
foreach ($s in $svc) { if ($s.ProcessId) { $svcByPid["$($s.ProcessId)"] = ($svcByPid["$($s.ProcessId)"] + @($s.Name)) } }
$listen = Get-NetTCPConnection -State Listen -EA SilentlyContinue | Sort-Object LocalPort -Unique
foreach ($l in $listen) {
    $own = $svcByPid["$($l.OwningProcess)"]
    $proc = (Get-Process -Id $l.OwningProcess -EA SilentlyContinue).ProcessName
    $exposed = if ($l.LocalAddress -in '0.0.0.0','::') { 'ALL-INTERFACES' } else { $l.LocalAddress }
    Write-Host ("  TCP {0,-5} {1,-15} pid {2,-6} {3,-18} {4}" -f $l.LocalPort, $exposed, $l.OwningProcess, $proc, ($own -join ','))
}

Write-Host "`n=== FIREWALL POSTURE ==="
Get-NetFirewallProfile -EA SilentlyContinue | ForEach-Object {
    Write-Host ("  {0,-9} enabled={1}  inbound-default={2}" -f $_.Name, $_.Enabled, $_.DefaultInboundAction)
}
$inAllow = @(Get-NetFirewallRule -Direction Inbound -Action Allow -Enabled True -EA SilentlyContinue)
Write-Host ("  enabled inbound ALLOW rules: {0}" -f $inAllow.Count)

# ------------------------------------------------------------------- write
$json = Join-Path $outDir "activated-surface_$stamp.json"
$csv  = Join-Path $outDir "activated-surface_$stamp.csv"
$rows | ConvertTo-Json -Depth 4 | Set-Content $json -Encoding UTF8
$rows | Select-Object Name,Display,State,Start,Account,IsSystem,NetWakeable,Triggers,Risk |
    Sort-Object Risk,Name -Descending | Export-Csv $csv -NoTypeInformation
Write-Host "`nWrote:`n  $json`n  $csv"
Write-Host "`nThe CSV, sorted by Risk desc, is the worklist for services\ hardening."
