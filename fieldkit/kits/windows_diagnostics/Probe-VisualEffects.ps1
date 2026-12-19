<#
.SYNOPSIS
    Read-only deep audit of every animation / visual-effect knob on this machine,
    plus what the compositor actually costs right now.

.DESCRIPTION
    The "Adjust for best performance" radio button in sysdm.cpl only writes the
    legacy Explorer/USER32 effect set. It does NOT touch:
      - WinUI / XAML / UWP animations (modern Store + shell apps)
      - WebView2 / Chromium animations (WhatsApp, Start-menu search, Widgets)
      - Acrylic / Mica transparency materials (per-frame GPU blur)
      - DWM thumbnail + Aero Peek work
    So this probe reads all four layers separately.

    Legacy values are read through SystemParametersInfo (P/Invoke) rather than by
    decoding HKCU\Control Panel\Desktop\UserPreferencesMask. The bitmask layout is
    undocumented and shifts between builds; the API is the authoritative source and
    returns what USER32 is really using.

    Modern levers are read from their documented registry values:
      HKCU\Control Panel\Accessibility\ClientAreaAnimation      -> UISettings.AnimationsEnabled
      ...\Themes\Personalize\EnableTransparency                 -> UISettings.AdvancedEffectsEnabled

    Grounding:
      win32/desktop-src/WinAuto/client-area-animation.md
        "The client area animation parameter indicates whether the user wants to
         disable animations in UI elements ... enables you to enable or disable all
         such animations."
      windows-uwp/hub/apps/develop/composition/composition-tailoring.md
        Apps respond to UISettings.AnimationsEnabled and AdvancedEffectsEnabled;
        acrylic falls back to a solid colour when transparency is off. Lists
        Gaussian Blur, Shadow Mask, BackDropBrush, HostBackDropBrush and Layer
        Visual as "high performance impact ... not recommended for low end devices".
      windows-uwp/hub/apps/design/style/acrylic.md
        "Rendering acrylic surfaces is GPU-intensive, which can increase device
         power consumption and shorten battery life."

    Changes nothing. Safe to run any time, elevated or not.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Probe-VisualEffects.ps1
#>

$ErrorActionPreference = 'SilentlyContinue'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$outDir = Join-Path $scriptDir 'output'
if (-not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir -Force | Out-Null }
$stamp = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'

if (-not ('Win32.SPI' -as [type])) {
Add-Type -Namespace Win32 -Name SPI -MemberDefinition @'
    [DllImport("user32.dll", SetLastError=true, CharSet=CharSet.Auto)]
    public static extern bool SystemParametersInfo(uint uiAction, uint uiParam, ref int pvParam, uint fWinIni);
'@
}

# uiAction -> friendly name. GET codes; the SET code is GET+1 for the 0x10xx block.
$SPI_GET = [ordered]@{
    'Menu animation'            = 0x1002
    'Combo box animation'       = 0x1004
    'List box smooth scrolling' = 0x1006
    'Gradient window captions'  = 0x1008
    'Menu fade'                 = 0x1012
    'Selection fade'            = 0x1014
    'Tooltip animation'         = 0x1016
    'Tooltip fade'              = 0x1018
    'Cursor shadow'             = 0x101A
    'Drop shadow (windows)'     = 0x1024
    'UI effects (master)'       = 0x103E
    'Client area animation'     = 0x1042
    'Drag full windows'         = 0x0026
}

function Get-SPI([uint32]$action) {
    $v = 0
    $ok = [Win32.SPI]::SystemParametersInfo($action, 0, [ref]$v, 0)
    if ($ok) { [bool]$v } else { $null }
}

$report = [ordered]@{ stamp = $stamp }

Write-Host "`n=== LAYER 1: legacy USER32 effects (what sysdm.cpl controls) ==="
Write-Host "  read via SystemParametersInfo, not the UserPreferencesMask bitmask`n"
$legacy = [ordered]@{}
foreach ($k in $SPI_GET.Keys) {
    $val = Get-SPI $SPI_GET[$k]
    $legacy[$k] = $val
    $show = if ($null -eq $val) { 'unreadable' } elseif ($val) { 'ON  <- costs cycles' } else { 'off' }
    Write-Host ("  {0,-28} {1}" -f $k, $show)
}
$report.legacy = $legacy

