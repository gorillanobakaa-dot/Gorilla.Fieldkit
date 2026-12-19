<#
.SYNOPSIS
    How much of the last N days was this machine actually running, actually
    asleep-but-on-the-network, and actually off? Changes nothing.

.DESCRIPTION
    This exists because "the laptop was in a drawer" is not the same statement on
    modern hardware as it used to be, and because getting the number right took
    three attempts, two of which produced confident wrong answers.

    -------------------------------------------------------------------------
    WHY YOU CANNOT JUST ASK FOR UPTIME
    -------------------------------------------------------------------------
    Every obvious method is wrong in a different way:

      Win32_OperatingSystem.LastBootUpTime
        Only the CURRENT boot. Says nothing about the last month.

      System event log IDs 6005 / 6006 (event-log service start / stop)
        These mark boot and clean shutdown. Sleep produces NEITHER, so a laptop
        that was asleep in a bag for four days is counted as fully up for four
        days. On the machine this was written for, this method reported a 24.3%
        duty cycle when the true awake figure was 10.2%.

      Kernel-Power event 42 (entering sleep) / 107 (resuming)
        Correct in principle. On Modern Standby hardware the 42/107 pairs are
        SECONDS apart - they are low-power-idle transitions, not the sleep you
        care about. Differencing them reported zero total sleep across a window
        containing an 86-hour sleep.

      Microsoft-Windows-Power-Troubleshooter, event ID 1
        This one carries explicit SleepTime and WakeTime fields in its event
        data, and they are the real transitions. This is what the script uses.

    -------------------------------------------------------------------------
    WHY IT MATTERS FOR SECURITY, NOT JUST FOR CURIOSITY
    -------------------------------------------------------------------------
    Run `powercfg /a` on a current laptop and you will often find:

        Standby (S0 Low Power Idle) Network Connected

    with S1, S2 and S3 all unavailable. That machine has no traditional sleep
    state. What it has is Modern Standby, and Microsoft's own name for it ends
    in "Network Connected".

    A closed laptop in a drawer on that hardware has not stopped. It is in a
    low-power state, on the network, able to run maintenance and fetch updates,
    until the battery runs out. Any claim of the form "nothing happened, it was
    switched off" needs this checked first.

    This is the same argument this repository makes about trigger-start services
    - that a resting snapshot understates exposure - arriving from a direction
    people do not usually look at.

.PARAMETER Days
    How far back to look. Default 30.

.PARAMETER Since
    Explicit start date instead of -Days, e.g. '2026-08-01'. Useful for matching
    the period a counter elsewhere reports on, such as the Delivery Optimization
    activity monitor.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Probe-PowerState.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Probe-PowerState.ps1 -Since 2026-08-01
    Match the window that Delivery Optimization's activity monitor reports on, so
    that "0 bytes uploaded" can be read against how long the machine was up.

.NOTES
    Read-only. Reads the System event log and calls `powercfg /a`, which only
    reports available sleep states and changes nothing.
#>

[CmdletBinding()]
param(
    [int]      $Days = 30,
    [datetime] $Since
)

$ErrorActionPreference = 'Continue'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$now = Get-Date
if (-not $PSBoundParameters.ContainsKey('Since')) { $Since = $now.AddDays(-$Days) }
$windowHours = ($now - $Since).TotalHours

Write-Host ''
Write-Host '  Power state history - how much of this window was the machine really up?'
Write-Host ('  ' + ('-' * 74))
Write-Host ("    window : {0:yyyy-MM-dd HH:mm} to {1:yyyy-MM-dd HH:mm}   ({2:N1} days)" -f $Since, $now, ($now - $Since).TotalDays)
Write-Host ("    booted : {0}" -f (Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue).LastBootUpTime)

# --- what sleep states does this hardware even have? ------------------------
Write-Host ''
Write-Host '  SLEEP MODEL'
$modernStandby = $false
try {
    # powercfg /a prints TWO sections - available, then not-available with an
    # indented reason under each entry. Filtering line by line puts every state
    # in the "available" list, which is how the first version of this script
    # reported S1, S2, S3 and Hybrid Sleep as available on a machine whose
    # firmware offers none of them. Track which section we are in.
    $avail = & powercfg /a 2>&1 | Out-String
    $inAvailable = $false
    foreach ($line in ($avail -split "`r?`n")) {
        if ($line -match 'following sleep states are available')     { $inAvailable = $true;  continue }
        if ($line -match 'following sleep states are not available') { $inAvailable = $false; continue }
        # State names are indented with spaces; their reasons are indented with a tab.
        if ($line -match "^`t") { continue }
        if ($line -notmatch '^\s{2,}\S') { continue }
        $state = $line.Trim()
        if (-not $state) { continue }
        if ($inAvailable) {
            Write-Host ("    available     : {0}" -f $state)
            if ($state -match 'S0 Low Power Idle') { $modernStandby = $true }
        }
        else {
            Write-Host ("    NOT available : {0}" -f $state)
        }
    }
}
catch { Write-Host '    powercfg /a could not be read' }

