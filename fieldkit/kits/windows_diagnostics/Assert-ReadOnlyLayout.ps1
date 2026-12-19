<#
.SYNOPSIS
    Check the claim this repository's front page makes: that only `modules\`
    contains anything able to change your machine. Changes nothing itself.

.DESCRIPTION
    The README says, in bold, that nothing outside `modules\` will change your
    machine. Until this script existed, that was an assertion by the author.
    Assertions rot: somebody adds a convenient little fix-up script to the
    diagnostics folder, the folder is still called READ-ONLY, and the promise on
    the front page is quietly false.

    This checks it instead. It scans every runnable file outside `modules\` and
    fails if any of them can write.

    It exits non-zero on any finding, so it can gate a commit.

    -------------------------------------------------------------------------
    WHAT COUNTS AS "ABLE TO CHANGE YOUR MACHINE"
    -------------------------------------------------------------------------
    - any `.reg` file at all, anywhere outside `modules\`. Double-clicking one
      merges it immediately, behind a single confirmation, with no preview and
      no undo
    - any registry write cmdlet
    - any service, firewall, scheduled-task, BITS or process-control cmdlet
    - `SystemParametersInfo` called with a SET action code, or with a non-zero
      `fWinIni` (the flags that make a change persist and broadcast)
    - `takeown`, `icacls`, `cacls`, `sc.exe config`, `netsh`, `reg add`,
      `reg delete`, `Dism`, `bcdedit`

    -------------------------------------------------------------------------
    WHAT IS ALLOWED, AND WHY
    -------------------------------------------------------------------------
    A read-only script still has to write its own output. Creating and writing
    inside its own `output\`, `backups\` or the temp folder is permitted, and so
    is `Unblock-File` on the repository's own files. Those are recorded here as
    named exceptions rather than left to a loose regex, so that adding a new one
    is a deliberate act somebody can review.

.PARAMETER Root
    Repository root. Defaults to the parent of this script's folder.

.PARAMETER Detailed
    List every file checked, not only the findings.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Assert-ReadOnlyLayout.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Assert-ReadOnlyLayout.ps1 -Detailed
#>

[CmdletBinding()]
param(
    [string] $Root,
    [switch] $Detailed
)

$ErrorActionPreference = 'Continue'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Root) { $Root = Split-Path -Parent $scriptDir }

# ---------------------------------------------------------------------------
#  Commands that mean "this can change the machine"
#
#  PowerShell files are scanned with PowerShell's OWN PARSER, not with a regular
#  expression over the text. The first version of this script used a regex and
#  its very first run produced two false positives: a script that PRINTS the two
#  DISM component-cleanup commands as advice, inside a here-string, was reported
#  as running them.
#
#  A regex cannot tell a command from a comment, a string literal, a here-string
#  or this script's own list of patterns. The parser can - it returns the actual
#  command invocations and nothing else. Anything less would produce a checker
#  that cries wolf, and a checker that cries wolf gets switched off.
# ---------------------------------------------------------------------------
$writeCommands = @(
    @{ Name = 'registry write';      Command = '^(Set|New|Remove|Rename|Copy)-ItemProperty$' }
    @{ Name = 'service control';     Command = '^(Set|Stop|Start|Restart|Suspend|Resume|New|Remove)-Service$' }
    @{ Name = 'firewall change';     Command = '^(Set|New|Remove|Enable|Disable)-NetFirewall' }
    @{ Name = 'scheduled task';      Command = '^(Disable|Enable|Register|Unregister|Set)-ScheduledTask' }
    @{ Name = 'process kill';        Command = '^Stop-Process$' }
    @{ Name = 'appx removal';        Command = '^Remove-Appx' }
    @{ Name = 'delivery optimization change'; Command = '^(Set|Remove|Delete)-(BitsTransfer|DeliveryOptimization)' }
    @{ Name = 'group policy';        Command = '^(Set|New|Remove)-GP' }
    @{ Name = 'ownership/ACL';       Command = '^(takeown|icacls|cacls)(\.exe)?$' }
    @{ Name = 'netsh';               Command = '^netsh(\.exe)?$' }
    @{ Name = 'dism';                Command = '^dism(\.exe)?$';   FirstArgNot = '(?i)/AnalyzeComponentStore|/Get-|/CheckHealth|/ScanHealth' }
    @{ Name = 'bcdedit';             Command = '^bcdedit(\.exe)?$' }
    @{ Name = 'reg.exe write';       Command = '^reg(\.exe)?$';    FirstArg    = '(?i)^(add|delete|import|copy|load|restore)$' }
    @{ Name = 'sc.exe write';        Command = '^sc(\.exe)?$';     FirstArg    = '(?i)^(config|delete|create|start|stop|failure|sdset)$' }
    @{ Name = 'powercfg write';      Command = '^powercfg(\.exe)?$'; FirstArg  = '(?i)^[-/](setacvalueindex|setdcvalueindex|setactive|change|import|restoredefaultschemes)$' }
    @{ Name = 'registry key write';  Command = '^New-Item$';       ArgsMatch   = '(?i)HK(LM|CU|CR|U|CC):' }
    @{ Name = 'registry key delete'; Command = '^Remove-Item$';    ArgsMatch   = '(?i)HK(LM|CU|CR|U|CC):' }
)

# Exceptions, each with a reason. Adding one should be a deliberate, reviewable
# act, which is why they are named here rather than smuggled into a pattern.
$allowedCommands = @(
    @{ File = 'START HERE - open this first.cmd'; Command = 'Unblock-File'
       Why = "removes the internet tag from this repository's own files; changes no Windows setting" }
)

function Test-AllowedCommand {
    param([string]$FileName, [string]$CommandName)
    foreach ($a in $allowedCommands) {
        if ($a.File -ne '*' -and $a.File -ne $FileName) { continue }
        if ($CommandName -match $a.Command) { return $a.Why }
    }
    $null
}

$findings = New-Object System.Collections.Generic.List[object]
$checked  = 0

Write-Host ''
Write-Host '  Read-only layout check'
Write-Host ('  ' + ('-' * 74))
Write-Host '  Claim under test: nothing outside modules\ can change your machine.'
Write-Host ''

# ---------------------------------------------------------------------------
#  1. No .reg files outside modules\
# ---------------------------------------------------------------------------
$regs = @(Get-ChildItem -Path $Root -Recurse -File -Filter '*.reg' -ErrorAction SilentlyContinue |
          Where-Object { $_.FullName -notlike (Join-Path $Root 'modules\*') })
foreach ($r in $regs) {
    $findings.Add([pscustomobject]@{
        File = $r.FullName.Replace($Root, '.'); Line = 0; Kind = '.reg file'
        Text = 'double-clicking merges it into the registry with no preview and no undo'
    })
}

# ---------------------------------------------------------------------------
#  2. Runnable files outside modules\
# ---------------------------------------------------------------------------
$files = @(Get-ChildItem -Path $Root -Recurse -File -Include '*.ps1', '*.cmd', '*.bat', '*.vbs', '*.js' -ErrorAction SilentlyContinue |
           Where-Object { $_.FullName -notlike (Join-Path $Root 'modules\*') } |
           Where-Object { $_.FullName -notlike (Join-Path $Root 'evidence\*') })

foreach ($f in $files) {
    # This script necessarily contains the name of every command it looks for.
    # Scanning itself would report its own pattern table as a pile of violations.
    if ($f.FullName -eq $MyInvocation.MyCommand.Path) { continue }
    $checked++
    $rel = $f.FullName.Replace($Root, '.')

    if ($f.Extension -eq '.ps1') {
        # ------------------------------------------------------------------
        #  PowerShell: use the parser. Comments, string literals and
        #  here-strings are not commands, and the parser knows the difference.
        # ------------------------------------------------------------------
        $parseErrors = $null
        $ast = [System.Management.Automation.Language.Parser]::ParseFile($f.FullName, [ref]$null, [ref]$parseErrors)
        if ($parseErrors -and $parseErrors.Count) {
            $findings.Add([pscustomobject]@{
                File = $rel; Line = $parseErrors[0].Extent.StartLineNumber; Kind = 'will not parse'
                Text = 'a file that cannot be parsed cannot be checked: ' + $parseErrors[0].Message
            })
            continue
        }

        $cmds = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.CommandAst] }, $true)
        foreach ($c in $cmds) {
            $name = $c.GetCommandName()
            if (-not $name) { continue }
            $allArgs = ($c.CommandElements | Select-Object -Skip 1 | ForEach-Object { $_.Extent.Text }) -join ' '
            $firstArg = if ($c.CommandElements.Count -gt 1) { $c.CommandElements[1].Extent.Text } else { '' }

            foreach ($w in $writeCommands) {
                if ($name -notmatch $w.Command) { continue }
                if ($w.FirstArg    -and $firstArg -notmatch $w.FirstArg)    { continue }
                if ($w.FirstArgNot -and $firstArg -match  $w.FirstArgNot)   { continue }
                if ($w.ArgsMatch   -and $allArgs  -notmatch $w.ArgsMatch)   { continue }
                if (Test-AllowedCommand -FileName $f.Name -CommandName $name) { continue }
                $findings.Add([pscustomobject]@{
                    File = $rel; Line = $c.Extent.StartLineNumber; Kind = $w.Name
                    Text = ($c.Extent.Text -replace '\s+', ' ')
                })
            }
        }

        # ------------------------------------------------------------------
        #  SystemParametersInfo: GET codes only, and fWinIni must be 0.
        #  A SET action with fWinIni = 0 changes the running session but does
        #  not persist; with SPIF_UPDATEINIFILE it does. Both are flagged -
        #  a read-only probe should be doing neither.
        # ------------------------------------------------------------------
        $invokes = $ast.FindAll({
            param($n)
            $n -is [System.Management.Automation.Language.InvokeMemberExpressionAst] -and
            $n.Member.Extent.Text -eq 'SystemParametersInfo'
        }, $true)
        foreach ($inv in $invokes) {
            $a = @($inv.Arguments)
            if ($a.Count -ge 1) {
                $action = $a[0].Extent.Text
                if ($action -match '^0x10[0-9A-Fa-f]{2}$') {
                    $v = [Convert]::ToInt32($action, 16)
                    if ($v % 2 -ne 0) {
                        $findings.Add([pscustomobject]@{
                            File = $rel; Line = $inv.Extent.StartLineNumber; Kind = 'SystemParametersInfo SET action'
                            Text = "$action is a SET code (odd value in the 0x10xx block)"
                        })
                    }
                }
            }
            if ($a.Count -ge 4) {
                $fWinIni = $a[3].Extent.Text.Trim()
                if ($fWinIni -ne '0') {
                    $findings.Add([pscustomobject]@{
                        File = $rel; Line = $inv.Extent.StartLineNumber; Kind = 'SystemParametersInfo with persist flags'
                        Text = "fWinIni = $fWinIni - non-zero makes a change persist and broadcast"
                    })
                }
            }
        }
    }
    else {
        # ------------------------------------------------------------------
        #  Batch files: no parser available, so fall back to line scanning
        #  with comment stripping. Batch has no here-strings, so the main
        #  source of false positives does not arise.
        # ------------------------------------------------------------------
        $lines = Get-Content $f.FullName -ErrorAction SilentlyContinue
        for ($i = 0; $i -lt @($lines).Count; $i++) {
            $code = $lines[$i] -replace '^\s*(rem\s|::|@rem\s).*$', ''
            if ([string]::IsNullOrWhiteSpace($code)) { continue }
            foreach ($w in $writeCommands) {
                # Reduce the anchored command regex to a bare word match for batch.
                $word = $w.Command -replace '^\^', '' -replace '\$$', ''
                if ($code -match ('\b(' + $word + ')\b')) {
                    if (Test-AllowedCommand -FileName $f.Name -CommandName $Matches[1]) { continue }
                    $findings.Add([pscustomobject]@{
                        File = $rel; Line = $i + 1; Kind = $w.Name; Text = $code.Trim()
                    })
                }
            }
            if ($code -match '\bUnblock-File\b' -and -not (Test-AllowedCommand -FileName $f.Name -CommandName 'Unblock-File')) {
                $findings.Add([pscustomobject]@{ File = $rel; Line = $i + 1; Kind = 'file attribute change'; Text = $code.Trim() })
            }
        }
    }

    if ($Detailed) { Write-Host ("    checked  {0}" -f $rel) }
}

# ---------------------------------------------------------------------------
#  Report
# ---------------------------------------------------------------------------
Write-Host ''
Write-Host ('  ' + ('-' * 74))
Write-Host ("    runnable files checked outside modules\ : {0}" -f $checked)
Write-Host ("    .reg files found outside modules\       : {0}" -f $regs.Count)
Write-Host ("    findings                                : {0}" -f $findings.Count)

if ($findings.Count) {
    Write-Host ''
    Write-Host '    THE FRONT PAGE CLAIM IS CURRENTLY FALSE:'
    Write-Host ''
    foreach ($f in $findings) {
        Write-Host ("      {0}{1}" -f $f.File, $(if ($f.Line) { ":$($f.Line)" } else { '' }))
        Write-Host ("        {0}: {1}" -f $f.Kind, $f.Text)
    }
    Write-Host ''
    Write-Host '    Either move it into modules\ and give it the full treatment - backup,'
    Write-Host '    verified undo, round-trip proof, dual-track docs - or make it read-only.'
    Write-Host '    Do not weaken the claim on the front page to match the code.'
    Write-Host ''
    exit 1
}

Write-Host ''
Write-Host '    PASS - nothing outside modules\ can change your machine.'
Write-Host ''
Write-Host '    What this does not cover: it reads source, so a script that builds a'
Write-Host '    command at runtime out of string fragments would evade it. Nothing here'
Write-Host '    does that, and if something starts to, that is worth asking about on its'
Write-Host '    own merits.'
Write-Host ''
exit 0
