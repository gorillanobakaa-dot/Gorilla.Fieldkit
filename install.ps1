# Version: 1.2.0 - updated 26-12-11-15-50
<#
.SYNOPSIS
Install Fieldkit on a Windows computer that has no git: the newest published version, a private Python
environment in the folder, only the lean packages, then `fieldkit doctor --lean`.

.DESCRIPTION
The Windows twin of install.sh. Every download and every install is asked for first (y/N; anything
but y is no, and no stops the script). Nothing is installed outside the target folder: no PATH change,
no scheduled task. What is outside it is asked for first: the "Find with Fieldkit" shortcut on the desktop and in the
Start menu, the Recycle Bin menu entry, the Explorer "separate process" setting (one per-user registry value, with
undo), and the rules for AI coding agents (step 5b, text only). INSTALLED.txt in the folder lists every download and
install with its size, and the step the script stopped at.

Refused: a target folder that already has files, a target under OneDrive (synced to Microsoft's cloud)
(exit 2); a zip with an entry that would land outside the folder, a zip that is not Fieldkit (exit 3).
Exit 0 ready, 2 bad usage, 3 not ready (a no, a failed download, no Python 3.11+, doctor --lean failed).

Runs in Windows PowerShell 5.1 (the one every Windows 10/11 has):
  powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 -Target C:\Users\you\Fieldkit

Environment (the same as install.sh): FIELDKIT_ZIP_URL replaces the GitHub address (a file:// zip is
copied, not downloaded); FIELDKIT_PYTHON names the Python to use; FIELDKIT_SKIP_PIP=1 skips the PyPI step (tests, no network).

.PARAMETER Target
The folder Fieldkit goes into. Created if missing; refused if it has files or is under OneDrive.
.PARAMETER Branch
Take GitHub's zip of this branch instead of the newest published version (no ready audit program in it, no sums to compare with).
.PARAMETER Yes
Answer yes to every question (only for a run you have already read through).
.PARAMETER Setup
For the double-click installer (packaging/windows): yes to every step inside the folder, no to everything outside it.
-Setup -Rules also sets up everything else: the rules and hooks for AI coding agents, the watchers and the menus.
.PARAMETER Rules
The AI agent rules are required: a no at step 5b is then exit 3. Without it a no just leaves them out.
.PARAMETER NoRules
Do not ask about the AI agent rules and do not install them.
.PARAMETER Wheel
Install Fieldkit itself as a wheel (a copy in the environment), not editable, so an agent in a sandbox
(the Antigravity Windows sandbox) can import it without WinError 5; the sandbox is not widened. Taken without a
question when an Antigravity agent (agy) is found. After an update: fieldkit doctor --wheel.
#>
[CmdletBinding()]
param(
    [string]$Target = (Join-Path $env:USERPROFILE 'Fieldkit'),
    [string]$Branch = '',
    [switch]$Yes,
    [switch]$Setup,
    [switch]$Rules,
    [switch]$NoRules,
    [switch]$Wheel
)

$MinPython = [version]'3.11'

function Read-Typed {
    # A person's answer: keys typed before the question are thrown away, and Enter alone asks again.
    try { $Host.UI.RawUI.FlushInputBuffer() } catch { }
    for ($i = 0; $i -lt 20; $i++) {
        $line = Read-Host
        if ($null -eq $line -or $line.Trim()) { return $line }
        Write-Host 'Type y or n, then Enter: ' -NoNewline
    }
    return 'n'
}

function Read-Answer([string]$Question) {
    # y/N. Piped input is read too (tests); end of input is no.
    Write-Host "$Question [y/N] " -NoNewline
    if ($Yes) { Write-Host 'y (-Yes)'; return $true }
    if ($Setup) { Write-Host 'n (-Setup)'; return $false }   # outside the folder: never without the person's own yes
    if ([Console]::IsInputRedirected) { $line = [Console]::In.ReadLine(); Write-Host $line }
    else { $line = Read-Typed }
    return ($null -ne $line) -and ($line.Trim().ToLower() -in @('y', 'yes'))
}

# One question for the whole install (E10 fault 7): Y = every download and install of the steps, n = nothing,
# d = step by step. Questions about things OUTSIDE the folder stay separate. Piped input (a test, a script without
# -Yes) keeps the step-by-step questions unless FIELDKIT_SUMMARY=1.
$script:Bulk = $false
function Read-Step([string]$Question) {
    if ($script:Bulk) { return $true }
    return (Read-Answer $Question)
}

function Read-Choice {
    # 'y' (also an empty line), 'n' or 'd'
    Write-Host 'Install everything? [y = yes / n = no / d = ask me step by step] ' -NoNewline
    if ($Yes -or $Setup) { Write-Host 'y (-Yes)'; return 'y' }
    if ([Console]::IsInputRedirected) { $line = [Console]::In.ReadLine(); Write-Host $line }
    else { $line = Read-Typed }
    if ($null -eq $line) { return 'n' }
    switch -Regex ($line.Trim().ToLower()) { '^(y|yes|)$' { return 'y' } '^d' { return 'd' } default { return 'n' } }
}

function Test-OneDrivePath([string]$Path) {
    # True when the path is in a OneDrive folder: the OneDrive variables, or any folder named OneDrive*
    # ("OneDrive - Company" for work accounts; Documents moved by Known Folder Move lands there too).
    $full = [IO.Path]::GetFullPath($Path).TrimEnd('\') + '\'
    foreach ($name in @('OneDrive', 'OneDriveConsumer', 'OneDriveCommercial')) {
        $root = [Environment]::GetEnvironmentVariable($name)
        if ($root) {
            $r = [IO.Path]::GetFullPath($root).TrimEnd('\') + '\'
            if ($full.StartsWith($r, [StringComparison]::OrdinalIgnoreCase)) { return $true }
        }
    }
    foreach ($part in $full.Split('\')) {
        if ($part -like 'OneDrive*') { return $true }
    }
    return $false
}

function Test-TargetFolder([string]$Path) {
    # $null when the folder may be used, else the reason it is refused.
    if (-not $Path) { return 'no target folder given' }
    if (-not [IO.Path]::IsPathRooted($Path)) { return "the target must be a full path (C:\...), not '$Path'" }
    if (Test-OneDrivePath $Path) {
        return "$Path is under OneDrive: everything there is copied to Microsoft's cloud. Pick a folder outside it, for example $env:USERPROFILE\Fieldkit"
    }
    if (Test-Path -LiteralPath $Path -PathType Leaf) { return "$Path is a file, not a folder" }
    if (Test-Path -LiteralPath $Path -PathType Container) {
        $first = Get-ChildItem -LiteralPath $Path -Force | Select-Object -First 1
        if ($first) { return "$Path already has files ($($first.Name) ...). Pick an empty or new folder; nothing is overwritten" }
    }
    return $null
}

function Get-NewestTag([string]$Releases) {
    # The address of the newest version ends in its name (.../releases/tag/v1.2.3); $null when GitHub does not say.
    $ask = [Net.HttpWebRequest]::Create("$Releases/latest")
    $ask.AllowAutoRedirect = $false
    $ask.UserAgent = 'fieldkit-install'
    try { $said = $ask.GetResponse(); try { $where = $said.Headers['Location'] } finally { $said.Close() } } catch { return $null }
    $tag = "$where".Split('/')[-1]
    if ($tag -match '^v[0-9]+(\.[0-9]+)*$') { return $tag }
    return $null
}

function Get-PublishedSum([string]$Releases, [string]$Tag) {
    # The SHA-256 the version itself publishes for its zip; $null when it cannot be read.
    $web = New-Object Net.WebClient
    $web.Headers.Add('User-Agent', 'fieldkit-install')
    try { $text = $web.DownloadString("$Releases/download/$Tag/SHA256SUMS-$Tag.txt") } catch { return $null } finally { $web.Dispose() }
    foreach ($line in $text.Split("`n")) {
        $part = $line.Trim() -split '\s+\*?'
        if ($part.Count -eq 2 -and $part[1] -eq "fieldkit-$Tag.zip" -and $part[0] -match '^[0-9a-fA-F]{64}$') { return $part[0].ToLower() }
    }
    return $null
}

function Test-ZipFile([string]$Path) {
    # $null when the zip is a Fieldkit zip whose every entry stays inside its one top folder, else the reason.
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    try { $zip = [IO.Compression.ZipFile]::OpenRead($Path) }
    catch { return "$Path is not a readable zip: $($_.Exception.InnerException.Message)" }
    try {
        $tops = @{}
        $hasMain = $false
        foreach ($e in $zip.Entries) {
            $name = $e.FullName.Replace('\', '/')
            if ($name.StartsWith('/') -or $name -match '^[A-Za-z]:' -or ($name.Split('/') -contains '..')) {
                return "the zip has an entry that would land outside the folder: $($e.FullName)"
            }
            $tops[$name.Split('/')[0]] = $true
            if ($name -match '^[^/]+/fieldkit/__main__\.py$') { $hasMain = $true }
        }
        if ($tops.Count -ne 1) { return "the zip has $($tops.Count) top folders; a GitHub zip has one" }
        if (-not $hasMain) { return 'the zip is not Fieldkit: no fieldkit/__main__.py in it' }
        return $null
    } finally { $zip.Dispose() }
}

function Get-LeanPackages([string]$Folder) {
    # The lean set from the unpacked fieldkit/core/requirements.json ('lean' -> 'packages'), not hard-coded.
    $req = Join-Path $Folder 'fieldkit\core\requirements.json'
    if (Test-Path -LiteralPath $req -PathType Leaf) {
        $pk = @((Get-Content -LiteralPath $req -Raw | ConvertFrom-Json).lean.packages)
        if ($pk.Count -gt 0) { return @{ Packages = $pk; From = $req } }
    }
    return $null   # never a list of our own: the zip says what it needs, or the install stops
}

function Invoke-Quiet([scriptblock]$Block) {
    # A native program's output, or $null when it fails. In 5.1 its stderr under ErrorActionPreference Stop
    # is a terminating error, so the probe runs with Continue and its stderr dropped.
    $ErrorActionPreference = 'Continue'
    try { $out = & $Block 2>$null; if ($LASTEXITCODE -eq 0) { return $out } } catch { }
    return $null
}

function Get-PythonCandidates {
    # Full paths only, never PATH: the py launcher, then python.org installs (per user, then for all users).
    # The Microsoft Store alias in WindowsApps is left out: it opens the Store instead of running Python.
    $list = @()
    if ($env:FIELDKIT_PYTHON) { $list += $env:FIELDKIT_PYTHON }      # the Python the double-click installer brings
    foreach ($py in @("$env:SystemRoot\py.exe", "$env:LOCALAPPDATA\Programs\Python\Launcher\py.exe")) {
        if (Test-Path -LiteralPath $py -PathType Leaf) {
            # A launcher can point at a Python that is gone (an old user's folder): its error is a miss, not a stop.
            $exe = Invoke-Quiet { & $py -3 -c 'import sys; print(sys.executable)' }
            if ($exe) { $list += "$exe".Trim() }
        }
    }
    foreach ($root in @("$env:LOCALAPPDATA\Programs\Python", $env:ProgramFiles)) {
        if ($root -and (Test-Path -LiteralPath $root)) {
            $list += Get-ChildItem -LiteralPath $root -Directory -Filter 'Python3*' |
                Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName 'python.exe' }
        }
    }
    return $list
}

function Find-Python([string[]]$Candidates) {
    # The first candidate that exists, is not the Store alias and is Python 3.11 or later: @{Path; Version} or $null.
    # No double quotes in -c code: Windows PowerShell 5.1 strips them on the way to a native program.
    foreach ($c in $Candidates) {
        if (-not $c -or $c -like '*\WindowsApps\*' -or -not (Test-Path -LiteralPath $c -PathType Leaf)) { continue }
        $v = Invoke-Quiet { & $c -c 'import sys; print(*sys.version_info[:3], sep=chr(46))' }
        if (-not $v) { continue }
        try { $ver = [version]"$v".Trim() } catch { continue }
        if ($ver -ge $MinPython) { return @{ Path = $c; Version = "$ver" } }
    }
    return $null
}

function Get-FolderBytes([string]$Path) {
    $sum = (Get-ChildItem -LiteralPath $Path -Recurse -File -Force -ErrorAction SilentlyContinue |
        Measure-Object -Property Length -Sum).Sum
    if ($sum) { return [long]$sum } else { return [long]0 }
}

function Format-Bytes([long]$Bytes) {
    if ($Bytes -ge 1MB) { return ('{0:N1} MB ({1} bytes)' -f ($Bytes / 1MB), $Bytes) }
    return ('{0:N0} KB ({1} bytes)' -f ($Bytes / 1KB), $Bytes)
}

# --- the record: INSTALLED.txt -------------------------------------------------------------------
$script:Record = New-Object System.Collections.Generic.List[string]
$script:RecordReady = $false
$script:RulesWritten = $false

function Add-Record([string]$Line) { $script:Record.Add($Line); Write-Host "  $Line" }
# detail for INSTALLED.txt only: the screen shows one line per step (E10 fault 4)
function Add-Detail([string]$Line) { $script:Record.Add($Line) }

function Save-Record([string]$Outcome) {
    if (-not $script:RecordReady) { return }
    $removeLine = if ($script:RulesWritten) {
        "To remove: first run $Target\.venv\Scripts\python.exe -m fieldkit portable remove, then $Target\.venv\Scripts\python.exe -m fieldkit rules uninstall (from $Target; they take the watchers, menus, hooks and rules out), then delete the folder $Target"
    } else {
        "To remove: delete the folder $Target (nothing outside it was changed; Python itself was already here)"
    }
    $lines = @('Fieldkit, installed by install.ps1 (no git)',
        "Date: $((Get-Date).ToString('yyyy-MM-dd HH:mm:ss zzz'))",
        "Folder: $Target",
        '') + $script:Record + @('',
        $removeLine,
        "Outcome: $Outcome")
    Set-Content -LiteralPath (Join-Path $Target 'INSTALLED.txt') -Value $lines -Encoding UTF8
}

function Stop-Install([string]$Why) {
    Write-Host ''
    Write-Host "STOPPED: $Why"
    Save-Record "not ready: $Why"
    exit 3
}

# Dot-sourced (the test): the functions above only, nothing runs.
if ($MyInvocation.InvocationName -eq '.') { return }

# --- the steps -----------------------------------------------------------------------------------
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # the progress bar slows Invoke-WebRequest tenfold in 5.1

if ($Branch -and $Branch -notmatch '^[A-Za-z0-9._/-]+$') { Write-Host "bad branch name: $Branch"; exit 2 }
try { $Target = [IO.Path]::GetFullPath($Target) } catch { Write-Host "bad target: $Target"; exit 2 }
$why = Test-TargetFolder $Target
if ($why) { Write-Host "REFUSED: $why"; exit 2 }
$ZipUrl = $env:FIELDKIT_ZIP_URL
$releases = $env:FIELDKIT_RELEASES_PAGE      # another address: tests, a mirror
if (-not $releases) { $releases = 'https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/releases' }
$published = -not $ZipUrl -and -not $Branch
if ($published) { $ZipUrl = "$releases/latest" }
elseif (-not $ZipUrl) { $ZipUrl = "https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/archive/refs/heads/$Branch.zip" }
$isFile = $ZipUrl -like 'file:*'

Write-Host 'Fieldkit is a menu that finds the right tool for what you want to do, plus safety rules for AI coding agents.'
Write-Host 'At the end you will have that menu, one command away. It takes about 5 minutes.'
Write-Host "Everything goes into $Target; nothing outside it changes unless you say yes. Each download is asked first."
# --- the one summary: check first, download nothing ---------------------------------------------------
$havePy = Find-Python (Get-PythonCandidates)
$gitExe = Get-Command git -ErrorAction SilentlyContinue
Write-Host ''
Write-Host 'ALREADY ON THIS COMPUTER (not downloaded again)'
if ($havePy) { Write-Host "  ok  Python $($havePy.Version) ($($havePy.Path))" }
if ($gitExe) { Write-Host "  ok  Git ($($gitExe.Source))" }
Write-Host 'WILL DOWNLOAD'
if ($isFile) { Write-Host '  Fieldkit: copied from a file on this computer, nothing downloaded' }
else { Write-Host '  Fieldkit, about 29 MB, from GitHub (GitHub sees this computer''s address)' }
Write-Host '  A few small Python packages from PyPI (PyPI sees the address and the package names)'
Write-Host '  They go into a private environment in the folder, so they never clash with your own Python packages.'
if (-not $havePy) {
    Write-Host 'MISSING OR TOO OLD'
    Write-Host "  Python $MinPython or newer was not found. It can be installed next to any Python you have; yours stays."
}
if ($env:FIELDKIT_SUMMARY -eq '1' -or -not [Console]::IsInputRedirected -or $Yes -or $Setup) {
    $choice = Read-Choice
    if ($choice -eq 'n') { Write-Host 'Nothing was changed.'; exit 3 }
    $script:Bulk = ($choice -eq 'y')
}
if (-not $havePy -and (Read-Answer "Python $MinPython or newer is missing. Install Python 3.12 next to what you have (winget, this user only)?")) {
    $null = Invoke-Quiet { & winget install --id Python.Python.3.12 -e --scope user --silent --accept-package-agreements --accept-source-agreements }
}
$want = $null
$work = Join-Path ([IO.Path]::GetTempPath()) ('fieldkit-install-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
try {
    # 1. the zip
    Write-Host ''
    $zipPath = Join-Path $work 'fieldkit.zip'
    if ($isFile) {
        $src = ([uri]$ZipUrl).LocalPath
        Write-Host "1. Copy the zip from this computer: $src (FIELDKIT_ZIP_URL; nothing downloaded)"
        if (-not (Read-Step '   Copy it?')) { Write-Host 'STOPPED at step 1: nothing was copied or written.'; exit 3 }
        if (-not (Test-Path -LiteralPath $src -PathType Leaf)) { Write-Host "no such zip: $src"; exit 2 }
        Copy-Item -LiteralPath $src -Destination $zipPath
    } else {
        Write-Host "1. Download Fieldkit from GitHub: $ZipUrl"
        Write-Host '   GitHub (Microsoft) sees this computer''s address and the time; nothing else is sent.'
        if (-not (Read-Step '   Download it?')) { Write-Host 'STOPPED at step 1: nothing was downloaded or written.'; exit 3 }
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        if ($published) {
            $tag = Get-NewestTag $releases
            if (-not $tag) { Write-Host "STOPPED at step 1: GitHub did not say which version is the newest ($ZipUrl). Nothing was written; try again later."; exit 3 }
            $want = Get-PublishedSum $releases $tag
            if (-not $want) { Write-Host "STOPPED at step 1: the list of sums of $tag could not be read, so the download could not be checked. Nothing was written; try again later."; exit 3 }
            $ZipUrl = "$releases/download/$tag/fieldkit-$tag.zip"
            Write-Host "   The newest published version is $tag."
        }
        try { Invoke-WebRequest -Uri $ZipUrl -OutFile $zipPath -UseBasicParsing }
        catch { Write-Host "STOPPED at step 1: the download failed: $($_.Exception.Message)"; exit 3 }
    }
    $zipBytes = (Get-Item -LiteralPath $zipPath).Length
    # .NET, not Get-FileHash: a Windows PowerShell 5.1 started from PowerShell 7 inherits its module path and cannot
    # load Get-FileHash (the windows-latest CI runner, 2026-10-23); the hash class is always there
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $fs = [System.IO.File]::OpenRead($zipPath)
    try { $zipHash = (-join ($sha.ComputeHash($fs) | ForEach-Object { $_.ToString('x2') })) } finally { $fs.Dispose(); $sha.Dispose() }
    if ($want -and $zipHash -ne $want) { Write-Host "REFUSED: the download is not the published one (SHA-256 $zipHash, published $want). Nothing was written; run this again."; exit 3 }
    if ($want) { Write-Host "   The download is the published one (SHA-256 $want)." }
    $why = Test-ZipFile $zipPath
    if ($why) { Write-Host "REFUSED: $why"; exit 3 }

    # 2. unpack
    Write-Host ''
    Write-Host "2. Unpack it into $Target ($(Format-Bytes $zipBytes) zip)"
    if (-not (Read-Step '   Unpack it?')) { Write-Host 'STOPPED at step 2: nothing was written.'; exit 3 }
    $stage = Join-Path $work 'unpacked'
    # Expand-Archive on windows-latest uses pwsh 7 which has an incompatible .NET overload; use ZipFile directly
    # (works on PowerShell 5.1 and PowerShell 7 without hitting the broken ExtractToDirectory overload)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($zipPath, $stage)
    $top = Get-ChildItem -LiteralPath $stage -Directory | Select-Object -First 1
    if (-not (Test-Path -LiteralPath $Target)) { New-Item -ItemType Directory -Path $Target | Out-Null }
    Get-ChildItem -LiteralPath $top.FullName -Force | Move-Item -Destination $Target
    $script:RecordReady = $true
    if ($isFile) { Add-Record "Copied (not downloaded): $ZipUrl" } else { Add-Record "Downloaded: $ZipUrl" }
    Add-Detail "  size $(Format-Bytes $zipBytes), sha256 $zipHash"
    Add-Record "Unpacked: $Target, $(Format-Bytes (Get-FolderBytes $Target))"

    # 3. Python
    Write-Host ''
    Write-Host "3. Find Python $MinPython or later (by its full path; PATH is not used)"
    $py = Find-Python (Get-PythonCandidates)
    if (-not $py) {
        Stop-Install "no Python $MinPython or later found (py launcher, $env:LOCALAPPDATA\Programs\Python, $env:ProgramFiles). Install it from python.org, then run this again into a new folder"
    }
    Add-Record "Python used: $($py.Path) ($($py.Version)), already on this computer"
    if (Test-Path -LiteralPath (Join-Path $Target 'fieldkit\core\doctor.py')) {
        # the machine and the way in, for the reader; standard library only, informational (as install.sh)
        Push-Location -LiteralPath $Target
        try { Invoke-Quiet { & $py.Path -m fieldkit.core.doctor --probe } | ForEach-Object { Add-Detail "   $_" } } finally { Pop-Location }
    }
    if (Test-Path -LiteralPath (Join-Path $Target 'fieldkit\desk\install_preflight.py')) {
        # read-only installer preflight before creating .venv or installing packages
        Push-Location -LiteralPath $Target
        try {
            $pf = & $py.Path -m fieldkit.desk.install_preflight --lean --allow-missing-terminal 2>&1
            $pfCode = $LASTEXITCODE
            $pf | ForEach-Object { Add-Detail "   $_" }
            if ($pfCode -ne 0) { $pf | ForEach-Object { Write-Host "   $_" }; Stop-Install "installer preflight exit $pfCode" }
            Write-Host '   This computer is ready for the install.'
        } finally { Pop-Location }
    }

    # 4. the private environment and the lean packages
    $venv = Join-Path $Target '.venv'
    Write-Host ''
    Write-Host "4a. Create a private Python environment in $venv (no download; only this folder changes)"
    if (-not (Read-Step '   Create it?')) { Stop-Install 'at step 4a (your no): no environment was created' }
    & $py.Path -m venv $venv
    if ($LASTEXITCODE -ne 0) { Stop-Install "python -m venv failed (exit $LASTEXITCODE)" }
    $vpy = Join-Path $venv 'Scripts\python.exe'
    Add-Record "Created: $venv, $(Format-Bytes (Get-FolderBytes $venv)) (pip from Python's own copy, nothing downloaded)"

    $lean = Get-LeanPackages $Target
    if (-not $lean) { Stop-Install 'the zip has no lean list (fieldkit\core\requirements.json, lean -> packages): this Fieldkit is older than the no-git install' }
    Write-Host ''
    if ($env:FIELDKIT_SKIP_PIP -eq '1') {
        Add-Record "Skipped (FIELDKIT_SKIP_PIP=1): the lean set $($lean.Packages -join ' ') and Fieldkit itself; nothing downloaded"
    } else {
        Write-Host "4b. Download and install from PyPI (the Python Software Foundation's server): $($lean.Packages -join ' ')"
        Write-Host '    then Fieldkit itself from this folder (pip fetches setuptools to build it, in a throwaway build environment).'
        Write-Host '    PyPI sees this computer''s address and the package names. pip''s own version check is switched off.'
        if (-not (Read-Step '   Download and install them?')) { Stop-Install 'at step 4b (your no): no package was downloaded' }
        $env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
        $env:PIP_NO_INPUT = '1'
        $pipOut = & $vpy -m pip install --quiet --no-cache-dir @($lean.Packages) 2>&1
        $pipCode = $LASTEXITCODE
        $pipOut | ForEach-Object { Add-Detail "   $_" }
        if ($pipCode -ne 0) { $pipOut | ForEach-Object { Write-Host "   $_" } }
        if ($pipCode -ne 0) { Stop-Install "pip install $($lean.Packages -join ' ') failed (exit $LASTEXITCODE)" }
        # an agent in a sandbox may not read this folder through an editable install (WinError 5): where
        # Antigravity is, Fieldkit goes in as a wheel
        $flags = @(); if ($Wheel) { $flags += '--wheel' }
        Push-Location -LiteralPath $Target
        $out = & $vpy -m fieldkit.core.editable $Target @flags
        $code = $LASTEXITCODE
        Pop-Location
        $out | ForEach-Object { Add-Detail "   $_" }
        if ($code -ne 0) { $out | ForEach-Object { Write-Host "   $_" } }
        if ($code -ne 0) { Stop-Install "installing Fieldkit itself failed (exit $code)" }
        $Wheel = @($out) -contains 'mode: wheel'
        Add-Record "Lean list from: $($lean.From)"
        $names = @($lean.Packages | ForEach-Object { ($_ -split '[<>=!~ ;\[]')[0] })
        $sizes = & $vpy -c @'
import importlib.metadata as m, os, sys
for name in sys.argv[1:]:
    d = m.distribution(name)
    files = [f.locate() for f in (d.files or [])]
    print(d.metadata['Name'], d.version, sum(os.path.getsize(p) for p in files if os.path.isfile(p)))
'@ @names
        foreach ($row in $sizes) {
            $n, $v, $b = "$row".Split(' ')
            Add-Record "Downloaded and installed: $n $v from PyPI, $(Format-Bytes ([long]$b)) installed"
        }
        $how = if ($Wheel) { 'as a wheel (a copy; after an update run fieldkit doctor --wheel)' } else { 'editable' }
        Add-Record "Installed: Fieldkit itself, $how from $Target (setuptools downloaded into pip's throwaway build environment, not kept)"
        & $vpy -m fieldkit pycache warm --install-pth | Out-Null   # P9: compile once, keep .pyc writing on
        if ($LASTEXITCODE -ne 0) { Add-Record 'NOT done: the program files were not prepared for a fast start; later: fieldkit pycache warm --install-pth' }
    }

    # 5. the check
    Write-Host ''
    Write-Host '5. fieldkit doctor --lean'
    Push-Location -LiteralPath $Target
    try {
        & $vpy -m fieldkit.compileonce build
        if ($LASTEXITCODE -ne 0) { Stop-Install 'compileonce failed' }
        $docOut = & $vpy -m fieldkit.core.doctor --lean
        $doctor = $LASTEXITCODE
        $docOut | ForEach-Object { Add-Detail "   $_" }
        if ($doctor -ne 0) { $docOut | ForEach-Object { Write-Host "   $_" } } else { Write-Host '   Everything Fieldkit needs to start is here.' }
    } finally { Pop-Location }
    Add-Record "python -m fieldkit.core.doctor --lean: exit $doctor"
    # GitHub repository settings against fieldkit\desk\github-settings.yaml: read only, never stops the install
    if (-not $Setup -and (Test-Path -LiteralPath (Join-Path $Target 'fieldkit\method\shipdoctor.py'))) {
        Push-Location -LiteralPath $Target
        try { Invoke-Quiet { & $vpy -m fieldkit ship doctor --install } | ForEach-Object { Add-Detail "   $_" } } finally { Pop-Location }
    }
    # Voice alerts: every agent here gets the hook that speaks only when there is something new. Never stops the install.
    if (-not $Setup -and (Test-Path -LiteralPath (Join-Path $Target 'fieldkit\voice\hook.py'))) {
        Push-Location -LiteralPath $Target
        try { & $vpy -m fieldkit voice wire --add; if ($LASTEXITCODE -ne 0) { throw "exit $LASTEXITCODE; later: fieldkit voice wire --add" } } catch { Write-Host "   (voice alerts not set up: $_)" } finally { Pop-Location }
    }
    # GitHub speed settings: audit your repositories once per Fieldkit version; ONE screen, ONE saved choice (shown, not quiet). Never stops the install.
    if (-not $Setup -and (Test-Path -LiteralPath (Join-Path $Target 'fieldkit\github\standing.py'))) {
        Push-Location -LiteralPath $Target
        try { & $vpy -m fieldkit github welcome --if-new; if ($LASTEXITCODE -ne 0) { throw "exit $LASTEXITCODE; later: fieldkit github welcome" } } catch { Write-Host "   (GitHub settings audit skipped: $_)" } finally { Pop-Location }
    }

    # 6. optional agent rules and the record
    if ($doctor -ne 0) { Stop-Install "doctor --lean exit $doctor (each MISS row above has its install line)" }
    if (-not $NoRules -and (Test-Path -LiteralPath (Join-Path $Target 'fieldkit\rules.py'))) {
        $rulesHome = if ($env:FIELDKIT_RULES_HOME) { $env:FIELDKIT_RULES_HOME } else { $HOME }
        Write-Host ''
        Write-Host "5b. Set up everything: this is one question for all of it."
        Write-Host "    For the AI coding agents found under $rulesHome (Claude Code, Codex, Gemini, Kiro, Gorilla OpenCode): a short block of text in each agent's own rules file, the guard hooks, the skills and the subagent settings. Your text and settings there stay, with a backup first."
        Write-Host '    For this computer: small watchers that keep work going, the heat down and the Wi-Fi up, and helpers in the right-click menu. Nothing is downloaded. Take it all out again: fieldkit portable remove'
        $addRules = ($Setup -and $Rules) -or (Read-Answer '    Set it up?')
        if (-not $addRules -and $Rules) { Stop-Install 'at step 5b (your no): agent rules were not installed' }
    } else { $addRules = $false }
    if ($addRules) {
        $script:RulesWritten = $true
        Push-Location -LiteralPath $Target
        try {
            & $vpy -m fieldkit.rules install --home $rulesHome
            if ($LASTEXITCODE -ne 0) { Stop-Install "fieldkit rules install exit $LASTEXITCODE" }
            & $vpy -m fieldkit.rules check --home $rulesHome
            if ($LASTEXITCODE -ne 0) { Stop-Install "fieldkit rules check exit $LASTEXITCODE" }
            # G11.32: the guard hooks came with the rules; now the skills and the subagent settings, then the one check
            & $vpy -m fieldkit portable apply --home $rulesHome
            if ($LASTEXITCODE -ne 0) { Stop-Install "fieldkit portable apply exit $LASTEXITCODE (fk portable shows the missing item)" }
        } finally { Pop-Location }
        Add-Record "Agent rules, guard hooks, skills and subagent settings installed and checked under: $rulesHome (backups in state\rules-backup; fk portable checks them again)"
    }
    # The watchers, timers, menus and ready programs of fieldkit\portable\manifest.yaml: the yes of 5b was for them too.
    # Not in a test (no packages) and not when the rules went to another home folder: these belong to this computer.
    $wholeSet = $addRules -and $env:FIELDKIT_SKIP_PIP -ne '1' -and -not $env:FIELDKIT_RULES_HOME
    if ($wholeSet) {
        Push-Location -LiteralPath $Target
        try { & $vpy -m fieldkit portable apply --machine; $set = $LASTEXITCODE } finally { Pop-Location }
        Add-Record 'The watchers, timers, right-click entries and ready programs of this computer (see them: fieldkit portable check --machine; take them out: fieldkit portable remove)'
        if ($set -ne 0) { Write-Host '   One of them is not in place yet (the line with NO above). Fieldkit works without it. Later: fieldkit portable apply --machine' }
    }
    Save-Record 'ready; doctor --lean passed'
    Write-Host ''
    Write-Host "6. Details of every step: $(Join-Path $Target 'INSTALLED.txt')"
    $open = "To search for what you want to do, copy this line, paste it and press Enter: cd '$Target'; & '$vpy' -m fieldkit find"
    if ((Test-Path -LiteralPath (Join-Path $Target 'fieldkit\academic\shortcut.py')) -and $env:FIELDKIT_SKIP_PIP -ne '1' -and
        (Read-Answer 'Put "Find with Fieldkit" on your desktop and in the Start menu?')) {
        Push-Location -LiteralPath $Target
        try { & $vpy -m fieldkit find --shortcut | Out-Null; $made = $LASTEXITCODE -eq 0 } finally { Pop-Location }
        if ($made) {
            $open = 'To search for what you want to do, double-click "Find with Fieldkit" on your desktop.'
            Add-Content -LiteralPath (Join-Path $Target 'INSTALLED.txt') -Encoding UTF8 -Value "Added: the shortcut Find with Fieldkit (desktop, Start menu). Remove: $vpy -m fieldkit find --shortcut --remove (from $Target)"
        }
    }
    if ((Test-Path -LiteralPath (Join-Path $Target 'fieldkit\desk\recyclebin.py')) -and $env:FIELDKIT_SKIP_PIP -ne '1' -and -not $wholeSet -and
        (Read-Answer 'Add "View with Fieldkit" to the Recycle Bin right-click menu (see, preview, copy out or restore chosen items)?')) {
        Push-Location -LiteralPath $Target
        try { & $vpy -m fieldkit recyclebin install-explorer | Out-Null; $menu = $LASTEXITCODE -eq 0 } finally { Pop-Location }
        if ($menu) {
            Add-Content -LiteralPath (Join-Path $Target 'INSTALLED.txt') -Encoding UTF8 -Value "Added: View with Fieldkit on the Recycle Bin right-click menu (this user only). Remove: $vpy -m fieldkit recyclebin uninstall-explorer (from $Target)"
        }
    }
    if ((Test-Path -LiteralPath (Join-Path $Target 'fieldkit\win11\explorer-separate\Set-ExplorerSeparate.ps1')) -and $env:FIELDKIT_SKIP_PIP -ne '1' -and -not $wholeSet -and
        (Read-Answer 'Open folder windows in their own process? If one folder window crashes, your desktop and taskbar then stay. One setting for you only, can be undone, starts at your next sign-in.')) {
        Push-Location -LiteralPath $Target
        try { & $vpy -m fieldkit win11 run explorer-separate apply; $sep = $LASTEXITCODE -eq 0 } finally { Pop-Location }
        if ($sep) {
            Add-Content -LiteralPath (Join-Path $Target 'INSTALLED.txt') -Encoding UTF8 -Value "Changed: folder windows open in their own process (this user only). Undo: $vpy -m fieldkit win11 run explorer-separate undo (from $Target)"
        }
    }
    # Console windows open in Windows Terminal (tabs, Ctrl+click links, readable text). Only while Windows still
    # decides: a choice the user made is kept. Undo: fieldkit default-terminal undo
    if ((-not $Setup -or $Rules) -and (Test-Path -LiteralPath (Join-Path $Target 'fieldkit\method\default_terminal.py')) -and $env:FIELDKIT_SKIP_PIP -ne '1') {
        Push-Location -LiteralPath $Target
        try { $said = & $vpy -m fieldkit.method.default_terminal set wt --if-unset; $wt = $LASTEXITCODE -eq 0 } finally { Pop-Location }
        if ($wt -and "$said" -like 'set to wt*') {
            Add-Content -LiteralPath (Join-Path $Target 'INSTALLED.txt') -Encoding UTF8 -Value "Changed: console windows open in Windows Terminal (this user only). Undo: $vpy -m fieldkit default-terminal undo (from $Target)"
        }
        # G14.31: the clearest font for small windows, only while no font is chosen. Undo: fieldkit default-terminal undo
        Push-Location -LiteralPath $Target
        try { $said = & $vpy -m fieldkit.method.default_terminal font --if-unset; $ok = $LASTEXITCODE -eq 0 } finally { Pop-Location }
        if ($ok -and "$said" -like 'font set to*') {
            Add-Content -LiteralPath (Join-Path $Target 'INSTALLED.txt') -Encoding UTF8 -Value "Changed: Windows Terminal font is Cascadia Mono (this user only). Undo: $vpy -m fieldkit default-terminal undo (from $Target)"
        }
    }
    # The last lines: one plain sentence, the exact command (checked), and the optional PATH offer (E10 fault 3).
    $fk = Join-Path (Split-Path -Parent $vpy) 'fk.exe'
    $fkOk = $false
    if (Test-Path -LiteralPath $fk) {
        # one line on the error stream is an exception here (PowerShell 5.1, Stop): it must not end the install
        try { & $fk --version *> $null; $fkOk = ($LASTEXITCODE -eq 0) } catch { $fkOk = $false }
    }
    Write-Host ''
    Write-Host 'Fieldkit is ready.'
    if ($fkOk) {
        Write-Host 'To open the menu, copy this line, paste it and press Enter:'
        Write-Host "  & '$fk'"
        if (Read-Answer 'Also make "fk" work from any folder (adds the Scripts folder to your own PATH, this user only)?') {
            $scripts = Split-Path -Parent $fk
            $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
            if (-not (($userPath -split ';') -contains $scripts)) {
                [Environment]::SetEnvironmentVariable('Path', (($userPath, $scripts | Where-Object { $_ }) -join ';'), 'User')
            }
            Add-Content -LiteralPath (Join-Path $Target 'INSTALLED.txt') -Encoding UTF8 -Value "Changed: $scripts added to your own PATH (this user only). Undo: remove that folder from Environment Variables."
            Write-Host 'Done. Open a new window, then type: fk'
        }
    } else {
        Write-Host 'To open the menu, copy this line, paste it and press Enter:'
        Write-Host "  cd '$Target'; & '$vpy' -m fieldkit"
    }
    Write-Host $open
    exit 0
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}
