<#
.SYNOPSIS
    Produce a tamper-evident evidence bundle: run every read-only probe, capture
    its output, and record exactly which version of which script produced it.

.DESCRIPTION
    Claims in FINDINGS.md marked [M-nn] are measurements rather than vendor
    documentation. This script produces the artifacts those claims cite, so a
    sceptical reader can:

      1. read the captured output we based a claim on,
      2. see the SHA-256 of the script that produced it, so they know they are
         looking at the same code,
      3. run the identical collection on their own machine and compare.

    Every probe invoked here is READ-ONLY. Nothing is changed. The bundle records:
      - host, OS build, edition, CPU, RAM, PowerShell version, elevation state
      - per probe: the exact command line, SHA-256 of the script, exit code,
        duration, and full captured stdout/stderr
      - MANIFEST.sha256 over every artifact, so alteration is detectable
      - INDEX.md naming what each artifact is

    Expect your numbers to DIFFER from ours - different machine, different
    software. That is the point. What should reproduce is the METHOD and the
    kinds of finding, not the specific figures.

.PARAMETER OutRoot   Where to write the bundle (default: ..\evidence)
.PARAMETER Tag       Optional label folded into the folder name.

.PARAMETER Anonymise
    Replace this machine's computer name and user name with placeholders
    (<HOST>, <USER>) throughout every captured artifact BEFORE the hash manifest
    is written, and name the bundle folder "...-anonymised".

    Use this for any bundle you intend to publish. A raw bundle records the
    computer name, the user name, the installed software and the full service
    inventory of the machine it ran on - all of it useful locally, all of it
    identifying if it reaches a public repository. Because the substitution
    happens before hashing, the manifest still verifies and the evidence remains
    checkable by a reader.

    It is a textual substitution, not a guarantee. Read the bundle before
    publishing it. Software names, file paths under a user's profile, and any
    third-party identifier are left untouched by design, because blanking them
    would destroy the evidence.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Collect-Evidence.ps1
    Collect a full bundle for local use.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Collect-Evidence.ps1 -Anonymise
    Collect a bundle safe to publish, with machine and user names replaced.
#>

[CmdletBinding()]
param(
    [string]$OutRoot,
    [string]$Tag = '',
    [switch]$Anonymise
)
function Get-Sha256Hex([string]$Path) { $h = [System.Security.Cryptography.SHA256]::Create(); $s = [IO.File]::OpenRead($Path); try { -join ($h.ComputeHash($s) | ForEach-Object { $_.ToString('X2') }) } finally { $s.Dispose(); $h.Dispose() } }

$ErrorActionPreference = 'Continue'
$ProgressPreference    = 'SilentlyContinue'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$root      = Split-Path -Parent $scriptDir
if (-not $OutRoot) { $OutRoot = Join-Path $root 'evidence' }

$stamp  = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'
$folder = if ($Tag) { "$stamp`_$Tag" } else { $stamp }
if ($Anonymise) { $folder = "$folder-anonymised" }
$bundle = Join-Path $OutRoot $folder
New-Item -ItemType Directory -Path $bundle -Force | Out-Null

# Substitutions applied to every artifact before hashing, when -Anonymise is set.
# Longest first, so a user name that is a substring of the host name cannot be
# partially replaced and leave a fragment behind.
$script:AnonMap = @()
if ($Anonymise) {
    $script:AnonMap = @(
        @{ From = $env:COMPUTERNAME; To = '<HOST>' },
        @{ From = $env:USERNAME;     To = '<USER>' },
        @{ From = $env:USERPROFILE;  To = 'C:\Users\<USER>' }
    ) | Sort-Object { -($_.From.Length) }
}

function Protect-Identifiers {
    param([string]$Text)
    if (-not $Anonymise -or -not $Text) { return $Text }
    foreach ($m in $script:AnonMap) {
        if ($m.From) {
            # case-insensitive: paths and WMI output differ in casing
            $Text = [regex]::Replace($Text, [regex]::Escape($m.From), $m.To,
                                     [Text.RegularExpressions.RegexOptions]::IgnoreCase)
        }
    }
    return $Text
}

