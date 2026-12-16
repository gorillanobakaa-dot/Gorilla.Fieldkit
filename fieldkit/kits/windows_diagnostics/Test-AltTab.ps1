<#
.SYNOPSIS
    Prove the Alt-Tab task switcher still works, and report every setting this
    project touched that could plausibly affect it.

.DESCRIPTION
    Read-only with respect to configuration: it changes no setting. It DOES
    briefly press Alt+Tab and then cancel with Escape, because the honest way
    to answer "does Alt-Tab still work" is to press Alt-Tab.

    The cancel matters: holding Alt, tapping Tab, checking for the switcher
    window, then sending Escape before releasing Alt means the switch is
    ABANDONED. Your foreground window at the end is the one you started with.

    What it checks:
      1. The settings that actually control the switcher, with their values
         and whether this project set them.
      2. That desktop composition - which draws the switcher's thumbnails -
         is on. Alt-Tab thumbnails come from DWM.
      3. That the shell processes hosting the switcher are alive.
      4. EMPIRICALLY: press Alt+Tab, look for the switcher window, cancel.

.PARAMETER NoPress
    Skip the live keypress test and report settings only.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Test-AltTab.ps1
#>

[CmdletBinding()]
param([switch]$NoPress)

$ErrorActionPreference = 'Continue'

Add-Type -Namespace AltTabProbe -Name Win -MemberDefinition @'
    [DllImport("user32.dll")] public static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr hWnd, System.Text.StringBuilder lpClassName, int nMaxCount);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, System.Text.StringBuilder lpString, int nMaxCount);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern IntPtr GetWindow(IntPtr hWnd, uint uCmd);
    [DllImport("user32.dll")] public static extern IntPtr GetShellWindow();
    [DllImport("user32.dll")] public static extern int GetWindowLong(IntPtr hWnd, int nIndex);
    [DllImport("user32.dll")] public static extern IntPtr FindWindow(string lpClassName, string lpWindowName);
    [DllImport("dwmapi.dll")] public static extern int DwmIsCompositionEnabled(out bool enabled);
'@

function Get-ClassOf {
    param([IntPtr]$h)
    $sb = New-Object System.Text.StringBuilder 256
    [void][AltTabProbe.Win]::GetClassName($h, $sb, 256)
    $sb.ToString()
}

Write-Host ''
Write-Host '  Alt-Tab - does the task switcher still work?'
Write-Host ('  ' + ('-' * 74))

# ---------------------------------------------------------------- 1 -------
Write-Host ''
Write-Host '  1. The settings that actually control the switcher'
$adv = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced'
$dwm = 'HKCU:\Software\Microsoft\Windows\DWM'

$rows = @(
    @{ Path = $adv; Name = 'AltTabSettings';           Ours = $false; Good = { param($v) $null -eq $v -or $v -eq 0 }
       Means = 'unset/0 = the modern Windows 11 switcher. 1 forces the classic one.' }
    @{ Path = $adv; Name = 'MultiTaskingAltTabFilter'; Ours = $false; Good = { param($v) $true }
       Means = 'controls whether Edge tabs appear in the switcher. Cosmetic either way.' }
    @{ Path = $dwm; Name = 'Composition';              Ours = $false; Good = { param($v) $null -eq $v -or $v -eq 1 }
       Means = 'desktop composition. The switcher thumbnails are DWM thumbnails.' }
    @{ Path = $dwm; Name = 'EnableAeroPeek';           Ours = $true;  Good = { param($v) $true }
       Means = 'SET BY THIS PROJECT to 0. Aero Peek is the taskbar "peek at desktop" preview - a DIFFERENT feature from the Alt-Tab switcher.' }
    @{ Path = $adv; Name = 'TaskbarAnimations';        Ours = $true;  Good = { param($v) $true }
       Means = 'SET BY THIS PROJECT to 0. Taskbar button animation only.' }
    @{ Path = $adv; Name = 'DisablePreviewDesktop';    Ours = $false; Good = { param($v) $true }
       Means = 'NOT set by this project - it is absent from module 01''s original-state backup, so it predates us.' }
)
foreach ($r in $rows) {
    $v = (Get-ItemProperty -Path $r.Path -Name $r.Name -ErrorAction SilentlyContinue).($r.Name)
    $shown = if ($null -eq $v) { '<not set>' } else { "$v" }
    $who = if ($r.Ours) { 'THIS PROJECT' } else { 'not ours' }
    $ok = & $r.Good $v
    $mark = if ($ok) { ' ' } else { '!' }
    Write-Host ("    {0} {1,-26} {2,-11} {3,-13}" -f $mark, $r.Name, $shown, $who)
    Write-Host ("        {0}" -f $r.Means)
}

