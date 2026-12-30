"""One smoke check per card that cannot change anything (plan row G9.4).

    fieldkit cards smoke [ID] [--scope all|public|private] [--local TOOLS.yaml]

What is checked, from the card's own facts:
    fieldkit command     the command and its action are in the CLI's parser and its help renders (nothing is run)
    Python file          it compiles in memory; `--help` is started only when the card is read-only AND
                         registry.probe_safety says the file does no work on load and reads argparse
    PowerShell / shell   the language's own parser reads it (PowerShell Parser, bash -n, node --check)
    installed program    it is found on PATH; it is not started

A card this machine cannot judge (other system, program not installed, no parser for the file type) is SKIPPED and
nothing is recorded for it: a skip never counts as a pass. Results go to state/test-results.json marked "smoke", which
`trust` reads as at most "tested", never "verified". A result of the card's own declared test is never replaced.
Programs are started only through fieldkit.many (one console, bounded).
"""
import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

from .. import compileonce
from ..core import settings
from ..core.host import platform_ok
from . import cards as cardmod
from . import registry

PASS, FAIL, SKIP = "pass", "fail", "skip"
_PS_PARSE = ("$bad=0; foreach($f in Get-Content -LiteralPath $env:FK_SMOKE_LIST -Encoding UTF8){$t=$null;$e=$null;"
             "[void][System.Management.Automation.Language.Parser]::ParseFile($f,[ref]$t,[ref]$e);"
             "if($e.Count){Write-Output ('BAD ' + $f)} else {Write-Output ('OK ' + $f)}}")


def _cli():
    """-> (the CLI's sub-commands {name: parser}, the words main() dispatches before argparse). Nothing is run."""
    from .. import cli
    ap = cli.build_parser()
    subs = next(a for a in ap._actions if isinstance(a, argparse._SubParsersAction))
    src = Path(cli.__file__).read_text(encoding="utf-8")
    early = set(re.findall(r'args\[:1\] == \["([\w-]+)"\]', src))
    for group in re.findall(r'args\[(?::1|0)\] in \(([^)]*)\)', src):
        early.update(re.findall(r'"([\w-]+)"', group))
    return dict(subs.choices), early


def check_cli(words, cli=None):
    """words: what follows `-m fieldkit` on the card. -> (status, detail)"""
    subs, early = cli or _cli()
    if not words:
        return PASS, "the CLI itself"
    verb = words[0]
    if verb in early:
        return PASS, "a word of the early dispatch; its own parser was not asked"
    sub = subs.get(verb)
    if sub is None:
        return FAIL, f"fieldkit has no command '{verb}'"
    sub.format_help()
    word = words[1] if len(words) > 1 else None
    if word and not word.startswith("-") and "{" not in word:
        for a in sub._actions:
            if a.option_strings:
                continue
            if a.choices is not None and word not in a.choices:
                return FAIL, f"'fieldkit {verb}' has no action '{word}'"
            break
    return PASS, "command and action are in the parser"


def _bash():
    found = shutil.which("bash")
    if found and "system32" in found.lower():        # WSL's launcher, which does not read Windows paths
        found = None
    return found


def _broken(files):
    """-> what the first Python file that does not compile says, or "". A current compiled file is proof that it does."""
    for f in files:
        if f.suffix == ".py" and not compileonce.pyc_is_fresh(f)[0]:
            try:
                compile(f.read_bytes(), str(f), "exec", dont_inherit=True)
            except (SyntaxError, ValueError) as e:
                return f"{f.name}: {type(e).__name__}: {e}"[:200]
    return ""