function FileHash256($p) {
    if (-not (Test-Path $p)) { return '<missing>' }
    (Get-Sha256Hex $p).ToLower()
}

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
           ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

# ------------------------------------------------------------- environment --
$os  = Get-CimInstance Win32_OperatingSystem
$cs  = Get-CimInstance Win32_ComputerSystem
$cpu = (Get-CimInstance Win32_Processor | Select-Object -First 1)
$env = [ordered]@{
    collected_utc   = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    host            = $env:COMPUTERNAME
    os_caption      = $os.Caption
    os_build        = $os.BuildNumber
    os_version      = $os.Version
    edition_id      = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -EA SilentlyContinue).EditionID
    display_version = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -EA SilentlyContinue).DisplayVersion
    cpu             = $cpu.Name
    cpu_cores       = $cpu.NumberOfCores
    cpu_logical     = $cpu.NumberOfLogicalProcessors
    ram_gb          = [math]::Round($os.TotalVisibleMemorySize/1MB, 1)
    manufacturer    = $cs.Manufacturer
    model           = $cs.Model
    powershell      = $PSVersionTable.PSVersion.ToString()
    elevated        = $isAdmin
    last_boot       = $os.LastBootUpTime.ToString('s')
}
(Protect-Identifiers ($env | ConvertTo-Json)) | Set-Content (Join-Path $bundle 'environment.json') -Encoding UTF8

Write-Host "`nEvidence bundle: $bundle"
Write-Host ("  {0} build {1} ({2}), PowerShell {3}, elevated={4}" -f `
    $env.os_caption, $env.os_build, $env.edition_id, $env.powershell, $isAdmin)
if (-not $isAdmin) {
    Write-Host "  NOTE: not elevated - a few probe fields read less completely. Recorded above."
}
Write-Host ('-' * 78)

# ------------------------------------------------------------------ probes --
# Read-only only. Anything that mutates state is deliberately excluded.
# Every entry here must be READ-ONLY. If a script can change system state it does
# not belong in an evidence run, no matter how useful its output would be.
$probes = @(
    @{ Name='scan-system';        Script='READ-ONLY-diagnostics\Scan-System.ps1';            Args=@(); Supports='service counts, process/memory figures, appx inventory, startup items, telemetry tasks' }
    @{ Name='activated-surface';  Script='READ-ONLY-diagnostics\Probe-ActivatedSurface.ps1'; Args=@(); Supports='113 trigger-start / 56 network-wakeable / 34 LocalSystem figures, listener table, firewall rule count' }
    @{ Name='update-distribution';Script='READ-ONLY-diagnostics\Probe-UpdateDistribution.ps1';Args=@(); Supports='DODownloadMode default LAN, port 7680 listener, update service cluster, absence of caps/deferral' }
    @{ Name='defender';           Script='READ-ONLY-diagnostics\Probe-Defender.ps1';         Args=@(); Supports='real-time protection already off, tamper protection off, MsMpEng resident size' }
    @{ Name='visual-effects';     Script='READ-ONLY-diagnostics\Probe-VisualEffects.ps1';    Args=@(); Supports='which of the four effect layers are on, UISettings ground truth, UserPreferencesMask value' }
    @{ Name='stale-installs';     Script='READ-ONLY-diagnostics\Scan-StaleInstalls.ps1';     Args=@(); Supports='absence of Windows.old, EdgeCore/EdgeUpdate/Defender-platform version stacking, disk free' }
    @{ Name='webview2-audit';     Script='READ-ONLY-diagnostics\Audit-WebView2.ps1';         Args=@(); Supports='19 WebView2 processes / 1363 MB resolving to three host apps' }
    # NOTE: an earlier bundle also captured 'service-hardening-audit' from
    # services\Harden-AttackSurface.ps1 in its audit-only mode. That script was
    # withdrawn pending an adversarial safety audit (see
    # _withdrawn-pending-audit\), so this run can no longer reproduce that one
    # artifact. The artifact already collected remains valid as a record of what
    # was measured on 2026-08-26; it simply cannot be regenerated until the
    # script returns as an audited module.
)

$records = @()
foreach ($p in $probes) {
    $full = Join-Path $root $p.Script
    $outFile = Join-Path $bundle ("{0}.txt" -f $p.Name)
    if (-not (Test-Path $full)) {
        Write-Host ("  SKIP  {0,-24} script not found: {1}" -f $p.Name, $p.Script)
        $records += [pscustomobject]@{ Name=$p.Name; Script=$p.Script; Sha256='<missing>'; Exit=$null; Seconds=0; Output='<script missing>'; Supports=$p.Supports }
        continue
    }
    $cmd = "powershell -NoProfile -ExecutionPolicy Bypass -File `"$full`""
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $out = & powershell -NoProfile -ExecutionPolicy Bypass -File $full 2>&1 | Out-String
    $code = $LASTEXITCODE
    $sw.Stop()

    $header = @"
================================================================================
 probe      : $($p.Name)
 script     : $($p.Script)
 sha256     : $(FileHash256 $full)
 command    : $cmd
 exit code  : $code
 duration   : $([math]::Round($sw.Elapsed.TotalSeconds,1)) s
 collected  : $($env.collected_utc)
 host/build : $($env.host) / $($env.os_caption) $($env.os_build) ($($env.edition_id))
 elevated   : $isAdmin
 supports   : $($p.Supports)
 READ-ONLY  : this probe makes no changes to the system
================================================================================

"@
    (Protect-Identifiers ($header + $out)) | Set-Content $outFile -Encoding UTF8
    Write-Host ("  OK    {0,-24} {1,6:N1}s  -> {2}.txt" -f $p.Name, $sw.Elapsed.TotalSeconds, $p.Name)
    $records += [pscustomobject]@{
        Name=$p.Name; Script=$p.Script; Sha256=(FileHash256 $full)
        Exit=$code; Seconds=[math]::Round($sw.Elapsed.TotalSeconds,1)
        Output=("{0}.txt" -f $p.Name); Supports=$p.Supports
    }
}

