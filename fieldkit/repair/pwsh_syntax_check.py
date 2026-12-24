"""PowerShell (.ps1) files with bash written into them (heredoc, `export VAR=`, `$(cmd args)`) or unbalanced
braces/parentheses. The brace count skips comments, here-strings and quoted strings (Kiro's counted `"{0}"`).
When powershell.exe or pwsh is on PATH its own parser is asked too (`--lexical` skips that); a file the real parser
rejects is a finding with the parser's line and message.

    fieldkit repair pwsh-syntax-check PATH... [--lexical] [--json]
Exit: 0 clean, 1 no .ps1 file found, 3 findings.
"""
import argparse
import re
import shutil
import subprocess
from fieldkit import proc as fkproc
from pathlib import Path

from ._common import emit

BASH = [
    (re.compile(r"<<-?\s*['\"]?[A-Za-z_]+['\"]?\s*$", re.M), "bash heredoc (<<EOF) in a PowerShell script"),
    (re.compile(r"(?m)^\s*export\s+[A-Za-z_][A-Za-z0-9_]*="), "bash `export VAR=` in a PowerShell script"),
    (re.compile(r"\$\([a-z][a-z0-9_/-]*\s"), "bash $(cmd args) subshell, not a PowerShell expression"),
]
WORDS = " by their words only: PowerShell itself did not read them"
PARSE = ("$e=$null;$t=$null;[void][System.Management.Automation.Language.Parser]::ParseFile($env:FK_PS1,[ref]$t,[ref]$e);"
         "foreach($x in $e){ '{0}|{1}' -f $x.Extent.StartLineNumber,$x.Message }")


def _blank(m):
    return re.sub(r"[^\n]", " ", m.group(0))


def blank_noncode(text, strings=True):
    """Blank here-strings, block and line comments (and, with strings=True, quoted strings), keeping newlines."""
    text = re.sub(r"@'\r?\n.*?\r?\n'@", _blank, text, flags=re.S)
    text = re.sub(r'@"\r?\n.*?\r?\n"@', _blank, text, flags=re.S)
    text = re.sub(r"<#.*?#>", _blank, text, flags=re.S)
    rx = r"""'(?:[^']|'')*'|"(?:[^"`]|`.|"")*\"|#[^\n]*""" if strings else r"#[^\n]*"
    return re.sub(rx, _blank, text)


def check_source(text):
    issues = []
    scan = blank_noncode(text, strings=False)
    for rx, desc in BASH:
        m = rx.search(scan)
        if m:
            issues.append({"line": scan[:m.start()].count("\n") + 1, "rule": desc})
    code = blank_noncode(text, strings=True)
    for o, c, name in (("{", "}", "braces"), ("(", ")", "parentheses")):
        if code.count(o) != code.count(c):
            issues.append({"line": 0, "rule": f"unbalanced {name}: open={code.count(o)} close={code.count(c)}"})
    return issues


def _powershell(which=None):
    which = which or shutil.which
    return which("pwsh") or which("powershell")


def _files(paths):
    """-> the scripts named, and every .ps1 of a folder named."""
    out = []
    for p in map(Path, paths):
        out += sorted(p.glob("*.ps1")) if p.is_dir() else [p] if p.is_file() else []
    return out


def _ask(exe, path, run):
    """-> (what the parser printed, why it did not finish or "")."""
    import os
    try:
        r = run([exe, "-NoProfile", "-NonInteractive", "-Command", PARSE], capture_output=True, text=True, timeout=60,  # waiter: a stuck PowerShell
                env={**os.environ, "FK_PS1": str(path)})
    except (OSError, subprocess.SubprocessError) as e:
        return "", type(e).__name__
    if r.returncode:
        return "", (r.stderr or "").strip()[:160] or f"exit {r.returncode}"
    return r.stdout or "", ""


def real_parse(path, run=fkproc.run, which=shutil.which):
    """-> list of {line, rule} from the PowerShell parser, [] when clean, None when no PowerShell is installed. A parser
    that did not finish is a finding: nothing was proven about the file."""
    exe = _powershell(which)
    if not exe:
        return None
    text, failed = _ask(exe, path, run)
    if failed:
        return [{"line": 0, "rule": f"not checked: PowerShell did not finish ({failed})"}]
    out = []
    for line in text.splitlines():
        ln, _, msg = line.partition("|")
        if msg:
            out.append({"line": int(ln) if ln.isdigit() else 0, "rule": "parser: " + msg.strip()})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit repair pwsh-syntax-check", description=__doc__.split("\n")[0])
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--lexical", action="store_true", help="do not ask powershell.exe/pwsh")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    files = _files(a.paths)
    if not files:
        emit(a.json, "FAIL", "no .ps1 files found", "pass a .ps1 file or a folder")
        return 1
    results, by = [], "" if not a.lexical and _powershell() else WORDS
    for f in files:
        issues = check_source(f.read_text(encoding="utf-8", errors="replace"))
        if not a.lexical:
            issues += real_parse(f) or []
        results.append({"file": f.name, "issues": issues})
        if issues and not a.json:
            for i in issues:
                print(f"{f.name}:{i['line']}: {i['rule']}")
    bad = [r for r in results if r["issues"]]
    if bad:
        emit(a.json, "FAIL", f"{len(bad)}/{len(files)} PowerShell file(s) have syntax problems", "fix the listed lines", {"results": results})
        return 3
    emit(a.json, "PASS", f"{len(files)} PowerShell file(s) clean{by}", "none", {"results": results, "parser": not by})
    return 0
