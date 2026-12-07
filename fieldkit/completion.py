"""Tab completion for `fk` and `fieldkit` in bash and PowerShell (I-42), from the generated command tree
(core/cmdtree.json) and the short names. The shells ask this file on every Tab, so the words are never stale.

    fieldkit doctor --install       write the two scripts and load them from your shell profiles (run it once)
    completion.py -- WORD ...       the candidates for the last word (what the shell scripts call)
"""
import os
import sys

if __name__ == "__main__":
    # run as a plain script by the shells: import the package, not the files beside this one
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path = [p for p in sys.path if os.path.abspath(p or ".") != here]
    sys.path.insert(0, os.path.dirname(here))

import json  # noqa: E402
import shutil  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TREE = ROOT / "fieldkit" / "core" / "cmdtree.json"
MARK = "# fieldkit completion"


def candidates(words, tree=None, aliases=None):
    """-> the completions of words[-1]; words[0] is `fk` or `fieldkit`."""
    from fieldkit import aliases as A
    tree = json.loads(TREE.read_text(encoding="utf-8")) if tree is None else tree
    aliases = A.load_all()[0] if aliases is None else aliases
    program = Path(words[0].replace("\\", "/")).stem if words else ""
    done, current = words[1:-1], words[-1] if len(words) > 1 else ""
    found = []
    if program == "fk":
        if not done:
            return sorted(n for n in [*aliases, "man"] if n.startswith(current))
        if done == ["man"]:
            return sorted(n for n in {*aliases, *tree.get("v", {})} if n.startswith(current))
        if done[0] not in aliases:
            return []
        done = [w for w in aliases[done[0]]["run"].split() if "{" not in w] + done[1:]
        found = ["--show", "--help"]
    if done[:1] == ["find"] and current and not current.startswith("-"):         # a person's own words, not a command
        from fieldkit.desk import finder
        return finder.complete([current])
    node = tree
    for w in done:
        node = node.get("v", {}).get(w, node)
    flags = list(node.get("f", {}))
    found = found + flags if current.startswith("-") else [*node.get("v", {}), *node.get("c", [])]
    return sorted({f for f in found if f.startswith(current)})


def tip(word, aliases):
    """-> the line shown under the menu for `word`: the short name's own `does`, else the word."""
    return " ".join(str(aliases.get(word, {}).get("does") or word).split())


def bash_script(python, here):
    return f"""{MARK} (written by: fieldkit doctor --install)
_fieldkit_complete() {{
    local IFS=$'\\n'
    COMPREPLY=($("{python}" "{here}" -- "${{COMP_WORDS[@]:0:COMP_CWORD+1}}" 2>/dev/null | tr -d '\\r'))
}}
complete -o default -F _fieldkit_complete fk fieldkit
# To list every choice on the first Tab, add to ~/.inputrc (bash has no such setting for fk alone):
#   set show-all-if-ambiguous on
"""


def powershell_script(python, here):
    return f"""{MARK} (written by: fieldkit doctor --install)
# Tab shows every choice as a menu (PSReadLine 2.x: Windows PowerShell 5.1 and pwsh 7)
if ((Get-Module PSReadLine) -and (Get-Module PSReadLine).Version.Major -ge 2) {{
    Set-PSReadLineKeyHandler -Key Tab -Function MenuComplete
}}
Register-ArgumentCompleter -Native -CommandName fk, fieldkit -ScriptBlock {{
    param($word, $ast, $cursor)
    $words = @($ast.CommandElements | Where-Object {{ $_.Extent.StartOffset -lt $cursor }} | ForEach-Object {{ $_.ToString() }})
    $new = if ($word) {{ '--old' }} else {{ '--new' }}
    & '{python}' '{here}' $new --tips -- $words | ForEach-Object {{
        $w, $tip = $_ -split "`t", 2
        if ($w) {{ [System.Management.Automation.CompletionResult]::new($w, $w, 'ParameterValue', $(if ($tip) {{ $tip }} else {{ $w }})) }}
    }}
}}
"""


def add_line(profile, line):
    """Append `line` to a shell profile once, keeping the file's own text and encoding. -> True when it was added."""
    data = profile.read_bytes() if profile.is_file() else b""
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8"
    text = data.decode(encoding, "surrogateescape" if encoding == "utf-8" else "strict")
    if line in text:
        return False
    profile.parent.mkdir(parents=True, exist_ok=True)
    sep = "" if not text or text.endswith("\n") else "\n"
    profile.write_bytes((text + sep + line + "\n").encode(encoding, "surrogateescape" if encoding == "utf-8" else "strict"))
    return True


def powershell_profiles(run=None):
    """-> [(profile path or None, why not)] for each PowerShell here. Never changes the execution policy."""
    from fieldkit import proc as fkproc
    run = run or fkproc.run
    out = []
    for exe in ("pwsh", "powershell"):
        path = shutil.which(exe)
        if not path:
            continue
        r = run([path, "-NoProfile", "-NonInteractive", "-Command",
                 "$PROFILE.CurrentUserAllHosts; Get-ExecutionPolicy"], capture_output=True, text=True, timeout=60)
        lines = [x.strip() for x in (r.stdout or "").splitlines() if x.strip()]
        if r.returncode or len(lines) < 2:
            out.append((None, f"{exe}: its profile could not be read"))
        elif os.name == "nt" and lines[-1] in ("Restricted", "AllSigned"):
            out.append((None, f"{exe}: scripts are off ({lines[-1]}), so its profile is left alone"))
        else:
            out.append((Path(lines[-2]), ""))
    return out


def install(home=None, python=None, profiles=None, out=print):
    home = Path(home or Path.home())
    python = (python or sys.executable).replace("\\", "/")
    here = Path(__file__).resolve().as_posix()
    folder = home / ".fieldkit" / "completion"
    folder.mkdir(parents=True, exist_ok=True)
    bash, ps = folder / "fk.bash", folder / "fk.ps1"
    bash.write_text(bash_script(python, here), encoding="utf-8", newline="\n")
    ps.write_text(powershell_script(python, here), encoding="utf-8-sig")
    added = add_line(home / ".bashrc", f'. "{bash.as_posix()}"  {MARK}')
    out(f"bash: {'added to' if added else 'already in'} {home / '.bashrc'}")
    for profile, why in (powershell_profiles() if profiles is None else profiles):
        if profile is None:
            out(why)
            continue
        added = add_line(profile, f". '{ps}'  {MARK}")
        out(f"PowerShell: {'added to' if added else 'already in'} {profile}")
    out("Open a new terminal, then type:  fk  and press Tab")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--" not in argv:
        print(__doc__)
        return 2
    options, words = argv[:argv.index("--")], argv[argv.index("--") + 1:]
    if "--new" in options:                       # Windows PowerShell drops an empty argument: the shell says it
        words.append("")
    found = candidates(words)
    if "--tips" in options:
        from fieldkit import aliases as A
        names = A.load()[0]
        found = [f"{w}\t{tip(w, names)}" for w in found]
    print("\n".join(found))
    return 0


if __name__ == "__main__":
    sys.exit(main())