if ($modernStandby) {
    Write-Host ''
    Write-Host '    This machine uses Modern Standby (S0 Low Power Idle), and the state name'
    Write-Host '    Windows gives it is "Network Connected".'
    Write-Host ''
    Write-Host '    A closed lid does not mean a stopped machine. It means a low-power'
    Write-Host '    machine that is still on the network, until the battery is gone.'
}

# --- boot to shutdown, from the event log service ---------------------------
#
# Query from well BEFORE the window. A session that started earlier and is still
# running is invisible if you only ask for events inside the window, and its time
# then lands in "fully off". The first version of this script did exactly that
# and reported a machine as 0.0% awake and 89.7% asleep at the same time.
$sessions = New-Object System.Collections.Generic.List[object]
try {
    $ev = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; Id = 6005, 6006; StartTime = $Since.AddDays(-365) } -ErrorAction Stop |
            Sort-Object TimeCreated)
    $start = $null
    foreach ($e in $ev) {
        if ($e.Id -eq 6005) { $start = $e.TimeCreated }
        elseif ($e.Id -eq 6006 -and $start) {
            $sessions.Add([pscustomobject]@{ from = $start; to = $e.TimeCreated; open = $false })
            $start = $null
        }
    }
    if ($start) { $sessions.Add([pscustomobject]@{ from = $start; to = $now; open = $true }) }
}
catch { Write-Host '    could not read boot/shutdown events' }

# Clip every session to the window before any arithmetic.
function Get-OverlapHours {
    param([datetime]$AStart, [datetime]$AEnd, [datetime]$BStart, [datetime]$BEnd)
    $s = if ($AStart -gt $BStart) { $AStart } else { $BStart }
    $e = if ($AEnd   -lt $BEnd)   { $AEnd }   else { $BEnd }
    if ($e -le $s) { return 0.0 }
    ($e - $s).TotalHours
}

$bootShutdownHours = 0.0
foreach ($s in $sessions) {
    $s | Add-Member -NotePropertyName 'inWindow' -NotePropertyValue (Get-OverlapHours $s.from $s.to $Since $now) -Force
    $bootShutdownHours += $s.inWindow
}
$sessionsInWindow = @($sessions | Where-Object { $_.inWindow -gt 0 })

# --- real sleeps, from Power-Troubleshooter ---------------------------------
$sleeps = New-Object System.Collections.Generic.List[object]
try {
    $pt = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-Power-Troubleshooter' } -ErrorAction Stop |
            Sort-Object TimeCreated)
    foreach ($e in $pt) {
        try {
            $x = [xml]$e.ToXml()
            $s = ($x.Event.EventData.Data | Where-Object { $_.Name -eq 'SleepTime' }).'#text'
            $w = ($x.Event.EventData.Data | Where-Object { $_.Name -eq 'WakeTime' }).'#text'
            if (-not $s -or -not $w) { continue }
            $sd = [datetime]$s; $wd = [datetime]$w
            if ($wd -le $Since -or $sd -ge $now) { continue }
            $sleeps.Add([pscustomobject]@{ from = $sd; to = $wd; hours = ($wd - $sd).TotalHours })
        } catch { }
    }
}
catch { Write-Host '    could not read Power-Troubleshooter events' }

# A sleep only counts where it overlaps BOTH the window AND a real session.
# Sleep happens inside a boot-to-shutdown session, so any sleep time outside one
# is time the session data does not cover, and counting it would produce the
# nonsense of a machine more asleep than it was ever on.
$sleepHours = 0.0
foreach ($sl in $sleeps) {
    $counted = 0.0
    foreach ($se in $sessionsInWindow) {
        $a = if ($sl.from -gt $se.from) { $sl.from } else { $se.from }
        $b = if ($sl.to   -lt $se.to)   { $sl.to }   else { $se.to }
        if ($b -gt $a) { $counted += (Get-OverlapHours $a $b $Since $now) }
    }
    $sl | Add-Member -NotePropertyName 'counted' -NotePropertyValue $counted -Force
    $sleepHours += $counted
}

