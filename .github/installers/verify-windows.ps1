# Installs the Windows setup.exe for real, checks every item of fieldkit/method/installer_checklist.yaml, updates over
# itself, removes it and checks again. Runs on a clean GitHub machine only. Writes {id: true} to $env:FIELDKIT_CHECKS.
$ErrorActionPreference = 'Stop'
$checks = [ordered]@{}
$script:failed = 0
function Mark($id, $ok, $why) {
  if ($ok) { $checks[$id] = $true; Write-Host "PASS $id" } else { $script:failed++; Write-Host "FAIL $id : $why" }
}
$dir = Join-Path $env:LOCALAPPDATA 'Programs\Fieldkit'
$fk = Join-Path $dir 'bin\fk.exe'
$ico = Join-Path $dir 'fieldkit.ico'
$log = Join-Path $dir 'setup.log'
$startLnk = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Fieldkit.lnk'
$deskLnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Fieldkit.lnk'
$uninstKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{B6B0B8B1-3C2C-4D0B-9D53-7E2C5A6C1F42}_is1'
function UserPath { (Get-Item 'HKCU:\Environment').GetValue('Path', '', 'DoNotExpandEnvironmentNames') }
function Test-Shortcut($path) {
  if (-not (Test-Path -LiteralPath $path)) { return $false }
  $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
  return ($lnk.TargetPath -ieq $fk) -and (($lnk.IconLocation -split ',')[0] -ieq $ico)
}
function Install {
  $clock = [Diagnostics.Stopwatch]::StartNew()
  $setup = Start-Process -FilePath $env:FIELDKIT_INSTALLER -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -Wait -PassThru
  if ($setup.ExitCode) { if (Test-Path $log) { Get-Content $log | Out-Host }; throw "the installer ended with $($setup.ExitCode)" }
  Write-Host ("installed in {0:N0} s" -f $clock.Elapsed.TotalSeconds)
}

if (Test-Path -LiteralPath $dir) { throw "$dir exists before the install: this machine is not clean" }
# The computer this is for: no Python and no Git on the PATH, no network, and an older fk in the way.
$old = Join-Path $env:RUNNER_TEMP 'old-copy'
New-Item -ItemType Directory $old | Out-Null
Set-Content (Join-Path $old 'fk.exe') 'old'
$env:Path = "$old;$env:SystemRoot\System32;$env:SystemRoot"
foreach ($name in 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY') { Set-Item "env:$name" 'http://127.0.0.1:9' }
$profileBefore = @(Get-ChildItem -LiteralPath $HOME -Force -Name)

Install
Write-Host ("installer {0:N1} MB, on the disk {1:N0} MB" -f ((Get-Item $env:FIELDKIT_INSTALLER).Length / 1MB),
  ((Get-ChildItem $dir -Recurse -Force -File | Measure-Object Length -Sum).Sum / 1MB))
$added = @(Get-ChildItem -LiteralPath $HOME -Force -Name | Where-Object { $profileBefore -notcontains $_ })
if ($added) { Write-Host "NOTE new in the person's folder: $($added -join ', ')" }
Mark 'install_dir' (Test-Path $fk) "no $fk"
if (-not (Select-String -LiteralPath $log -SimpleMatch "Python used: $dir\python\python.exe" -Quiet)) { throw 'it did not use the Python it brought' }
$said = & $fk --version
if ("$said" -notmatch [regex]::Escape($env:FIELDKIT_VERSION)) { throw "the installed program says '$said'" }
$found = & $fk what shrink a video
if ($LASTEXITCODE -or -not $found) { throw 'the installed program could not search its tools' }
Mark 'start_menu' (Test-Shortcut $startLnk) 'the Start menu entry is missing or wrong'
Mark 'desktop_shortcut' (Test-Shortcut $deskLnk) 'the Desktop shortcut is missing or wrong'
Mark 'on_path' (((UserPath) -split ';') -contains "$dir\bin") 'the word fk is not on the user PATH'
$seen = @("$old;$(UserPath)" -split ';' | Where-Object { $_ } | ForEach-Object { Join-Path ([Environment]::ExpandEnvironmentVariables($_)) 'fk.exe' } |
  Where-Object { Test-Path -LiteralPath $_ } | Select-Object -Unique)
$aside = Test-Path (Join-Path $old "fk.exe.replaced-by-$env:FIELDKIT_VERSION")
Mark 'no_shadow_copy' (($seen.Count -eq 1) -and ($seen[0] -ieq $fk) -and $aside) "found: $($seen -join ', '); old copy aside: $aside"
Mark 'exe_icon' ((Test-Path $ico) -and (Get-Item $ico).Length -gt 10000) 'no icon beside the program'
$entry = Get-ItemProperty -LiteralPath $uninstKey -ErrorAction SilentlyContinue
Mark 'apps_entry' ($entry -and $entry.UninstallString -and $entry.DisplayName -like 'Fieldkit*') 'no entry in Settings > Apps'
$hint = Get-Content -Raw 'packaging/windows/last-page.txt'
$iss = Get-Content -Raw 'packaging/windows/fieldkit.iss'
Mark 'pin_hint' (($hint -match 'Pin to taskbar') -and ($iss -match 'InfoAfterFile=last-page\.txt')) 'the last page does not say how to pin'

# A second install over the first (an update) keeps what the person made.
$mine = Join-Path $dir 'Fieldkit\local\mine.txt'
New-Item -ItemType Directory -Force (Split-Path $mine) | Out-Null
Set-Content $mine 'mine'
Install
if ((Get-Content $mine) -ne 'mine') { throw 'an update lost the file of the person' }
if (Test-Path "$dir\Fieldkit.before") { throw 'an update left the old copy' }

$un = Start-Process -FilePath (Join-Path $dir 'unins000.exe') -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -Wait -PassThru
for ($i = 0; $i -lt 60 -and (Test-Path -LiteralPath $uninstKey); $i++) { Start-Sleep -Milliseconds 500 }
Start-Sleep -Seconds 3
if (-not (Test-Path $mine)) { throw 'the uninstaller deleted the file of the person' }
$left = @($startLnk, $deskLnk, $uninstKey) | Where-Object { Test-Path -LiteralPath $_ }
$left += @(Get-ChildItem -LiteralPath $dir -Recurse -Force -File | Where-Object { $_.FullName -notlike "$dir\Fieldkit\local\*" -and $_.FullName -notlike "$dir\Fieldkit\state\*" } | ForEach-Object FullName)
$onPath = ((UserPath) -split ';') -contains "$dir\bin"
Mark 'uninstall_clean' (($un.ExitCode -eq 0) -and -not $left -and -not $onPath) "left: $(($left | Select-Object -First 10) -join ', '); on PATH: $onPath"
if ($env:FIELDKIT_CHECKS) { $checks | ConvertTo-Json -Compress | Set-Content -LiteralPath $env:FIELDKIT_CHECKS -Encoding ascii }
exit $script:failed
