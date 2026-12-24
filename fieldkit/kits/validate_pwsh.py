"""validate-pwsh: syntax-check every PowerShell script in a folder with PowerShell's own parser. Nothing is run.

Exit codes: 0 every script parses, 1 at least one does not (named, with the parser's message),
2 PowerShell is not installed (Linux needs pwsh).
"""
import argparse
import os
import shutil
import sys

from fieldkit import proc as fkproc

# one PowerShell for all files: the paths arrive on standard input, so no path is ever part of the code
PARSE = ("$bad = 0; foreach ($p in @($input)) { $e = $null; "
         "$null = [System.Management.Automation.Language.Parser]::ParseFile($p, [ref]$null, [ref]$e); "
         "if ($e) { $bad = 1; \"[PWSH SYNTAX ERROR] $p\"; $e | ForEach-Object { '  ' + $_.Message } } }; exit $bad")


def scripts(directory):
    for root, dirs, files in os.walk(directory):
        dirs[:] = [d for d in dirs if d not in (".git", ".gemini")]
        for f in files:
            if f.lower().endswith(".ps1"):
                yield os.path.abspath(os.path.join(root, f))


def shell():
    return "powershell" if sys.platform == "win32" else "pwsh"

def validate_pwsh_dir(directory):
    paths = list(scripts(directory))
    if not paths:
        return False
    r = fkproc.run([shell(), "-NoProfile", "-NonInteractive", "-Command", PARSE],
                   input="\n".join(paths), capture_output=True, text=True)
    said = r.stdout.strip()
    if r.returncode and not said:                # PowerShell itself broke: nothing was parsed
        said = f"NOT CHECKED: {shell()} ended with {r.returncode}: {(r.stderr or '').strip()[:400]}"
    print(said or f"{len(paths)} script(s) parse")
    return r.returncode != 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir", help="folder to check, subfolders too")
    a = ap.parse_args(argv)
    if not shutil.which(shell()):
        print(f"{shell()} is not installed, so nothing was checked")
        return 2
    return 1 if validate_pwsh_dir(a.dir) else 0


if __name__ == "__main__":
    sys.exit(main())
