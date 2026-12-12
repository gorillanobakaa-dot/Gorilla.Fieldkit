# Puts SeparateProcess back as the backup recorded it. Exit 0 restored, 4 nothing to undo.
[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$KeyPath = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced',
    [string]$Backup = (Join-Path $env:LOCALAPPDATA 'Fieldkit\win11\explorer-separate.json')
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $Backup)) { Write-Output "No backup at ${Backup}: Fieldkit did not change this. Nothing to do."; exit 4 }
$was = Get-Content -LiteralPath $Backup -Raw | ConvertFrom-Json
if (-not $PSCmdlet.ShouldProcess("$KeyPath SeparateProcess", 'restore')) { exit 0 }
if ($was.existed) { New-ItemProperty -LiteralPath $KeyPath -Name SeparateProcess -PropertyType DWord -Value $was.value -Force | Out-Null }
else { Remove-ItemProperty -LiteralPath $KeyPath -Name SeparateProcess -ErrorAction SilentlyContinue }
Remove-Item -LiteralPath $Backup   # this script's own record
Write-Output 'Restored. It takes effect at your next sign-in.'
exit 0