Write-Host "`n=== LAYER 2: modern WinUI / XAML / UWP (what sysdm.cpl does NOT touch) ==="
# AUTHORITATIVE SOURCE = the WinRT UISettings class, because that is literally what
# apps read (composition-tailoring.md tells developers to respond to these two
# properties). Do NOT infer state from the registry here: there is no standalone
# HKCU\Control Panel\Accessibility\ClientAreaAnimation value on this build - the
# effective flag is packed into HKCU\Control Panel\Desktop\UserPreferencesMask,
# whose layout is undocumented. An earlier version of this probe reported
# "unset = ON by default" and was flatly wrong; UISettings proved it.
$animEnabled = $null; $fxEnabled = $null
try {
    [void][Windows.UI.ViewManagement.UISettings,Windows.UI.ViewManagement,ContentType=WindowsRuntime]
    $ui = New-Object Windows.UI.ViewManagement.UISettings
    $animEnabled = [bool]$ui.AnimationsEnabled
    $fxEnabled   = [bool]$ui.AdvancedEffectsEnabled
    Write-Host ("  UISettings.AnimationsEnabled       {0,-6}  <- WinUI/UWP animations; Chromium maps this to prefers-reduced-motion" -f $animEnabled)
    Write-Host ("  UISettings.AdvancedEffectsEnabled  {0,-6}  <- acrylic/Mica blur; False makes them fall back to solid colour" -f $fxEnabled)
} catch {
    Write-Host "  WinRT UISettings unavailable here: $($_.Exception.Message)"
}
$trans = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -Name 'EnableTransparency' -EA SilentlyContinue).EnableTransparency
Write-Host ("  (persisted) EnableTransparency     {0}" -f $(if ($null -eq $trans) {'<unset>'} else {$trans}))
$upm = (Get-ItemProperty 'HKCU:\Control Panel\Desktop' -Name UserPreferencesMask -EA SilentlyContinue).UserPreferencesMask
if ($upm) { Write-Host ("  (persisted) UserPreferencesMask   {0}" -f (($upm | ForEach-Object { $_.ToString('X2') }) -join ' ')) }
$report.modern = @{ AnimationsEnabled = $animEnabled; AdvancedEffectsEnabled = $fxEnabled; EnableTransparency = $trans }

Write-Host "`n=== LAYER 3: shell / Explorer visual effects ==="
$vfx = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects' -Name 'VisualFXSetting' -EA SilentlyContinue).VisualFXSetting
$vfxName = switch ("$vfx") { '0' {'0 = let Windows choose'} '1' {'1 = best appearance'} '2' {'2 = best performance'} '3' {'3 = custom'} default {'<unset>'} }
Write-Host ("  VisualFXSetting            {0}" -f $vfxName)
$adv = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced'
$shell = [ordered]@{}
foreach ($n in 'TaskbarAnimations','ListviewAlphaSelect','ListviewShadow','IconsOnly','ShowInfoTip','ExtendedUIHoverTime') {
    $v = (Get-ItemProperty $adv -Name $n -EA SilentlyContinue).$n
    $shell[$n] = $v
    Write-Host ("  {0,-26} {1}" -f $n, $(if ($null -eq $v) {'<unset>'} else {$v}))
}
$mm = (Get-ItemProperty 'HKCU:\Control Panel\Desktop\WindowMetrics' -Name 'MinAnimate' -EA SilentlyContinue).MinAnimate
$msd = (Get-ItemProperty 'HKCU:\Control Panel\Desktop' -Name 'MenuShowDelay' -EA SilentlyContinue).MenuShowDelay
Write-Host ("  MinAnimate (min/max anim)  {0}" -f $(if ($null -eq $mm) {'<unset>'} else {$mm}))
Write-Host ("  MenuShowDelay              {0} ms" -f $(if ($null -eq $msd) {'<unset>'} else {$msd}))
$report.shell = $shell + @{ VisualFXSetting = $vfx; MinAnimate = $mm; MenuShowDelay = $msd }

