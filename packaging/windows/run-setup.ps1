# What setup.exe runs after it copied its files: install.ps1 -Setup with the Python and the packages it brought.
#   run-setup.ps1 -App DIR -Version V [-Rules]     make Fieldkit ready in DIR\Fieldkit; DIR\bin gets the word fk
#   run-setup.ps1 -App DIR -Rest                   before setup.exe copies a file: our programs end, Python is free
#   run-setup.ps1 -App DIR -Remove                 take it away; the person's own folders (state, local) stay
# An update moves the old copy aside, makes the new one and moves the person's folders into it. When the new one cannot
# be made, the old one goes back. Exit 0 ready, 1 not (DIR\setup.log says why).
param([Parameter(Mandatory)][string]$App, [string]$Version = '', [switch]$Rules, [switch]$Rest, [switch]$Remove)
$ErrorActionPreference = 'Stop'
$folder = Join-Path $App 'Fieldkit'
$before = Join-Path $App 'Fieldkit.before'
$bin = Join-Path $App 'bin'
$python = Join-Path $folder '.venv\Scripts\python.exe'
$own = @('state', 'local')

function Write-Log([string]$Line) { Add-Content -LiteralPath (Join-Path $App 'setup.log') -Encoding UTF8 -Value $Line }
function Remove-Folder([string]$Path) { if (Test-Path -LiteralPath $Path) { Remove-Item -LiteralPath $Path -Recurse -Force } }
function Restore-Own([string]$Mine, [string]$Place) {
    # The person's folder goes back. What this setup wrote there and the person has not goes with it: the program behind
    # the "Fix blurry icons" entry was lost at the first update of a new computer (2 January 2027).
    $made = "$Place.made"
    if (Test-Path -LiteralPath $Place) { Move-Item -LiteralPath $Place -Destination $made }
    Move-Item -LiteralPath $Mine -Destination $Place
    if (-not (Test-Path -LiteralPath $made)) { return }
    $root = (Get-Item -LiteralPath $made -Force).FullName
    foreach ($file in @(Get-ChildItem -LiteralPath $root -Recurse -Force -File)) {
        $to = Join-Path $Place $file.FullName.Substring($root.Length + 1)
        if (Test-Path -LiteralPath $to) { continue }
        New-Item -ItemType Directory -Force -Path (Split-Path $to) | Out-Null
        Move-Item -LiteralPath $file.FullName -Destination $to
    }
    Remove-Folder $made
}
function Invoke-Fieldkit([string[]]$Words) {
    $ErrorActionPreference = 'Continue'      # in 5.1 a line on the error stream would stop the script
    Push-Location -LiteralPath $folder
    try { & $python -m fieldkit @Words 2>&1 | ForEach-Object { Write-Log "$_" } } finally { Pop-Location }
}
function Move-Free([string]$From, [string]$To) {
    # Windows does not move a folder while a program works in it (one that only was started from it may go on), and a timer can start ours again at any moment. So: end
    # them, move, and again when one came in between. Five times: a round of ours starts at most every 5 minutes.
    for ($try = 1; ; $try++) {
        if (Test-Path -LiteralPath $python) { Invoke-Fieldkit @('portable', 'rest') }
        try { Move-Item -LiteralPath $From -Destination $To; return }
        catch { Write-Log "try ${try}: $From is in use ($_)"; if ($try -ge 5) { throw } }
        Start-Sleep -Seconds 1
    }
}
function Set-UserPath([scriptblock]$Change) {
    # The text is read and written unexpanded, so another program's %NAME% in it stays as it is.
    $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Environment')
    try {
        $now = "$($key.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames))"
        $new = (& $Change @($now -split ';' | Where-Object { $_ })) -join ';'
        if ($new -ne $now) { $key.SetValue('Path', $new, [Microsoft.Win32.RegistryValueKind]::ExpandString) }
    } finally { $key.Dispose() }
}
function Move-OlderAside {
    # A new install is never hidden by an old copy: another fk on the PATH gets a new ending, nothing is deleted.
    foreach ($dir in @($env:Path -split ';' | Where-Object { $_ } | Select-Object -Unique)) {
        if ($dir.TrimEnd('\') -ieq $bin) { continue }
        foreach ($name in 'fk.exe', 'fieldkit.exe') {
            $old = Join-Path $dir $name
            if (Test-Path -LiteralPath $old -PathType Leaf) {
                try { Move-Item -LiteralPath $old -Destination "$old.replaced-by-$Version" -Force; Write-Log "moved an older copy aside: $old" }
                catch { Write-Log "could not move an older copy aside: $old ($_)" }
            }
        }
    }
}

if ($Rest) {
    # An update failed on a new computer because the watchers held the Python it replaces (2 January 2027).
    $theirs = Join-Path $App 'python'
    if (-not (Test-Path -LiteralPath $theirs)) { exit 0 }
    # A window left open goes on with the old Python, beside the new one. The next setup or the uninstall takes it out.
    try {
        Get-ChildItem -LiteralPath $App -Directory -Filter 'python.old*' | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
        if (Test-Path -LiteralPath "$theirs.old") { Move-Item -LiteralPath "$theirs.old" -Destination "$theirs.old-$(Get-Date -Format yyyyMMddHHmmss)" }
        Move-Free $theirs "$theirs.old"
        exit 0
    } catch { Write-Log "STOPPED: $_"; exit 1 }
}
if ($Remove) {
    if (Test-Path -LiteralPath $python) {
        foreach ($undo in @(@('portable', 'remove'), @('find', '--shortcut', '--remove'), @('rules', 'uninstall'))) { Invoke-Fieldkit $undo }
    }
    Set-UserPath { param($dirs) $dirs | Where-Object { $_.TrimEnd('\') -ine $bin } }
    if (Test-Path -LiteralPath (Join-Path $folder 'fieldkit\core\doctor.py')) {
        Get-ChildItem -LiteralPath $folder -Force | Where-Object { $own -notcontains $_.Name } |
            ForEach-Object { Remove-Item -LiteralPath $_.FullName -Recurse -Force -ErrorAction SilentlyContinue }
        $files = Get-ChildItem -LiteralPath $folder -Recurse -Force -File -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $files) { Remove-Folder $folder }
    }
    exit 0
}

Set-Content -LiteralPath (Join-Path $App 'setup.log') -Encoding UTF8 -Value "Fieldkit $Version, $(Get-Date -Format s)"
try {
    if (Test-Path -LiteralPath $before) { throw "$before is left from a setup that broke off. Your files are in it; move it away and start again" }
    if (Test-Path -LiteralPath $folder) {
        Move-Free $folder $before
    }
    $env:FIELDKIT_PYTHON = Join-Path $App 'python\python.exe'
    $env:FIELDKIT_ZIP_URL = ([uri](Join-Path $App 'kit\fieldkit.zip')).AbsoluteUri
    $env:PIP_NO_INDEX = '1'
    $env:PIP_FIND_LINKS = ([uri](Join-Path $App 'kit\wheels')).AbsoluteUri
    $words = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$App\kit\install.ps1`"", '-Setup', '-Target', "`"$folder`"")
    if ($Rules) { $words += '-Rules' } else { $words += '-NoRules' }
    $out = Join-Path $App 'install.out'
    $run = Start-Process -FilePath "$PSHOME\powershell.exe" -ArgumentList $words -Wait -PassThru -NoNewWindow -RedirectStandardOutput $out -RedirectStandardError "$out.err"
    Get-Content -LiteralPath $out, "$out.err" -ErrorAction SilentlyContinue | ForEach-Object { Write-Log $_ }
    Remove-Item -LiteralPath $out, "$out.err" -ErrorAction SilentlyContinue
    if (-not (Test-Path -LiteralPath (Join-Path $folder '.venv\Scripts\fk.exe'))) { throw "install.ps1 ended with $($run.ExitCode)" }
    if ($run.ExitCode -ne 0 -and -not $Rules) { throw "install.ps1 ended with $($run.ExitCode)" }
    if ($run.ExitCode -ne 0) { Write-Log 'Fieldkit is ready, but one part is not in place yet. Later: fk portable apply --machine' }
    if (Test-Path -LiteralPath $before) {
        foreach ($name in $own) {
            $mine = Join-Path $before $name
            if (Test-Path -LiteralPath $mine) { Restore-Own $mine (Join-Path $folder $name) }
        }
        # the way back of each tool that changed this computer stays with the person too
        $old = (Get-Item -LiteralPath $before -Force).FullName
        foreach ($undo in @(Get-ChildItem -LiteralPath (Join-Path $old 'toolbox') -Recurse -Force -Directory -Filter 'backups' -ErrorAction SilentlyContinue)) {
            $to = Join-Path $folder $undo.FullName.Substring($old.Length + 1)
            New-Item -ItemType Directory -Force -Path (Split-Path $to) | Out-Null
            Restore-Own $undo.FullName $to
        }
        Remove-Folder $before
    }
    New-Item -ItemType Directory -Force -Path $bin | Out-Null
    Move-OlderAside
    foreach ($name in 'fk.exe', 'fieldkit.exe') { Copy-Item -LiteralPath (Join-Path $folder ".venv\Scripts\$name") -Destination $bin -Force }
    Set-UserPath { param($dirs) @($dirs | Where-Object { $_.TrimEnd('\') -ine $bin }) + $bin }
    foreach ($used in 'fieldkit.zip', 'wheels') { Remove-Item -LiteralPath (Join-Path $App "kit\$used") -Recurse -Force -ErrorAction SilentlyContinue }   # 30 MB nobody reads again
    exit 0
} catch {
    Write-Log "STOPPED: $_"
    if (Test-Path -LiteralPath $before) {
        if (Test-Path -LiteralPath $folder) { Move-Item -LiteralPath $folder -Destination "$folder.broken-$(Get-Date -Format yyyyMMddHHmmss)" -ErrorAction SilentlyContinue }
        if (-not (Test-Path -LiteralPath $folder)) { Move-Item -LiteralPath $before -Destination $folder }
    }
    exit 1
}
