<#
.SYNOPSIS
    Measure what this machine is actually costing itself right now: CPU, GPU and
    memory, attributed to the processes responsible. Changes nothing.

.DESCRIPTION
    This is the general instrument. It watches the machine for a fixed number of
    seconds and reports how much processor time, graphics-engine time and memory
    were consumed during that window - not a snapshot, a consumption figure.

    Run it twice around any change and you have a before and after. Run it
    several times without changing anything and you have the machine's own
    background wobble, which is the number that decides whether a "before and
    after" difference means anything at all. -Repeats does exactly that and
    prints the wobble as a noise floor.

    It requires no administrator rights and holds nothing open.

    -------------------------------------------------------------------------
    WHAT THE NUMBERS MEAN
    -------------------------------------------------------------------------
      CPU ms   Milliseconds of processor time consumed during the window,
               summed across every core. On a 12-thread laptop, a 20-second
               window contains 240 000 CPU ms in total, so 300 CPU ms is
               about 0.1% of the machine.

      GPU ms   Milliseconds the graphics engines spent executing work for that
               process. Engines run in parallel, so the total across engines
               can legitimately exceed the length of the window.

      RAM MB   Resident memory (working set) at the end of the window.

    -------------------------------------------------------------------------
    HOW TO NOT FOOL YOURSELF
    -------------------------------------------------------------------------
    - Close what you can. A browser rendering a video will drown everything.
    - Stay on mains power. Battery clocks are roughly half of mains clocks on a
      thin laptop, which is far larger than any effect you are trying to see.
    - Do not touch the mouse or keyboard during the window unless the workload
      is meant to. Moving the cursor makes the compositor work.
    - Use -Repeats first, on an unchanged machine, and believe no difference
      that is smaller than the spread it reports.

.PARAMETER Seconds
    Length of each measurement window. Default 20. Shorter than about 10 and the
    counter-read overhead starts to matter; longer is better but slower.

.PARAMETER Label
    Free text stored with the result, e.g. "before" or "animations-off". Used in
    the output file name.

.PARAMETER Watch
    Process names to report individually. Everything else is folded into
    "rest of the machine", which is deliberately shown so you can see how much
    of the reading was nothing to do with what you are measuring.

.PARAMETER Repeats
    Take this many consecutive windows instead of one and report the spread
    between them. This is how you establish the noise floor. Default 1.

.PARAMETER NoFile
    Print the result but do not write anything to disk.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Measure-Performance.ps1
    A single 20-second reading of the idle desktop.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Measure-Performance.ps1 -Repeats 3
    Three readings back to back. The spread between them is the noise floor:
    any before/after difference smaller than this is not a result.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Measure-Performance.ps1 -Seconds 60 -Label before
    A long, low-noise baseline saved as ...before....json.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Measure-Performance.ps1 -Watch dwm,explorer,msedge,msedgewebview2
    Also break out the browser and the web-app host separately.

.NOTES
    Read-only. Uses Win32_PerfRawData_* and the GPU Engine performance counter
    set. See _MeasureLib.ps1 for why cumulative counters are used rather than
    the instantaneous ones Task Manager shows.
#>

[CmdletBinding()]
param(
    [double]   $Seconds = 20,
    [string]   $Label   = 'reading',
    [string[]] $Watch   = @('dwm', 'explorer', 'msedgewebview2', 'SearchHost', 'StartMenuExperienceHost', 'ShellExperienceHost', 'TextInputHost', 'Widgets'),
    [int]      $Repeats = 1,
    [switch]   $NoFile
)

$ErrorActionPreference = 'Continue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

$lib = Join-Path $here '_MeasureLib.ps1'
if (-not (Test-Path $lib)) {
    Write-Host ''
    Write-Host "  Cannot find the measurement library: $lib"
    Write-Host '  This script needs _MeasureLib.ps1 to sit next to it.'
    Write-Host ''
    return
}
. $lib

$envInfo = Get-MeasEnvironment
$stamp   = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'

Write-Host ''
Write-Host '  System measurement - read only, changes nothing'
Write-Host ('  ' + ('-' * 74))
Write-Host ("    machine      : {0}  |  Windows build {1}" -f $envInfo.host, $envInfo.osBuild)
Write-Host ("    processor    : {0}  ({1} cores / {2} threads)" -f $envInfo.cpuName, $envInfo.cpuCores, $envInfo.cpuLogical)
foreach ($g in $envInfo.gpus) {
    Write-Host ("    graphics     : {0}{1}" -f $g.name, $(if ($g.adapterRamMB) { "  ({0} MB reported)" -f $g.adapterRamMB } else { '' }))
}
Write-Host ("    memory       : {0:N0} MB installed" -f $envInfo.ramTotalMB)
Write-Host ("    power        : {0}  |  scheme {1}" -f $envInfo.powerSource, $envInfo.powerScheme)
if ($envInfo.powerSource -eq 'ON BATTERY') {
    Write-Host '    !! on battery - clock speeds are reduced. Do not compare this reading'
    Write-Host '       against one taken on mains.'
}
Write-Host ''
Write-Host ("    window       : {0} x {1} s   label '{2}'" -f $Repeats, $Seconds, $Label)
Write-Host '    Leave the machine alone until this finishes.'
Write-Host ''

