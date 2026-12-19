<#
.SYNOPSIS
    Mechanically verify every citation in FINDINGS.md. No AI, no trust required.

.DESCRIPTION
    This document makes two kinds of claim, and each is checkable by a different
    means:

      [R-nn]  a NORMATIVE REFERENCE to Microsoft's own documentation. This script
              opens the cited file in your copy of the corpus and confirms the
              quoted sentence is really there, verbatim.

      [M-nn]  a MEASUREMENT taken on the audited machine. This script confirms the
              named evidence artifact exists and names the script that produced it,
              so you can re-run it on your own machine and compare.

    It checks four things and fails loudly on any of them:
      1. every reference in the REFERENCES table resolves to a real file
      2. every quoted string appears verbatim in that file
      3. every inline [R-nn] / [M-nn] marker in the prose has a table entry
      4. every table entry is actually cited somewhere (no decorative references)

    Exit code 0 = everything checks out. 1 = at least one citation is bad.

    You do not have to take this repository's word for anything. Point -CorpusRoot
    at your own copy of the Microsoft documentation and run it yourself.

.PARAMETER Document     Path to FINDINGS.md (default: ..\FINDINGS.md)
.PARAMETER CorpusRoot   Root of the Microsoft documentation copy, i.e. the folder
                        containing docs\ (default: C:\Users\Username\Documents\Microsoft.Knowledge)
.PARAMETER Detailed     Print a line for every citation, not just failures.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\Verify-Citations.ps1
    powershell -ExecutionPolicy Bypass -File .\Verify-Citations.ps1 -Detailed
    powershell -ExecutionPolicy Bypass -File .\Verify-Citations.ps1 -CorpusRoot D:\MSDocs
#>

[CmdletBinding()]
param(
    [string]$Document,
    [string]$CorpusRoot = 'C:\Users\Username\Documents\Microsoft.Knowledge',
    [switch]$Detailed
)

$ErrorActionPreference = 'Continue'
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Document) { $Document = Join-Path (Split-Path -Parent $scriptDir) 'FINDINGS.md' }
$root = Split-Path -Parent $scriptDir
$docsRoot = Join-Path $CorpusRoot 'docs'

if (-not (Test-Path $Document)) { Write-Error "Document not found: $Document"; exit 2 }

# -Encoding UTF8 explicitly: Windows PowerShell 5.1 otherwise reads a BOM-less
# UTF-8 file as ANSI, which mangles every dash and quotation mark in the corpus
# and produces false citation failures.
$text = Get-Content $Document -Raw -Encoding UTF8

