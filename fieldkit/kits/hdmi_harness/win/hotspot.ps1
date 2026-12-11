# Windows Mobile Hotspot controller (WinRT NetworkOperatorTetheringManager).
# Usage: hotspot.ps1 -Action probe|status|start|stop|clients [-Ssid X -Pass Y -Band TwoPointFourGigahertz]
# Output: one JSON object on stdout.
param(
    [string]$Action = "status",
    [string]$Ssid = "",
    [string]$Pass = "",
    [string]$Band = "TwoPointFourGigahertz"
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Networking.Connectivity.NetworkInformation, Windows.Networking.Connectivity, ContentType = WindowsRuntime]
$null = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager, Windows.Networking.NetworkOperators, ContentType = WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$type) {
    $t = $asTaskGeneric.MakeGenericMethod($type).Invoke($null, @($op))
    $t.Wait(60000) | Out-Null
    $t.Result
}
function AwaitAction($op) {
    $m = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' } | Select-Object -First 1
    $t = $m.Invoke($null, @($op)); $t.Wait(60000) | Out-Null
}

$out = [ordered]@{ action = $Action; ok = $false }
try {
    $prof = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
    if (-not $prof) { throw "laptop has no internet connection profile (hotspot needs an upstream connection)" }
    $out.upstream = $prof.ProfileName
    $cap = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::GetTetheringCapabilityFromConnectionProfile($prof)
    $out.capability = [string]$cap
    $m = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($prof)
    $cfg = $m.GetCurrentAccessPointConfiguration()
    $out.bands = @('TwoPointFourGigahertz', 'FiveGigahertz', 'SixGigahertz') | Where-Object {
        try { $cfg.IsBandSupported($_) } catch { $false } }
    $out.auth_kinds = @('Wpa2', 'Wpa3TransitionMode', 'Wpa3') | Where-Object {
        try { $cfg.IsAuthenticationKindSupported($_) } catch { $false } }

    switch ($Action) {
        "start" {
            if ($Ssid) { $cfg.Ssid = $Ssid }
            if ($Pass) { $cfg.Passphrase = $Pass }
            try { $cfg.Band = $Band } catch { $out.band_note = "band not settable: $_" }
            try { $cfg.AuthenticationKind = 'Wpa2' } catch { $out.auth_note = "auth kind not settable (older Windows) - WPA2 is the default" }
            AwaitAction ($m.ConfigureAccessPointAsync($cfg))
            if ($m.TetheringOperationalState -ne 'On') {
                $r = Await ($m.StartTetheringAsync()) ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult])
                $out.start_status = [string]$r.Status
                $out.start_message = $r.AdditionalErrorMessage
            }
        }
        "stop" {
            if ($m.TetheringOperationalState -eq 'On') {
                $r = Await ($m.StopTetheringAsync()) ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult])
                $out.stop_status = [string]$r.Status
            }
        }
    }
    Start-Sleep -Milliseconds 500
    $cfg = $m.GetCurrentAccessPointConfiguration()
    $out.state = [string]$m.TetheringOperationalState
    $out.ssid = $cfg.Ssid
    try { $out.band = [string]$cfg.Band } catch {}
    try { $out.auth = [string]$cfg.AuthenticationKind } catch {}
    $out.client_count = $m.ClientCount
    $out.clients = @($m.GetTetheringClients() | ForEach-Object {
        [ordered]@{ mac = $_.MacAddress; hosts = @($_.HostNames | ForEach-Object { $_.DisplayName }) } })
    $out.ok = $true
} catch {
    $out.error = "$_"
}
$out | ConvertTo-Json -Depth 5 -Compress