def plan_card(tool, card, cli=None):
    """-> {id, path, status, check, detail} or, when a program has to answer, the same with "argv" and no status."""
    row = {"id": tool["id"], "path": tool.get("path"), "check": None}

    def done(status, check, detail=""):
        row.update(status=status, check=check, detail=detail)
        return row

    if tool.get("retired"):
        return done(SKIP, "none", "retired")
    if not platform_ok(tool.get("platforms")):
        return done(SKIP, "none", "another system")
    entry = [str(w) for w in tool.get("entry") or []]
    path = Path(tool["path"]) if tool.get("path") else None
    if path is not None and not path.exists():
        if tool.get("repo") and "toolbox" in path.parts:      # another repository's tool, gathered per machine
            return done(SKIP, "exists", "its repository is not gathered here")
        return done(FAIL, "exists", "the file the card names is not there")
    is_cli = entry[1:3] == ["-m", "fieldkit"]
    files = []
    if path is not None:
        files = sorted(path.rglob("*.py")) if path.is_dir() else [path]
    broken = _broken(files)
    if broken:
        return done(FAIL, "parse", broken)
    if is_cli:
        status, detail = check_cli(entry[3:], cli)
        return done(status, "cli", detail)
    if path is not None and path.is_file():
        suffix = path.suffix.lower()
        if suffix == ".py":
            module = entry[2] if len(entry) > 2 and entry[1] == "-m" else None
            if card.get("safety") == "read-only" and registry.probe_safety(path)[0]:
                row.update(check="help", argv=[sys.executable, "-B", *(["-m", module] if module else [str(path)]), "--help"])
                return row
            return done(PASS, "parse", "compiles; not safe to start, so not started")
        if suffix == ".ps1":
            shell = shutil.which("pwsh") or shutil.which("powershell")
            if not shell:
                return done(SKIP, "parse", "no PowerShell here")
            row.update(check="powershell", shell=shell)
            return row
        if suffix == ".sh":
            if not _bash():
                return done(SKIP, "parse", "no bash here")
            row.update(check="bash", argv=[_bash(), "-n", path.as_posix()])
            return row
        if suffix in (".js", ".mjs"):
            if not shutil.which("node"):
                return done(SKIP, "parse", "no node here")
            row.update(check="node", argv=[shutil.which("node"), "--check", str(path)])
            return row
        if suffix in (".json", ".yaml", ".yml"):
            try:
                settings.read_file(path)
            except Exception as e:  # noqa: BLE001 - any parser error is the finding
                return done(FAIL, "parse", f"{type(e).__name__}: {e}"[:200])
            return done(PASS, "parse", "data file reads")
        if suffix in (".exe", ""):
            return done(PASS, "present", "file is there; not started")
        return done(SKIP, "none", f"no parser for {suffix} files")
    if path is not None:                              # a folder: its Python compiled above
        return done(PASS, "parse", "compiles") if any(f.suffix == ".py" for f in files) \
            else done(SKIP, "none", "a folder with no Python")
    if entry and entry[0] not in ("python", "python3"):
        return done(PASS, "present", "found on PATH; not started") if shutil.which(entry[0]) \
            else done(SKIP, "present", "program not installed here")
    return done(SKIP, "none", "no local file (remote or no entry)")


def _start(rows):
    """Every row that needs a program, in one bounded run (fieldkit.many)."""
    from .. import many
    waiting = [r for r in rows if "status" not in r]
    ps = [r for r in waiting if r["check"] == "powershell"]
    calls = [r["argv"] for r in waiting if "argv" in r]
    if not waiting:
        return
    out = many.new_out()
    if ps:
        listing = Path(out) / "ps1.txt"
        listing.write_text("\n".join(str(r["path"]) for r in ps), encoding="utf-8")
        os.environ["FK_SMOKE_LIST"] = str(listing)
        calls.append([ps[0]["shell"], "-NoProfile", "-NonInteractive", "-Command", _PS_PARSE])
    rep = many.run(calls, cwd=str(settings.ROOT), timeout=60, out=Path(out) / "calls")
    results = [json.loads(line) for line in Path(rep["results"]).read_text(encoding="utf-8").splitlines()]

    def said(res):
        return Path(res["output"]).read_text(encoding="utf-8", errors="replace") if res["output"] else res["why"]

    for r, res in zip((r for r in waiting if "argv" in r), results):
        text = said(res)
        if res["status"] == "ok":
            r.update(status=PASS, detail="")
        elif "ModuleNotFoundError" in text:
            r.update(status=SKIP, detail="a module it needs is not installed here")
        else:
            r.update(status=FAIL, detail=(text.strip().splitlines() or [res["status"]])[-1][:200])
        del r["argv"]
    if ps:
        answers = set(said(results[-1]).splitlines())
        for r in ps:
            ok = f"OK {r['path']}" in answers
            bad = f"BAD {r['path']}" in answers
            r.update(status=PASS if ok else FAIL if bad else SKIP,
                     detail="" if ok else "PowerShell cannot parse it" if bad else "PowerShell gave no answer")
            r.pop("shell", None)
    many.read_out(rep, out)


