<#
.SYNOPSIS
    Read-only, complete inventory of every Win32 service on this machine,
    including the two things that make a services module safe rather than
    reckless: TRIGGERS and DEPENDENCIES.

.DESCRIPTION
    Changes nothing. Writes one JSON file describing every service:

      identity     name, display name, description, executable, svchost group
      disposition  start type, current state, the account it runs as
      activation   whether it carries trigger definitions, and of what kind
      dependencies what it needs (DependOnService) AND what needs it
                   (the reverse map, computed here)
      provenance   whether the binary is Microsoft's or a third party's

    The reverse dependency map is the point. Disabling a service that another
    running service depends on does not fail loudly at the moment you do it -
    it fails at the next boot, in a way that can be genuinely hard to recover
    from. Any profile that proposes disabling a set of services must be able
    to prove that nothing it keeps depends on anything it disables, and that
    proof needs this map.

.PARAMETER Path
    Where to write the inventory. Defaults to a timestamped file in
    evidence\.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Inventory-Services.ps1
#>

[CmdletBinding()]
param([string]$Path)

$ErrorActionPreference = 'Continue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = Split-Path -Parent $here

if (-not $Path) {
    $evidence = Join-Path $repo 'evidence'
    if (-not (Test-Path $evidence)) { New-Item -ItemType Directory -Path $evidence -Force | Out-Null }
    $Path = Join-Path $evidence ("service-inventory_{0}.json" -f (Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'))
}

Write-Host ''
Write-Host '  Service inventory - read only'
Write-Host ('  ' + ('-' * 74))

$SVC = 'HKLM:\SYSTEM\CurrentControlSet\Services'

# Win32 service types. 1/2/4/8 are drivers - a services module must never
# touch them, and they are excluded here so they cannot leak into a profile.
$WIN32_TYPES = @(16, 32, 96, 272, 288)

$startNames = @{ 0 = 'boot'; 1 = 'system'; 2 = 'automatic'; 3 = 'manual'; 4 = 'disabled' }

# Trigger type numbering, from the service trigger documentation.
$triggerTypes = @{
    1 = 'device interface arrival'; 2 = 'IP address availability'
    3 = 'domain join';              4 = 'firewall port event'
    5 = 'group policy';             6 = 'network endpoint'
    20 = 'custom system state change'
}

Write-Host '    reading the service database ...'
$wmi = @{}
foreach ($w in (Get-CimInstance Win32_Service -ErrorAction SilentlyContinue)) { $wmi[$w.Name] = $w }

$services = New-Object System.Collections.Generic.List[object]
foreach ($key in (Get-ChildItem $SVC -ErrorAction SilentlyContinue)) {
    $p = Get-ItemProperty $key.PSPath -ErrorAction SilentlyContinue
    if ($null -eq $p.Type) { continue }
    $type = $p.Type -as [int]
    if ($type -notin $WIN32_TYPES) { continue }

    $name = $key.PSChildName
    $w = $wmi[$name]

    # ---- triggers -------------------------------------------------------
    $trigPath = Join-Path $key.PSPath 'TriggerInfo'
    $trigKinds = @()
    if (Test-Path $trigPath) {
        foreach ($t in (Get-ChildItem $trigPath -ErrorAction SilentlyContinue)) {
            $tp = Get-ItemProperty $t.PSPath -ErrorAction SilentlyContinue
            $tt = $tp.Type -as [int]
            $trigKinds += $(if ($triggerTypes.ContainsKey($tt)) { $triggerTypes[$tt] } else { "type $tt" })
        }
    }

    # ---- svchost grouping ----------------------------------------------
    $img = [string]$p.ImagePath
    $group = ''
    if ($img -match '-k\s+([^\s]+)') { $group = $Matches[1] }

    # ---- provenance -----------------------------------------------------
    $exe = $img -replace '^"([^"]+)".*$', '$1' -replace '^([^\s]+)\s.*$', '$1'
    $exe = [Environment]::ExpandEnvironmentVariables(($exe -replace '^\\\?\?\\', ''))
    $company = ''
    if ($exe -and (Test-Path $exe -ErrorAction SilentlyContinue)) {
        try { $company = (Get-Item $exe).VersionInfo.CompanyName } catch {}
    }

    $services.Add([pscustomobject]@{
        name            = $name
        displayName     = $(if ($w) { [string]$w.DisplayName } else { [string]$p.DisplayName })
        description     = $(if ($w) { [string]$w.Description } else { '' })
        startValue      = $p.Start -as [int]
        startName       = $startNames[($p.Start -as [int])]
        state           = $(if ($w) { [string]$w.State } else { 'not registered' })
        account         = $(if ($w) { [string]$w.StartName } else { [string]$p.ObjectName })
        serviceType     = $type
        imagePath       = $img
        svchostGroup    = $group
        company         = $company
        isMicrosoft     = ($company -like '*Microsoft*')
        hasTriggers     = ($trigKinds.Count -gt 0)
        triggerKinds    = $trigKinds
        dependsOn       = @([string[]]$p.DependOnService | Where-Object { $_ })
        requiredBy      = @()          # filled in below
        delayedAutoStart = ([int]$p.DelayedAutoStart -eq 1)
        failureCommand  = [string]$p.FailureCommand
    })
}

# ---- reverse dependency map --------------------------------------------
# The map that makes a profile provable. Built here rather than in the module
# so the module cannot compute it differently from the inventory it was
# designed against.
$byName = @{}
foreach ($s in $services) { $byName[$s.name.ToLower()] = $s }
foreach ($s in $services) {
    foreach ($dep in $s.dependsOn) {
        $d = $byName[$dep.ToLower()]
        if ($d) { $d.requiredBy += $s.name }
    }
}

$out = [pscustomobject]@{
    takenAt      = (Get-Date).ToString('o')
    machine      = @{
        os      = (Get-CimInstance Win32_OperatingSystem).Caption
        version = [string](Get-CimInstance Win32_OperatingSystem).Version
        build   = [string](Get-CimInstance Win32_OperatingSystem).BuildNumber
    }
    counts       = @{
        total      = $services.Count
        automatic  = @($services | Where-Object { $_.startValue -eq 2 }).Count
        manual     = @($services | Where-Object { $_.startValue -eq 3 }).Count
        disabled   = @($services | Where-Object { $_.startValue -eq 4 }).Count
        running    = @($services | Where-Object { $_.state -eq 'Running' }).Count
        triggered  = @($services | Where-Object { $_.hasTriggers }).Count
        localSystem = @($services | Where-Object { $_.account -eq 'LocalSystem' }).Count
        thirdParty = @($services | Where-Object { -not $_.isMicrosoft -and $_.company }).Count
    }
    services     = $services
}

$out | ConvertTo-Json -Depth 8 | Set-Content -Path $Path -Encoding UTF8

Write-Host ''
Write-Host ("    services (Win32, drivers excluded) : {0}" -f $out.counts.total)
Write-Host ("      automatic {0}   manual {1}   disabled {2}" -f $out.counts.automatic, $out.counts.manual, $out.counts.disabled)
Write-Host ("      running now                     : {0}" -f $out.counts.running)
Write-Host ("      carrying trigger definitions    : {0}" -f $out.counts.triggered)
Write-Host ("      running as LocalSystem          : {0}" -f $out.counts.localSystem)
Write-Host ("      non-Microsoft binaries          : {0}" -f $out.counts.thirdParty)
Write-Host ''
Write-Host ("    written: {0}" -f $Path)
Write-Host ''
Write-Host '    Nothing was changed. This script can only read.'
Write-Host ''