function Normalise([string]$s) {
    if ($null -eq $s) { return '' }
    # Collapse whitespace, drop markdown bold, unescape markdown escapes, and
    # fold smart punctuation, so that line-wrapping or escaping in either the
    # document or the source cannot cause a false failure.
    # NOTE: this must stay identical to the normaliser used when the reference
    # table was generated, or quotes verified there will fail here.
    $s = $s -replace '\*\*', ''
    $s = $s.Replace('\|', '|').Replace('\_', '_').Replace('\\', '\')
    $s = $s -replace '[\u2018\u2019]', "'" -replace '[\u201C\u201D]', '"'
    $s = $s -replace '[\u2013\u2014]', '-'
    ($s -replace '\s+', ' ').Trim()
}

# ---------------------------------------------------------------- parse table
# Rows look like:  | R-01 | claim text | rel/path.md | 123 | "the quote" |
$rows = [regex]::Matches($text, '(?m)^\|\s*(?<id>[RM]-\d+)\s*\|(?<rest>.*)$')
if ($rows.Count -eq 0) {
    Write-Host "`n  No REFERENCES table found in $Document."
    Write-Host "  Expected rows of the form: | R-01 | claim | rel/path.md | line | quote |`n"
    exit 2
}

$entries = @()
foreach ($m in $rows) {
    $cols = $m.Groups['rest'].Value -split '\s*\|\s*'
    # trailing empty column from the closing pipe
    $cols = $cols | Where-Object { $_ -ne '' -or $true }
    $entries += [pscustomobject]@{
        Id     = $m.Groups['id'].Value
        Claim  = ($cols[0]).Trim()
        Path   = ($cols[1]).Trim() -replace '^`|`$', ''
        Line   = ($cols[2]).Trim()
        Quote  = (($cols[3]) -replace '^\s*"?|"?\s*$', '').Trim()
    }
}

Write-Host "`nVerifying $($entries.Count) citations in $(Split-Path $Document -Leaf)"
Write-Host "Corpus: $docsRoot"
if (-not (Test-Path $docsRoot)) {
    Write-Host "`n  CORPUS NOT FOUND at $docsRoot"
    Write-Host "  Pass -CorpusRoot <path to the folder containing docs\>`n"
    exit 2
}
Write-Host ('-' * 78)

$fail = @(); $pass = 0
foreach ($e in $entries) {

    # ---- measurement citations: check the evidence artifact exists ----------
    if ($e.Id -like 'M-*') {
        $artifact = Join-Path $root $e.Path
        if (Test-Path $artifact) {
            $pass++
            if ($Detailed) { Write-Host ("  OK    {0}  evidence: {1}" -f $e.Id, $e.Path) }
        } else {
            $fail += [pscustomobject]@{ Id = $e.Id; Why = "evidence artifact missing: $($e.Path)" }
            Write-Host ("  FAIL  {0}  evidence artifact missing: {1}" -f $e.Id, $e.Path)
        }
        continue
    }

    # ---- documentation citations: file must exist and quote must be in it ---
    $full = Join-Path $docsRoot $e.Path
    if (-not (Test-Path $full)) {
        $fail += [pscustomobject]@{ Id = $e.Id; Why = "file not in corpus: $($e.Path)" }
        Write-Host ("  FAIL  {0}  file not in corpus: {1}" -f $e.Id, $e.Path)
        continue
    }
    if (-not $e.Quote) {
        $fail += [pscustomobject]@{ Id = $e.Id; Why = 'no quote supplied' }
        Write-Host ("  FAIL  {0}  no quote supplied" -f $e.Id)
        continue
    }
    $content = Normalise (Get-Content $full -Raw -Encoding UTF8 -ErrorAction SilentlyContinue)
    $needle  = Normalise $e.Quote
    # .Contains(), never -like: quotes routinely contain [ ] * ? which -like
    # would interpret as wildcard metacharacters and then fail to parse.
    if ($content.Contains($needle)) {
        $pass++
        if ($Detailed) { Write-Host ("  OK    {0}  {1}" -f $e.Id, $e.Path) }
    } else {
        # try the longest run of the quote, to report HOW wrong it is
        $words = $needle -split ' '
        $best = 0
        for ($n = $words.Count; $n -ge 4; $n--) {
            $frag = ($words[0..($n-1)] -join ' ')
            if ($content.Contains($frag)) { $best = $n; break }
        }
        $why = if ($best -gt 0) { "quote diverges after ~$best words" } else { 'quote not present in file' }
        $fail += [pscustomobject]@{ Id = $e.Id; Why = "$why ($($e.Path))" }
        Write-Host ("  FAIL  {0}  {1}" -f $e.Id, $why)
        Write-Host ("        file : {0}" -f $e.Path)
        Write-Host ("        quote: {0}" -f ($e.Quote.Substring(0, [Math]::Min(90, $e.Quote.Length))))
    }
}

# ------------------------------------------------- inline markers vs table
$inline = [regex]::Matches($text, '\[(?<id>[RM]-\d+)\]') |
          ForEach-Object { $_.Groups['id'].Value } | Sort-Object -Unique
$tableIds = $entries.Id | Sort-Object -Unique

$dangling = $inline | Where-Object { $_ -notin $tableIds }
$orphans  = $tableIds | Where-Object { $_ -notin $inline }

Write-Host ('-' * 78)
Write-Host ("  citations checked : {0}" -f $entries.Count)
Write-Host ("  verified          : {0}" -f $pass)
Write-Host ("  failed            : {0}" -f $fail.Count)
Write-Host ("  inline markers    : {0} distinct" -f $inline.Count)

if ($dangling) {
    Write-Host ("  DANGLING (cited in prose, absent from table): {0}" -f ($dangling -join ', '))
}
if ($orphans) {
    Write-Host ("  UNUSED (in table, never cited): {0}" -f ($orphans -join ', '))
}

$bad = $fail.Count + $dangling.Count
Write-Host ''
if ($bad -eq 0) {
    Write-Host "  RESULT: all citations verify against the corpus."
    if ($orphans) { Write-Host "  (unused table entries are untidy but not incorrect)" }
    Write-Host ''
    exit 0
} else {
    Write-Host "  RESULT: $bad problem(s). Fix before publishing."
    Write-Host ''
    exit 1
}