def record(rows):
    """Write passes and failures to test-results.json. A declared test's result on the same file stays."""
    res = cardmod.test_results()
    written = 0
    for r in rows:
        if r["status"] == SKIP:
            continue
        sha = cardmod.file_sha(r["path"]) if r["path"] and Path(r["path"]).is_file() else None
        old = res.get(r["id"])
        if old and old.get("kind") != "smoke" and old.get("sha256") == sha:
            continue
        res[r["id"]] = {"ok": r["status"] == PASS, "sha256": sha, "kind": "smoke", "check": r["check"]}
        written += 1
    cardmod.TEST_RESULTS.parent.mkdir(parents=True, exist_ok=True)
    cardmod.TEST_RESULTS.write_text(json.dumps(res, indent=1), encoding="utf-8")
    return written


def run(only=None, scope="all", local=None, write=True):
    """-> {rows, counts, harnesses, written}"""
    if local:                                         # another checkout's cards: their ${FIELDKIT} is that folder
        registry.LOCAL_REGISTRY = Path(local).resolve()
        settings.ROOT = registry.LOCAL_REGISTRY.parents[1]
    public = {t["id"] for t in settings.read_file(registry.REGISTRY)["tools"]}
    tools = [t for t in registry.load()
             if (not only or t["id"] == only) and (scope == "all" or (t["id"] in public) == (scope == "public"))]
    cli = _cli()
    rows = []
    for t in tools:
        # not cards.curated_card: it reads every file as text, programs included (49 s for one .exe, 2026-12-10)
        card = {"safety": t.get("safety") or ("read-only" if t.get("changes") is False else "unknown")}
        row = plan_card(t, card, cli)
        row["harness"] = cardmod.domain(t)
        rows.append(row)
    _start(rows)
    counts = {s: sum(r["status"] == s for r in rows) for s in (PASS, FAIL, SKIP)}
    harnesses = {}
    for r in rows:
        harnesses.setdefault(r["harness"], {PASS: 0, FAIL: 0, SKIP: 0})[r["status"]] += 1
    return {"cards": len(rows), "counts": counts, "harnesses": dict(sorted(harnesses.items())), "rows": rows,
            "written": record(rows) if write else 0, "results": str(cardmod.TEST_RESULTS)}


def lines(rep):
    c = rep["counts"]
    out = [f"SMOKE  {rep['cards']} cards: {c[PASS]} pass, {c[FAIL]} fail, {c[SKIP]} skipped; "
           f"{rep['written']} written to {rep['results']}"]
    out += [f"  {h}: {n[PASS]} pass, {n[FAIL]} fail, {n[SKIP]} skipped" for h, n in rep["harnesses"].items()]
    out += [f"  FAIL {r['id']} ({r['check']}): {r['detail']}" for r in rep["rows"] if r["status"] == FAIL]
    why = {}
    for r in rep["rows"]:
        if r["status"] == SKIP:
            why[r["detail"]] = why.get(r["detail"], 0) + 1
    return out + [f"  skipped {n}: {w}" for w, n in sorted(why.items())]
