<#
.SYNOPSIS  Cross-checks the TRUE state of Windows Defender from several angles.
.DESCRIPTION
    Get-MpComputerStatus can report real-time protection "off" while the engine
    (MsMpEng) is still resident and consuming CPU - e.g. when a toggle was set
    but Tamper Protection or platform policy ignores it. This reconciles the
    signals so we act on reality, not on one API's word. Read-only.
#>
$ErrorActionPreference = 'SilentlyContinue'

Write-Host "=== 1. Get-MpComputerStatus ==="
$s = Get-MpComputerStatus
foreach ($f in 'AMRunningMode','RealTimeProtectionEnabled','BehaviorMonitorEnabled',
    'OnAccessProtectionEnabled','IoavProtectionEnabled','AntivirusEnabled',
    'IsTamperProtected','AMServiceEnabled','NISEnabled') {
    Write-Host ("  {0,-30} {1}" -f $f, $s.$f)
}

Write-Host "`n=== 2. Registered AV products (SecurityCenter2) ==="
Get-CimInstance -Namespace root\SecurityCenter2 -ClassName AntiVirusProduct |
    ForEach-Object {
        # productState is a bitmask; 0x1000 in byte[1] => enabled, byte[2] up-to-date
        $hex = '{0:X6}' -f $_.productState
        Write-Host ("  {0}  state=0x{1}  path={2}" -f $_.displayName, $hex, $_.pathToSignedProductExe)
    }

Write-Host "`n=== 3. MsMpEng actual work (CPU seconds since boot) ==="
$m = Get-Process MsMpEng -ErrorAction SilentlyContinue
if ($m) {
    Write-Host ("  PID {0}  CPU {1:N1}s  WS {2:N0} MB  started {3}" -f `
        $m.Id, $m.CPU, ($m.WorkingSet64/1MB), $m.StartTime)
} else { Write-Host "  MsMpEng not running" }

Write-Host "`n=== 4. Policy registry (what a prior tweak may have set) ==="
$paths = @(
    'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender\DisableAntiSpyware',
    'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender\Real-Time Protection\DisableRealtimeMonitoring',
    'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender\Real-Time Protection\DisableBehaviorMonitoring',
    'HKLM:\SOFTWARE\Microsoft\Windows Defender\Features\TamperProtection'
)
foreach ($p in $paths) {
    $leaf = Split-Path $p -Leaf; $parent = Split-Path $p -Parent
    $v = (Get-ItemProperty -Path $parent -Name $leaf -ErrorAction SilentlyContinue).$leaf
    Write-Host ("  {0} = {1}" -f $p, $(if ($null -eq $v) {'<unset>'} else {$v}))
}

Write-Host "`n=== 5. Defender-related services ==="
Get-Service WinDefend,WdNisSvc,Sense,MDCoreSvc,SecurityHealthService -ErrorAction SilentlyContinue |
    Format-Table -AutoSize Name, Status, StartType | Out-String | Write-Host