$runs = @()
for ($i = 1; $i -le $Repeats; $i++) {
    Write-Host ("    run {0}/{1} ..." -f $i, $Repeats) -NoNewline
    $d = Invoke-MeasPhase -Seconds $Seconds -Label ("{0} #{1}" -f $Label, $i) -Watch $Watch
    $runs += $d
    Write-Host ' done'
}

Write-Host ''
foreach ($r in $runs) {
    Format-MeasDelta -Delta $r | ForEach-Object { Write-Host $_ }
    Write-Host ''
}

# --- noise floor ------------------------------------------------------------
$noise = $null
if ($Repeats -gt 1) {
    Write-Host ('  ' + ('-' * 74))
    Write-Host '    NOISE FLOOR - spread between identical runs'
    Write-Host '    Nothing changed between these runs. Any before/after difference'
    Write-Host '    smaller than the spread below is not a result.'
    Write-Host ''
    # Expressed as a RATE (ms of CPU per second of runtime) so it can be
    # compared directly against the per-second figures Compare-MeasDelta prints.
    $noise = @{}
    foreach ($k in ($runs[0].watched.Keys | Sort-Object)) {
        $vals = @($runs | ForEach-Object { $_.watched[$k].cpuMs / ($_.elapsedMs / 1000.0) })
        $min = ($vals | Measure-Object -Minimum).Minimum
        $max = ($vals | Measure-Object -Maximum).Maximum
        $spread = [math]::Round($max - $min, 2)
        $noise[$k] = $spread
        if ($max -gt 0) {
            Write-Host ("      {0,-26} {1,8:N2} .. {2,-8:N2} spread {3,7:N2} CPU ms/s" -f $k, $min, $max, $spread)
        }
    }
    $sv = @($runs | Where-Object { $null -ne $_.systemCpuBusyMs } | ForEach-Object { $_.systemCpuBusyMs / ($_.elapsedMs / 1000.0) })
    if ($sv.Count -eq $runs.Count -and $sv.Count -gt 1) {
        $smin = ($sv | Measure-Object -Minimum).Minimum
        $smax = ($sv | Measure-Object -Maximum).Maximum
        Write-Host ("      {0,-26} {1,8:N2} .. {2,-8:N2} spread {3,7:N2} CPU ms/s" -f 'whole machine', $smin, $smax, [math]::Round($smax - $smin, 2))
        $noise['_system'] = [math]::Round($smax - $smin, 2)
    }
    Write-Host ''
    $worst = 0.0
    foreach ($k in $noise.Keys) { if ($k -ne '_system' -and $noise[$k] -gt $worst) { $worst = $noise[$k] } }
    Write-Host ("    Largest per-process spread: {0:N2} CPU ms/s. Treat that as the" -f $worst)
    Write-Host '    smallest difference this machine can honestly resolve today.'
    Write-Host ''
}

# --- write it out -----------------------------------------------------------
if (-not $NoFile) {
    $outDir = Join-Path $here 'output'
    if (-not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir -Force | Out-Null }
    $safe = ($Label -replace '[^\w\-\.]', '-')
    $base = Join-Path $outDir ("perf_{0}_{1}" -f $safe, $stamp)

    $doc = [pscustomobject]@{
        schemaVersion = 1
        takenAt       = (Get-Date).ToString('o')
        label         = $Label
        seconds       = $Seconds
        repeats       = $Repeats
        watch         = $Watch
        environment   = $envInfo
        runs          = $runs
        noiseFloorCpuMs = $noise
    }
    $doc | ConvertTo-Json -Depth 8 | Set-Content ($base + '.json') -Encoding UTF8

    $txt = New-Object System.Collections.Generic.List[string]
    $txt.Add("System measurement  $stamp")
    $txt.Add("machine   : $($envInfo.host)  build $($envInfo.osBuild)")
    $txt.Add("processor : $($envInfo.cpuName)  ($($envInfo.cpuLogical) threads)")
    foreach ($g in $envInfo.gpus) { $txt.Add("graphics  : $($g.name)") }
    $txt.Add("power     : $($envInfo.powerSource)  scheme $($envInfo.powerScheme)")
    $txt.Add("window    : $Repeats x $Seconds s   label '$Label'")
    $txt.Add('')
    foreach ($r in $runs) { Format-MeasDelta -Delta $r | ForEach-Object { $txt.Add($_) }; $txt.Add('') }
    $txt | Set-Content ($base + '.txt') -Encoding UTF8

    Write-Host ("    written : {0}.json" -f $base)
    Write-Host ("              {0}.txt"  -f $base)
    Write-Host ''
    Write-Host '    That output folder is excluded from version control - it records this'
    Write-Host '    machine name and its process list.'
}
Write-Host ''
