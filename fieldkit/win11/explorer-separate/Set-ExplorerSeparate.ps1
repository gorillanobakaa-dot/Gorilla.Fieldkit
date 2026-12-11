# "Launch folder windows in a separate process": this user only, no administrator, undo with Restore-ExplorerSeparate.ps1.
# Takes effect at the next sign-in or Explorer restart; nothing is restarted here.
# Exit 0 changed (or previewed), 3 no verified backup, 4 already on.
[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$KeyPath = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced',
    [string]$Backup = (Join-Path $env:LOCALAPPDATA 'Fieldkit\win11\explorer-separate.json')
)
$ErrorActionPreference = 'Stop'
$old = (Get-ItemProperty -LiteralPath $KeyPath -Name SeparateProcess -ErrorAction SilentlyContinue).SeparateProcess
if ($old -eq 1) { Write-Output 'Already on. Nothing to do.'; exit 4 }
if (-not $PSCmdlet.ShouldProcess("$KeyPath SeparateProcess", 'set to 1')) { exit 0 }
if (-not (Test-Path -LiteralPath $Backup)) {   # the first backup is the original: never overwritten
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Backup) | Out-Null
    @{ existed = ($null -ne $old); value = $old } | ConvertTo-Json | Set-Content -LiteralPath $Backup -Encoding UTF8
}
try { $null = Get-Content -LiteralPath $Backup -Raw | ConvertFrom-Json }
catch { Write-Output "No verified backup at $Backup. Nothing was changed."; exit 3 }
if (-not (Test-Path -LiteralPath $KeyPath)) { New-Item -Path $KeyPath -Force | Out-Null }
New-ItemProperty -LiteralPath $KeyPath -Name SeparateProcess -PropertyType DWord -Value 1 -Force | Out-Null
Write-Output "ON. It takes effect at your next sign-in. Backup: $Backup"
Write-Output 'Undo: fieldkit win11 run explorer-separate undo'
exit 0