$awakeHours = $bootShutdownHours - $sleepHours
if ($awakeHours -lt 0) { $awakeHours = 0 }
$offHours = $windowHours - $bootShutdownHours
if ($offHours -lt 0) { $offHours = 0 }

# --- report -----------------------------------------------------------------
Write-Host ''
Write-Host '  SESSIONS  (boot to shutdown)'
if ($sessionsInWindow.Count) {
    foreach ($s in $sessionsInWindow) {
        $tail = if ($s.open) { 'still running' } else { '{0:MM-dd HH:mm}' -f $s.to }
        Write-Host ("    {0:yyyy-MM-dd HH:mm} -> {1,-13} {2,8:N1} h in window" -f $s.from, $tail, $s.inWindow)
    }
} else {
    Write-Host '    none in this window - the machine did not boot at all'
}

Write-Host ''
Write-Host '  SLEEPS  (from Power-Troubleshooter, the only source that records the real ones)'
if ($sleeps.Count) {
    foreach ($s in $sleeps) {
        $note = if ($s.counted -lt $s.hours) { '  <- only the part inside a session and the window counts' } else { '' }
        Write-Host ("    {0:yyyy-MM-dd HH:mm} -> {1:MM-dd HH:mm} {2,9:N1} h   counted {3,7:N1} h{4}" -f $s.from, $s.to, $s.hours, $s.counted, $note)
    }
} else {
    Write-Host '    none recorded in this window'
}

Write-Host ''
Write-Host ('  ' + ('=' * 74))
Write-Host '    THE ANSWER'
Write-Host ''
Write-Host ("    {0,-34} {1,9:N1} h   {2,6:N1}%" -f 'genuinely awake', $awakeHours, (100 * $awakeHours / $windowHours))
Write-Host ("    {0,-34} {1,9:N1} h   {2,6:N1}%" -f $(if ($modernStandby) { 'asleep but NETWORK CONNECTED' } else { 'asleep' }), $sleepHours, (100 * $sleepHours / $windowHours))
Write-Host ("    {0,-34} {1,9:N1} h   {2,6:N1}%" -f 'fully off', $offHours, (100 * $offHours / $windowHours))
Write-Host ("    {0,-34} {1,9:N1} h" -f 'window total', $windowHours)
Write-Host ''
Write-Host ("    Naive 'uptime' from boot/shutdown alone would say {0:N1} h ({1:N1}%)," -f $bootShutdownHours, (100 * $bootShutdownHours / $windowHours))
Write-Host ("    overstating awake time by {0:N1} h. That is the sleep it cannot see." -f $sleepHours)

if ($modernStandby -and $sleepHours -gt 0) {
    Write-Host ''
    Write-Host '    Read the middle row carefully before concluding that nothing could have'
    Write-Host '    happened while you were not using this machine. On this hardware, that'
    Write-Host '    time was spent on the network.'
    Write-Host ''
    Write-Host '    THE LIMIT OF THIS READING, STATED PLAINLY:'
    Write-Host ''
    Write-Host '    A sleep record has a start and an end and nothing in between. If the'
    Write-Host '    battery went flat part way through, the machine stopped being on the'
    Write-Host '    network at that moment - and the event log cannot tell you when, because'
    Write-Host '    a flat battery writes nothing. It looks identical to continued standby.'
    Write-Host ''
    Write-Host '    So the middle row is an UPPER BOUND on network-connected time, not a'
    Write-Host '    measurement of it. On a laptop left unplugged for weeks the true figure'
    Write-Host '    is lower, possibly far lower. What the row does establish is that this'
    Write-Host '    time was not spent switched off, which is the claim people actually make'
    Write-Host '    when they say a machine was in a drawer.'
    $longest = ($sleeps | Sort-Object hours -Descending | Select-Object -First 1)
    if ($longest -and $longest.hours -gt 48) {
        Write-Host ''
        Write-Host ("    The longest single sleep here is {0:N1} h ({1:N1} days), {2:yyyy-MM-dd} to {3:yyyy-MM-dd}." -f `
            $longest.hours, ($longest.hours / 24), $longest.from, $longest.to)
        Write-Host '    A sleep of that length on battery almost certainly ended in a flat'
        Write-Host '    battery rather than in continuous standby. Treat it accordingly.'
    }
}
Write-Host ''
