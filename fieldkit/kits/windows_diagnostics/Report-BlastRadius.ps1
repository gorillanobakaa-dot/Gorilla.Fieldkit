<#
.SYNOPSIS
    Blast radius: for every service a profile would disable, what does
    Microsoft itself say happens when it stops?

.DESCRIPTION
    The dependency graph is not the blast radius, and assuming it is nearly
    shipped four dangerous entries in this module's profiles. Services like
    StorSvc, DsSvc, NcbService and TimeBrokerSvc declare ZERO dependents and
    are still activated at runtime by COM, RPC or WinRT - so the graph reports
    "safe" while the real consequence is Windows Update failing to stage.

    There is a second source that the graph does not have and that this
    project had not been reading: the service's OWN description. Microsoft
    writes the consequence directly into it -

        "If this service is stopped, users will be unable to log on to the
         local machine."

    - which is exactly the sentence that should have kept LocalKdc out of a
    profile. This report extracts those sentences for every service in every
    profile, scores them against words that indicate severe consequences, and
    prints the worst first.

    READ-ONLY. Changes nothing, needs no administrator rights.

.PARAMETER Profile
    light, moderate or super. Default: all three.

.PARAMETER MinSeverity
    Only show findings at or above this level: info, notice, warn, severe.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Report-BlastRadius.ps1 -Profile super
#>

[CmdletBinding()]
param(
    [ValidateSet('light','moderate','super')][string]$Profile,
    [ValidateSet('info','notice','warn','severe')][string]$MinSeverity = 'notice'
)

$ErrorActionPreference = 'Continue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = Split-Path -Parent $here
$profPath = Join-Path (Join-Path (Join-Path $repo 'modules') '06-services') 'profiles.json'

if (-not (Test-Path $profPath)) {
    Write-Host ''
    Write-Host "  profiles.json not found at $profPath"
    Write-Host ''
    return
}

# ---------------------------------------------------------------------------
#  What a consequence sentence has to say to be taken seriously.
#  Ordered worst-first; the first pattern that matches decides the severity.
# ---------------------------------------------------------------------------
$rules = @(
    @{ Sev = 'severe'; Score = 4; Pattern = 'unable to log on|will not be able to log on|logon will|sign in will fail'
       Why  = 'SIGN-IN. A machine you cannot log into is one a backup file cannot rescue.' }
    @{ Sev = 'severe'; Score = 4; Pattern = 'computer will not be able to (start|boot)|system will not start|unbootable'
       Why  = 'BOOT.' }
    @{ Sev = 'severe'; Score = 4; Pattern = 'not be able to download|updates will not|unable to install updates|cannot be installed'
       Why  = 'UPDATES. Updates are the primary defence; this project protects that stack by name.' }
    @{ Sev = 'severe'; Score = 4; Pattern = 'network (connectivity|connections) will|no longer be available on this computer|network will not'
       Why  = 'NETWORK. A laptop with one Wi-Fi adapter has no second path.' }
    @{ Sev = 'warn';   Score = 3; Pattern = 'services that explicitly depend on it will fail to start'
       Why  = 'Declared dependents fail to start - the dependency check covers this, but read it anyway.' }
    @{ Sev = 'warn';   Score = 3; Pattern = 'security|firewall|antivirus|defender|protection|encrypt'
       Why  = 'Touches the security or encryption stack.' }
    @{ Sev = 'warn';   Score = 3; Pattern = 'credential|certificate|authenticat|kerberos|token'
       Why  = 'Touches authentication or credentials.' }
    @{ Sev = 'notice'; Score = 2; Pattern = 'will not function|will fail|will not work|will be unavailable|will not be available|no longer'
       Why  = 'Microsoft states a concrete loss of function.' }
    @{ Sev = 'notice'; Score = 2; Pattern = 'may not (work|function|operate) correctly|might not work'
       Why  = 'Microsoft hedges - which means the blast radius is not fully characterised.' }
)
$order = @{ info = 0; notice = 1; warn = 2; severe = 3 }

try { $doc = Get-Content $profPath -Raw -Encoding UTF8 | ConvertFrom-Json -ErrorAction Stop }
catch { Write-Host "`n  profiles.json will not parse: $($_.Exception.Message)`n"; return }

# One WMI query for the machine - descriptions live here.
$live = @{}
foreach ($w in (Get-CimInstance Win32_Service -ErrorAction SilentlyContinue)) { $live[$w.Name.ToLower()] = $w }

$tiers = if ($Profile) { @($Profile) } else { @('light','moderate','super') }

Write-Host ''
Write-Host '  Blast radius - what Microsoft says happens when these stop'
Write-Host ('  ' + ('=' * 74))
Write-Host '  Source: each service''s own description, as registered on THIS machine.'
Write-Host '  The dependency graph cannot see runtime COM/RPC/WinRT activation. These'
Write-Host '  sentences can.'

$seen = @{}
foreach ($t in $tiers) {
    $names = @($doc.profiles.$t.services | ForEach-Object { $_.service })
    $findings = New-Object System.Collections.Generic.List[object]

    foreach ($n in $names) {
        if ($seen.ContainsKey($n.ToLower())) { continue }   # cumulative: report once
        $seen[$n.ToLower()] = $true
        $w = $live[$n.ToLower()]
        if (-not $w) { continue }                            # absent or a per-user template
        $desc = [string]$w.Description
        if (-not $desc) { continue }

        foreach ($r in $rules) {
            if ($desc -match $r.Pattern) {
                # Quote the sentence that matched, not the whole description.
                $sentence = ($desc -split '(?<=\.)\s+' | Where-Object { $_ -match $r.Pattern } | Select-Object -First 1)
                if (-not $sentence) { $sentence = $desc }
                $findings.Add([pscustomobject]@{
                    Service = $n; Sev = $r.Sev; Score = $r.Score
                    Why = $r.Why; Sentence = $sentence.Trim()
                    Start = $w.StartMode; State = $w.State
                })
                break
            }
        }
    }

    Write-Host ''
    Write-Host ("  {0} - {1} service(s) with a stated consequence" -f $t.ToUpper(), $findings.Count)
    Write-Host ('  ' + ('-' * 74))
    $shown = @($findings | Where-Object { $order[$_.Sev] -ge $order[$MinSeverity] } |
               Sort-Object -Property @{ Expression = 'Score'; Descending = $true }, Service)
    if (-not $shown.Count) {
        Write-Host '    nothing at or above the requested severity.'
        continue
    }
    foreach ($f in $shown) {
        $tag = switch ($f.Sev) { 'severe' { 'SEVERE ' } 'warn' { 'WARN   ' } 'notice' { 'notice ' } default { '       ' } }
        Write-Host ("    {0} {1,-30} {2}/{3}" -f $tag, $f.Service, $f.Start, $f.State)
        Write-Host ("            {0}" -f $f.Why)
        $s = $f.Sentence
        if ($s.Length -gt 150) { $s = $s.Substring(0, 150) + '...' }
        Write-Host ("            Microsoft: `"{0}`"" -f $s)
    }
}

Write-Host ''
Write-Host ('  ' + ('=' * 74))
Write-Host '  A SEVERE line does not mean the entry is wrong - it means the cost is'
Write-Host '  real, stated by the vendor, and must be in the profile''s documented cost.'
Write-Host '  An entry whose description mentions sign-in, boot, updates or the network'
Write-Host '  belongs on the never-touch or lockout-risk list, not in a profile.'
Write-Host ''
Write-Host '  Nothing was changed. This script can only read.'
Write-Host ''