# ---------------------------------------------------------------- 2 -------
Write-Host ''
Write-Host '  2. Desktop composition (draws the switcher thumbnails)'
$comp = $false
[void][AltTabProbe.Win]::DwmIsCompositionEnabled([ref]$comp)
Write-Host ("    DwmIsCompositionEnabled : {0}" -f $comp)
Write-Host ("    dwm.exe running         : {0}" -f [bool](Get-Process dwm -ErrorAction SilentlyContinue))

# ---------------------------------------------------------------- 3 -------
Write-Host ''
Write-Host '  3. Shell processes that host the switcher'
foreach ($n in 'explorer', 'ShellExperienceHost', 'StartMenuExperienceHost') {
    $p = Get-Process -Name $n -ErrorAction SilentlyContinue
    Write-Host ("    {0,-26} {1}" -f $n, $(if ($p) { "running (pid $($p[0].Id))" } else { 'NOT RUNNING' }))
}

# ---------------------------------------------------------------- 4 -------
# -NoPress skips only the keypress, never the profile cross-check below:
# an early return here once hid section 5 entirely.
if ($NoPress) {
    Write-Host ''
    Write-Host '  4. Live keypress test skipped (-NoPress).'
}
else {

Write-Host ''
Write-Host '  4. Live test: pressing Alt+Tab, then CANCELLING with Escape'
Write-Host '     (the switch is abandoned - your foreground window does not change)'

$VK_MENU = 0x12; $VK_TAB = 0x09; $VK_ESCAPE = 0x1B
$KEYEVENTF_KEYUP = 0x2

$before = [AltTabProbe.Win]::GetForegroundWindow()
$beforeClass = Get-ClassOf $before

$switcherSeen = $false
$seenClass = ''
try {
    [AltTabProbe.Win]::keybd_event($VK_MENU, 0, 0, [UIntPtr]::Zero)          # Alt down
    Start-Sleep -Milliseconds 60
    [AltTabProbe.Win]::keybd_event($VK_TAB, 0, 0, [UIntPtr]::Zero)           # Tab down
    [AltTabProbe.Win]::keybd_event($VK_TAB, 0, $KEYEVENTF_KEYUP, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 350                                            # let it draw

    # The Windows 11 switcher is a XAML island window. Look for it by class,
    # and fall back to the historic classes so this still answers on older
    # builds instead of reporting a false failure.
    foreach ($cls in 'XamlExplorerHostIslandWindow', 'MultitaskingViewFrame', 'TaskSwitcherWnd') {
        $h = [AltTabProbe.Win]::FindWindow($cls, $null)
        if ($h -ne [IntPtr]::Zero -and [AltTabProbe.Win]::IsWindowVisible($h)) {
            $switcherSeen = $true; $seenClass = $cls; break
        }
    }
    # Also accept: the foreground window changed to something switcher-shaped.
    if (-not $switcherSeen) {
        $fg = [AltTabProbe.Win]::GetForegroundWindow()
        $fgClass = Get-ClassOf $fg
        if ($fgClass -match 'Xaml|Switch|Multitask') { $switcherSeen = $true; $seenClass = $fgClass }
    }
}
finally {
    # Escape BEFORE releasing Alt cancels the switch.
    [AltTabProbe.Win]::keybd_event($VK_ESCAPE, 0, 0, [UIntPtr]::Zero)
    [AltTabProbe.Win]::keybd_event($VK_ESCAPE, 0, $KEYEVENTF_KEYUP, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 60
    [AltTabProbe.Win]::keybd_event($VK_MENU, 0, $KEYEVENTF_KEYUP, [UIntPtr]::Zero)  # Alt up
    Start-Sleep -Milliseconds 150
}

$after = [AltTabProbe.Win]::GetForegroundWindow()
$afterClass = Get-ClassOf $after

Write-Host ''
if ($switcherSeen) {
    Write-Host ("    RESULT: the task switcher APPEARED (window class '{0}')." -f $seenClass)
    Write-Host '    Alt-Tab works.'
} else {
    Write-Host '    RESULT: the switcher window was NOT detected.'
    Write-Host '    That is not proof it is broken - a remote or headless session, or a'
    Write-Host '    build using a class name not listed here, would also look like this.'
    Write-Host '    Press Alt+Tab yourself before concluding anything.'
}
Write-Host ("    foreground before : {0}" -f $beforeClass)
Write-Host ("    foreground after  : {0}" -f $afterClass)
if ($before -ne $after) {
    # Honest reading of a noisy signal: when this script is run FROM a console,
    # the console window routinely takes focus as the script finishes, so a
    # changed foreground here is usually the terminal, not a committed switch.
    # Only a change to a third, unrelated window would suggest the cancel
    # failed - and even then the cost is one extra Alt-Tab.
    if ($afterClass -match 'CASCADIA|ConsoleWindowClass|PSEUDOCONSOLE') {
        Write-Host '    (focus ended on the console running this script - expected, not a failed cancel)'
    } else {
        Write-Host '    (focus moved; if that was not you, press Alt+Tab once to go back)'
    }
} else {
    Write-Host '    (unchanged - the cancel worked)'
}
}   # end of the live keypress test

# ---------------------------------------------------------------- 5 -------
# The switcher is hosted by the shell, and the services module can disable a
# lot of services. Cross-check the profiles that have NOT been applied yet
# against the services the shell and the switcher actually need, so the answer
# to "will this break Alt-Tab" is checked rather than assumed.
Write-Host ''
Write-Host '  5. Do the service profiles endanger the switcher?'
$profPath = Join-Path (Join-Path (Join-Path (Split-Path -Parent $PSScriptRoot) 'modules') '06-services') 'profiles.json'
if (-not (Test-Path $profPath)) {
    Write-Host '    profiles.json not found - the services module is not installed here.'
}
else {
    # Services the shell, DWM thumbnails and the XAML-island switcher rely on.
    $shellCritical = @(
        'Themes', 'TextInputManagementService', 'CoreMessagingRegistrar',
        'StateRepository', 'TokenBroker', 'DispBrokerDesktopSvc', 'AppXSvc',
        'ClipSVC', 'cbdhsvc', 'UserManager', 'ProfSvc', 'BrokerInfrastructure',
        'SystemEventsBroker', 'camsvc', 'FontCache', 'Appinfo'
    )
    try {
        $doc = Get-Content $profPath -Raw -Encoding UTF8 | ConvertFrom-Json -ErrorAction Stop
        $never = @($doc.never | ForEach-Object { $_.service })
        $bad = 0
        foreach ($t in 'light', 'moderate', 'super') {
            $names = @($doc.profiles.$t.services | ForEach-Object { $_.service })
            $hits = @($shellCritical | Where-Object { $names -contains $_ })
            if ($hits.Count) {
                Write-Host ("    ! {0} would disable shell-critical service(s): {1}" -f $t.ToUpper(), ($hits -join ', '))
                $bad++
            } else {
                Write-Host ("      {0,-9} disables nothing the shell or the switcher needs" -f $t.ToUpper())
            }
        }
        $prot = @($shellCritical | Where-Object { $never -contains $_ })
        Write-Host ("      {0} of {1} shell-critical services are on the never-touch list" -f $prot.Count, $shellCritical.Count)
        $unprot = @($shellCritical | Where-Object { $never -notcontains $_ })
        if ($unprot.Count) {
            Write-Host ("      not on the never-touch list (but also not in any profile): {0}" -f ($unprot -join ', '))
        }
        if ($bad -eq 0) {
            Write-Host '    RESULT: no profile touches a service the task switcher depends on.'
        }
    }
    catch { Write-Host ("    could not read profiles.json: {0}" -f $_.Exception.Message) }
}

Write-Host ''
Write-Host '  Nothing was configured. This script changed no setting.'
Write-Host ''