# copy any JSON snapshots the probes wrote during THIS run
$since = (Get-Date).AddMinutes(-30)
$snapDir = Join-Path $bundle 'snapshots'
New-Item -ItemType Directory -Path $snapDir -Force | Out-Null
Get-ChildItem (Join-Path $root 'READ-ONLY-diagnostics\output') -File -EA SilentlyContinue |
    Where-Object { $_.LastWriteTime -ge $since } |
    ForEach-Object {
        $dest = Join-Path $snapDir $_.Name
        if ($Anonymise) {
            (Protect-Identifiers (Get-Content $_.FullName -Raw -Encoding UTF8)) |
                Set-Content $dest -Encoding UTF8
        } else {
            Copy-Item $_.FullName $dest -Force
        }
    }
$snapCount = @(Get-ChildItem $snapDir -File -EA SilentlyContinue).Count
Write-Host ("  copied {0} snapshot file(s) written during this run" -f $snapCount)

# ------------------------------------------------------------------ index ---
$idx = New-Object System.Text.StringBuilder
[void]$idx.AppendLine("# Evidence bundle $folder")
[void]$idx.AppendLine('')
[void]$idx.AppendLine('Produced by `READ-ONLY-verification\Collect-Evidence.ps1`. Every probe below is **read-only**.')
[void]$idx.AppendLine('')
[void]$idx.AppendLine('## Machine')
[void]$idx.AppendLine('')
[void]$idx.AppendLine('| Field | Value |')
[void]$idx.AppendLine('|---|---|')
foreach ($k in $env.Keys) { [void]$idx.AppendLine("| $k | $($env[$k]) |") }
[void]$idx.AppendLine('')
[void]$idx.AppendLine('## Artifacts')
[void]$idx.AppendLine('')
[void]$idx.AppendLine('| Artifact | Produced by | Script SHA-256 | Exit | Secs | Supports which claims |')
[void]$idx.AppendLine('|---|---|---|---|---|---|')
foreach ($r in $records) {
    [void]$idx.AppendLine("| ``$($r.Output)`` | ``$($r.Script)`` | ``$($r.Sha256.Substring(0,[Math]::Min(16,$r.Sha256.Length)))...`` | $($r.Exit) | $($r.Seconds) | $($r.Supports) |")
}
[void]$idx.AppendLine('')
[void]$idx.AppendLine('## Verifying this bundle has not been altered')
[void]$idx.AppendLine('')
[void]$idx.AppendLine('```powershell')
[void]$idx.AppendLine('Get-Content MANIFEST.sha256 | ForEach-Object {')
[void]$idx.AppendLine('  $h,$f = $_ -split "  ",2')
[void]$idx.AppendLine('  $a = (-join ([System.Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::ReadAllBytes($f)) | ForEach-Object { $_.ToString(''X2'') })).ToLower()')
[void]$idx.AppendLine('  "{0}  {1}" -f $(if($a -eq $h){"OK  "}else{"FAIL"}), $f')
[void]$idx.AppendLine('}')
[void]$idx.AppendLine('```')
[void]$idx.AppendLine('')
[void]$idx.AppendLine('## Reproducing this on your own machine')
[void]$idx.AppendLine('')
[void]$idx.AppendLine('Copy the repository, then run `READ-ONLY-verification\Collect-Evidence.ps1`. Your figures **will**')
[void]$idx.AppendLine('differ - different hardware, different installed software, different Windows')
[void]$idx.AppendLine('build. What should reproduce is the method and the shape of the findings:')
[void]$idx.AppendLine('that trigger-start services outnumber running ones, that Delivery Optimization')
[void]$idx.AppendLine('defaults to peer sharing, that the visual-effects layers are independent of one')
[void]$idx.AppendLine('another. If a claim in FINDINGS.md does not reproduce in kind on a comparable')
[void]$idx.AppendLine('machine, that is a defect worth reporting.')
if ($Anonymise) {
    [void]$idx.AppendLine('')
    [void]$idx.AppendLine('## Anonymised')
    [void]$idx.AppendLine('')
    [void]$idx.AppendLine('This bundle was collected with `-Anonymise`. The computer name, the user name')
    [void]$idx.AppendLine('and the user profile path were replaced with `<HOST>`, `<USER>` and')
    [void]$idx.AppendLine('`C:\\Users\\<USER>` throughout **before** the hash manifest was written, so the')
    [void]$idx.AppendLine('manifest below still verifies against these files.')
    [void]$idx.AppendLine('')
    [void]$idx.AppendLine('That substitution is textual, not a guarantee of anonymity. Installed software')
    [void]$idx.AppendLine('names, third-party paths and the service inventory are deliberately left intact,')
    [void]$idx.AppendLine('because removing them would destroy the evidence this bundle exists to provide.')
    [void]$idx.AppendLine('Read it before publishing it.')
}
(Protect-Identifiers $idx.ToString()) | Set-Content (Join-Path $bundle 'INDEX.md') -Encoding UTF8

# --------------------------------------------------------------- manifest ---
$manifest = New-Object System.Text.StringBuilder
Get-ChildItem $bundle -Recurse -File | Where-Object { $_.Name -ne 'MANIFEST.sha256' } |
    Sort-Object FullName | ForEach-Object {
        $rel = $_.FullName.Substring($bundle.Length + 1)
        [void]$manifest.AppendLine("$(FileHash256 $_.FullName)  $rel")
    }
$manifest.ToString().TrimEnd() | Set-Content (Join-Path $bundle 'MANIFEST.sha256') -Encoding UTF8

Write-Host ('-' * 78)
Write-Host ("  bundle written : {0}" -f $bundle)
Write-Host ("  artifacts      : {0} probe outputs, {1} snapshots" -f $records.Count, $snapCount)
Write-Host ("  index          : INDEX.md")
Write-Host ("  integrity      : MANIFEST.sha256")
Write-Host ''
