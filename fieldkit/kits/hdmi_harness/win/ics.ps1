# Internet Connection Sharing (ICS) controller: share the laptop's internet
# over the Ethernet port so a TV on a network cable gets online with zero setup.
# Usage: ics.ps1 -Action status|enable|disable [-Public "<upstream connection name>"] [-Private "Ethernet"]
param([string]$Action = "status", [string]$Public = "", [string]$Private = "Ethernet")
$ErrorActionPreference = 'Stop'
$out = [ordered]@{ action = $Action; ok = $false }
try {
    $m = New-Object -ComObject HNetCfg.HNetShare
    $conns = @()
    foreach ($c in $m.EnumEveryConnection) {
        $p = $m.NetConnectionProps.Invoke($c)
        $cfg = $m.INetSharingConfigurationForINetConnection.Invoke($c)
        $conns += [pscustomobject]@{ Name = $p.Name; Device = $p.DeviceName; Status = $p.Status;
                                     Enabled = $cfg.SharingEnabled; Type = $cfg.SharingConnectionType; Cfg = $cfg }
    }
    if ($Action -eq "enable") {
        if (-not $Public) { throw "no upstream connection given" }
        $pub = $conns | Where-Object Name -eq $Public
        $prv = $conns | Where-Object Name -eq $Private
        if (-not $pub) { throw "upstream '$Public' not found" }
        if (-not $prv) { throw "private '$Private' not found" }
        foreach ($c in $conns) {                       # ICS allows one pair only
            if ($c.Enabled -and $c.Name -ne $Public -and $c.Name -ne $Private) { $c.Cfg.DisableSharing() }
        }
        if (-not ($pub.Enabled -and $pub.Type -eq 0)) { $pub.Cfg.DisableSharing(); $pub.Cfg.EnableSharing(0) }
        if (-not ($prv.Enabled -and $prv.Type -eq 1)) { $prv.Cfg.DisableSharing(); $prv.Cfg.EnableSharing(1) }
    } elseif ($Action -eq "disable") {
        foreach ($c in $conns) { if ($c.Enabled) { $c.Cfg.DisableSharing() } }
    }
    $out.connections = @(foreach ($c in $m.EnumEveryConnection) {
        $p = $m.NetConnectionProps.Invoke($c); $cfg = $m.INetSharingConfigurationForINetConnection.Invoke($c)
        [ordered]@{ name = $p.Name; device = $p.DeviceName; status = $p.Status; shared = $cfg.SharingEnabled;
                    role = @('public', 'private')[$cfg.SharingConnectionType] }
    })
    $out.ok = $true
} catch { $out.error = "$_" }
$out | ConvertTo-Json -Depth 4 -Compress
