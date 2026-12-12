# Read only: are folder windows opened in their own process? A crash in one then leaves the desktop standing.
[CmdletBinding()]
param([string]$KeyPath = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced')
$ErrorActionPreference = 'Stop'
$value = (Get-ItemProperty -LiteralPath $KeyPath -Name SeparateProcess -ErrorAction SilentlyContinue).SeparateProcess
if ($value -eq 1) { Write-Output 'ON: folder windows open in their own process.' }
else { Write-Output 'OFF: folder windows share one process with the desktop (the Windows default).' }
exit 0