Write-Host "`n=== LAYER 4: DWM compositor ==="
Write-Host "  (composition itself is mandatory since Windows 8 - it cannot be turned off)"
$dwmKey = 'HKCU:\Software\Microsoft\Windows\DWM'
$dwm = [ordered]@{}
foreach ($n in 'EnableAeroPeek','AlwaysHibernateThumbnails','ColorPrevalence','EnableWindowColorization','Composition') {
    $v = (Get-ItemProperty $dwmKey -Name $n -EA SilentlyContinue).$n
    $dwm[$n] = $v
    Write-Host ("  {0,-26} {1}" -f $n, $(if ($null -eq $v) {'<unset>'} else {$v}))
}
$report.dwm = $dwm

Write-Host "`n=== WHAT IT COSTS RIGHT NOW ==="
$d = Get-Process dwm -EA SilentlyContinue
if ($d) {
    $cpu = if ($null -ne $d.CPU) { "{0:N1}s CPU since start" -f $d.CPU } else { "CPU time unreadable (protected)" }
    Write-Host ("  dwm.exe                    {0:N0} MB working set, {1}" -f ($d.WorkingSet64/1MB), $cpu)
    $report.dwm_mb = [math]::Round($d.WorkingSet64/1MB,0)
}
# WebView2 apps animate too - they are the ones ClientAreaAnimation reaches via prefers-reduced-motion
$wv = Get-Process msedgewebview2 -EA SilentlyContinue
if ($wv) {
    Write-Host ("  msedgewebview2             {0} processes, {1:N0} MB (each one animates its own web UI)" -f `
        $wv.Count, (($wv | Measure-Object WorkingSet64 -Sum).Sum/1MB))
    $report.webview_count = $wv.Count
}
try {
    $g = Get-Counter '\GPU Engine(*)\Utilization Percentage' -EA Stop
    $busy = $g.CounterSamples | Where-Object CookedValue -gt 0.5 |
            Sort-Object CookedValue -Descending | Select-Object -First 6
    if ($busy) {
        Write-Host "  GPU engines busy right now:"
        foreach ($b in $busy) {
            $eng = if ($b.InstanceName -match 'engtype_(\w+)') { $Matches[1] } else { $b.InstanceName }
            Write-Host ("    {0,6:N1}%  {1}" -f $b.CookedValue, $eng)
        }
    } else { Write-Host "  GPU engines: all essentially idle at this instant" }
} catch { Write-Host "  GPU counters unavailable on this system" }

Write-Host "`n=== VERDICT ==="
$onCount = ($legacy.Values | Where-Object { $_ -eq $true }).Count
$onNames = ($legacy.GetEnumerator() | Where-Object { $_.Value -eq $true } | ForEach-Object { $_.Key }) -join ', '
Write-Host ("  legacy effects still ON     : {0} of {1}" -f $onCount, $legacy.Count)
if ($onCount) { Write-Host ("    -> {0}" -f $onNames) }
Write-Host ("  WinUI/UWP animations        : {0}" -f $(if ($animEnabled -eq $false) {'already disabled'} elseif ($null -eq $animEnabled) {'unknown'} else {'ENABLED - per-frame work in every modern app'}))
Write-Host ("  Acrylic/Mica GPU blur       : {0}" -f $(if ($fxEnabled -eq $false) {'already disabled (materials fall back to solid colour)'} elseif ($null -eq $fxEnabled) {'unknown'} else {'ENABLED - per-frame Gaussian blur on every translucent surface'}))
$shellOn = @()
if ($shell.TaskbarAnimations -eq 1)     { $shellOn += 'TaskbarAnimations' }
if ($shell.ListviewAlphaSelect -eq 1)   { $shellOn += 'ListviewAlphaSelect' }
if ($shell.ListviewShadow -eq 1)        { $shellOn += 'ListviewShadow' }
if ($dwm.EnableAeroPeek -eq 1)          { $shellOn += 'EnableAeroPeek' }
Write-Host ("  shell/DWM extras still ON   : {0}" -f $(if ($shellOn) { $shellOn -join ', ' } else { 'none' }))
Write-Host "`n  Apply the remaining fixes with:  ..\visual-effects\Disable-VisualEffects.ps1"

$json = Join-Path $outDir "visualeffects_$stamp.json"
$report | ConvertTo-Json -Depth 5 | Set-Content $json -Encoding UTF8
Write-Host "`nWrote $json"
