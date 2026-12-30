"""Run every static gate CI runs, in seconds, before the push (lessons-loop G11.23 a).

    fieldkit ship preflight [--repo .] [--base main] [--all] [--only ID] [--json]
    fk preflight

The gates are data: fieldkit/method/preflight.yaml (a command or a function each, the files that wake it, the exact
fix). Only the gates whose files changed against origin/BASE run (--all: every gate), in parallel, each with its own
timeout, on the slow clock of the processor so nobody hears them (FIELDKIT_LOWPRIO=0: full speed, for a person who waits). `fieldkit ship push` runs this first and refuses the push, naming the gate and its fix (exit 3).
Not the test suite: tests run once, in CI. A gate that cannot start (a missing module) is reported as a failure of
that gate, never skipped silently.
"""
import fnmatch
import importlib
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.core.lowprio import quietly

SPEC = Path(__file__).resolve().parent / "preflight.yaml"
WORKERS = 4
NL = chr(10)


def load(path=SPEC):
    from ..core import settings
    gates = (settings.read_file(path) or {}).get("gates", [])
    for g in gates:
        if not g.get("id") or bool(g.get("cmd")) == bool(g.get("fn")) or not g.get("fix"):
            raise ValueError(f"preflight.yaml: gate {g.get('id')!r} needs id, fix and exactly one of cmd/fn")
        if g.get("at", "push") != "push":
            raise ValueError(f"preflight.yaml: gate {g['id']!r} has at: {g['at']!r}; the one value is push")
    return gates


def spec_for(repo, run=fkproc.run):
    """The repository's own gate list: fieldkit/method/preflight.yaml (Fieldkit) or .github/preflight.yaml (any other
    repository, e.g. go vet for Gorilla.Opencode). None: the repository declares no gates (nothing runs)."""
    r = run(["git", "-C", str(repo), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    top = Path((r.stdout or "").strip() or repo)
    for rel in ("fieldkit/method/preflight.yaml", ".github/preflight.yaml"):
        if (top / rel).is_file():
            return top / rel
    return None


def changed_files(repo, base="main", run=fkproc.run):
    """Files this branch changes against origin/BASE, plus staged and unstaged edits (forward slashes). When git cannot
    say what the branch changes (no origin/BASE here), every tracked file counts as changed: all gates run."""
    out = set()
    for args, instead in ((["diff", "--name-only", f"origin/{base}...HEAD"], ["ls-files"]),
                          (["diff", "--name-only", "HEAD"], None), (["diff", "--name-only", "--cached"], None)):
        r = run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode and instead:
            r = run(["git", "-C", str(repo), *instead], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            out.update(x.strip().replace("\\", "/") for x in (r.stdout or "").splitlines() if x.strip())
    return sorted(out)


def for_place(gates, at="push"):
    """-> the gates that run at this place. A gate with `at: push` runs only at a session's own push; the merge queue
    (at="batch") leaves it out: its members are green in CI at their head, and the queue runs in the keeper's hidden
    window, where a test that needs a console fails (2026-12-25 22:51: two green changes dropped, plan G19.162)."""
    return [g for g in gates if g.get("at", at) == at]


def wakes(gate, files):
    pats = gate.get("when")
    if not pats:
        return True
    return any(fnmatch.fnmatch(f, p) for f in files for p in pats)


def read_changed(path, whole=()):
    """-> the files a narrowed gate reads (a set of repository paths), or None: read the whole tree. None when the list
    cannot be read, or when it names one of `whole` (the gate's own program or its allowances changed: every file is
    judged again). A gate gets the list as `changed_arg LIST` (preflight.yaml)."""
    try:
        names = {x.strip().replace("\\", "/") for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()}
    except OSError:
        return None
    return None if names & set(whole) else names


def product_files(root, only=None):
    """-> Fieldkit's own Python files under root that a gate reads: every one, or (only: what read_changed gave) those
    of the change that still exist."""
    root = Path(root)
    if only is None:
        return [p for p in sorted((root / "fieldkit").rglob("*.py")) if "__pycache__" not in p.parts]
    return [root / r for r in sorted(only) if r.startswith("fieldkit/") and r.endswith(".py") and (root / r).is_file()]


def _run_cmd(gate, repo, run, changed=None):
    t0 = time.monotonic()
    try:
        argv = [sys.executable if gate["cmd"][0] == "python" else gate["cmd"][0], *gate["cmd"][1:]]
        if changed and gate.get("changed_arg"):          # a gate whose findings belong to one file reads the change
            argv += [gate["changed_arg"], changed]
        t = gate.get("timeout", 60)
        try:
            r = run(argv, cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=t,
                    moving=True)                      # on the slow clock a check takes longer: only one that stands still ends
        except subprocess.TimeoutExpired:             # G19.300: slow is not failed; refuse only on a second timeout
            r = run(argv, cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=min(2 * t, 600), moving=True)
        ok, said = r.returncode == 0, ((r.stdout or "") + (r.stderr or "")).strip()
    except Exception as e:  # noqa: BLE001 - a gate that cannot run is a failed gate
        ok, said = False, f"{type(e).__name__}: {e}"
    return ok, said[-1200:], round(time.monotonic() - t0, 1)


def _own_tree(repo):
    """True when the running Fieldkit IS the repository being judged. From a worktree, `fk` imports the main checkout
    (the editable install): a function gate then judged files the branch never touched (PR 2017 reached GitHub without
    man pages for two verbs because `registry` read the other checkout's man.yaml)."""
    try:
        return Path(__file__).resolve().parents[2] == Path(repo).resolve()
    except OSError:
        return True


NOTE = "NOTE: "
_CHILD = ("import sys; sys.path.insert(0, '.'); import importlib, pathlib; mod, _, name = sys.argv[1].partition(':'); "
          "f = getattr(importlib.import_module(mod), name)(pathlib.Path('.')); print(f or '', end=''); sys.exit(1 if f else 0)")


def _run_fn(gate, repo, run=fkproc.run):
    t0 = time.monotonic()
    try:
        mod, _, name = gate["fn"].partition(":")
        if mod.startswith("fieldkit.") and not _own_tree(repo):     # judge the branch's code, not the install's
            r = run([sys.executable, "-c", _CHILD, gate["fn"]], cwd=str(repo), capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=gate.get("timeout", 60) * 4, moving=True)
            ok, said = r.returncode == 0, ((r.stdout or "") + (r.stderr or "")).strip()
        else:
            finding = getattr(importlib.import_module(mod), name)(Path(repo))
            ok, said = not finding, finding or ""
    except Exception as e:  # noqa: BLE001
        ok, said = False, f"{type(e).__name__}: {e}"
    if said.startswith(NOTE):                       # a pass that says what it did not check (G19.159 part 6)
        ok = True
    return ok, str(said)[-1200:], round(time.monotonic() - t0, 1)


def worker_limit(cores=None, ram_gb=None, temp_c=None):
    """How many gates run side by side: half the cores, one per 4 GiB, at most WORKERS; two cores or 4 GiB give one,
    and so does a machine at its hot line. The gates are short checks (0.1 to 8 s), not heavy jobs, so the heavy-job
    setting (admission slots: one build at a time) does not bound them. 2026-12-23: that setting was 1 on a laptop with
    10 cores, 64 GiB, 43 C; every push ran 28 checks one after another (38 s) while four jobs pushed side by side."""
    from .. import admission
    try:
        if cores is None or ram_gb is None:
            import psutil
            cores = cores or psutil.cpu_count(logical=False) or psutil.cpu_count() or 1
            ram_gb = ram_gb or psutil.virtual_memory().total / 2 ** 30
        temp_c = admission.temperature() if temp_c is None else temp_c
        if temp_c is not None and temp_c >= admission.hot_line():
            return 1
        return max(1, min(WORKERS, int(cores) // 2, int(ram_gb) // 4))
    except Exception as e:  # noqa: BLE001 - loss of telemetry narrows the pool, it cannot waive a check
        print(f"NOTE: gate pool read failed ({type(e).__name__}: {e}); using {min(WORKERS, 2)} workers", file=sys.stderr)
        return min(WORKERS, 2)



def preflight(repo=".", base="main", everything=False, gates=None, files=None, run=fkproc.run, at="push"):
    """-> {"ok", "ran": [...], "failed": [...], "skipped": [ids], "files": n}"""
    if gates is None:
        spec = spec_for(repo, run)
        gates = (load(spec) if spec else []) + EVERY_REPO
    files = changed_files(repo, base, run) if files is None else files
    todo = [g for g in for_place(gates, at) if everything or wakes(g, files)]
    skipped = [g["id"] for g in gates if g not in todo]
    listed = None
    if not everything and files and any(g.get("changed_arg") for g in todo):
        import tempfile
        fd, listed = tempfile.mkstemp(prefix="fk-changed-", suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8", newline=NL) as fh:
            fh.write(NL.join(files) + NL)

    def one(g):
        if g.get("call"):
            t0, said = time.monotonic(), ""
            try:
                said = g["call"](repo, run) or ""
            except Exception as e:  # noqa: BLE001 - a gate that cannot run is a failed gate
                said = f"{type(e).__name__}: {e}"
            return {"id": g["id"], "what": g["what"], "ok": not said, "secs": round(time.monotonic() - t0, 1),
                    "said": said, "fix": g["fix"]}
        ok, said, secs = _run_fn(g, repo, run) if g.get("fn") else _run_cmd(g, repo, run, listed)
        ok = ok or bool(g.get("advisory"))               # G18.130: a gate that only warns cannot refuse by being slow
        return {"id": g["id"], "what": g.get("what", ""), "ok": ok, "secs": secs, "said": said, "fix": g["fix"]}
    try:
        with quietly(), ThreadPoolExecutor(max_workers=worker_limit()) as ex:
            ran = list(ex.map(one, todo))
    finally:
        if listed:
            try:
                os.unlink(listed)
            except OSError:
                pass
    failed = [r for r in ran if not r["ok"]]
    return {"ok": not failed, "ran": ran, "failed": failed, "skipped": skipped, "files": len(files)}


def _tail(f):
    return " | ".join(x for x in (f.get("said") or "").splitlines()[-3:] if x.strip())


def reasons(rep):
    """-> `gate: its last words` for each failed gate, uncut: what two refusals are compared by (G19.172)."""
    return [f"{f.get('id', 'gate')}: {_tail(f)}" for f in rep.get("failed") or []]


def _rule(f):
    """G19.562: the don't rule that names a file or command the failed gate printed ("" when none)."""
    from .mistakes import rule_at
    r = rule_at(f.get("said") or "")
    return " | " + r if r else ""


def _rule_lines(f):
    return ["        " + x.lstrip(" |") for x in [_rule(f)] if x]


def refusal(rep):
    """One plain block for a refused push: each failed gate, its last words and the exact fix."""
    out = []
    for f in rep["failed"]:
        out.append(f"{f['id']} ({f['what']}): {_tail(f)[:300]} -> FIX: {f['fix']}" + _rule(f))
    return "; ".join(out)


def lines(rep):
    out = [f"PREFLIGHT {'PASS' if rep['ok'] else 'FAIL'}: {len(rep['ran'])} gate(s) ran on {rep['files']} changed "
           f"file(s), {len(rep['failed'])} failed, {len(rep['skipped'])} not woken"]
    for r in rep["ran"]:
        out.append(f"  {'ok  ' if r['ok'] else 'FAIL'} {r['id']:<15} {r['secs']:>5} s  {r['what']}")
        if r["ok"] and r["said"].startswith(NOTE):
            out[-1] = out[-1].replace("ok  ", "UNCH", 1)       # G19.300: a NOTE-only pass checked nothing
            out.append("         " + r["said"][:300])
        if not r["ok"]:
            for x in [x for x in r["said"].splitlines() if x.strip()][-4:]:
                out.append(f"         {x[:200]}")
            out.append(f"         FIX: {r['fix']}")
            out += _rule_lines(r)
    out.append("NEXT: " + ("fix each FAIL as its FIX line says, commit, run `fk preflight` again" if not rep["ok"]
                           else "fieldkit ship push --auto"))
    return out


# -- function gates (fn:) -----------------------------------------------------------------------------------------
_SCRIPT = re.compile(r"(?<![\w./$}-])(?:\./)?((?:[\w.-]+/)+[\w.-]+\.(?:sh|ps1|py|js|mjs))(?![\w/-])")


def workflow_files_gate(repo, run=fkproc.run):
    """Every script a GitHub workflow names is in git. A file only on this computer (ignored or never added) does not
    exist on GitHub: Gorilla OpenCode 0.1.179, 0.1.187 and 0.1.188 all failed that way, because `.gitignore` hid *.sh."""
    r = run(["git", "-C", str(repo), "ls-files"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        return "git ls-files failed: the files on GitHub could not be listed"
    top = run(["git", "-C", str(repo), "rev-parse", "--show-toplevel"], capture_output=True, text=True, encoding="utf-8",
              errors="replace")
    root, tracked, bad = Path((top.stdout or "").strip() or repo), set((r.stdout or "").splitlines()), []
    for wf in sorted(f for f in tracked if re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", f)):
        if not (root / wf).is_file():
            continue
        for n, line in enumerate((root / wf).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for name in _SCRIPT.findall(re.sub(r"(^|\s)#.*", "", line)):
                # under .github/ a missing file is always a mistake; elsewhere only one that sits here untracked is proof
                if name not in tracked and (name.startswith(".github/") or (root / name).is_file()):
                    bad.append(f"{wf}:{n} runs {name}, which is not in git")
    return "; ".join(dict.fromkeys(bad)) or None


def repair_lesson_gate(repo, run=fkproc.run):
    """A repair (branch fix/...) names the lesson it leaves, in every project (G17.117)."""
    from . import repairlesson
    return repairlesson.gate(repo, run)


#: gates every repository gets, whatever its own list says (Gorilla OpenCode, Firefox, the kernel)
EVERY_REPO = [{"id": "workflow-files", "what": "every script a GitHub workflow runs is in git, not only on this computer",
               "call": workflow_files_gate, "when": [".github/*", ".gitignore", "*.sh", "*.ps1"],
               "fix": "git add -f FILE (and take it out of .gitignore), commit, push again"},
              {"id": "repair-lesson", "what": "a repair (branch fix/...) says how the fault is avoided next time",
               "call": repair_lesson_gate,
               "fix": 'find the rule with `fk dont WORDS`, then git commit --allow-empty -m "Lesson: ID"; a new rule goes '
                      'into fieldkit/method/dont.yaml or the cookbook, and a product names it as "Lesson: ID FIELDKIT-PR-URL"'}]


def find_plain_gate(root):
    """find_plain.txt names each record once; every command has a plain sentence, and the 'missing' list only shrinks
    (the same rules as tests/test_desk_finder.py, read without pytest)."""
    from ..desk import findlist
    try:
        lines_ = findlist.plain_lines(Path(root))
    except ValueError as e:
        return str(e)
    try:                                            # strict: the repo's full list, never a person's menu
        records = findlist.export(Path(root), strict=True)   # the branch's cards, not the installed copy's (PR 1021)
    except ValueError as e:
        return str(e)
    stray = sorted(set(lines_["en"]) - set(records))
    if stray:
        return f"find_plain.txt names records that do not exist: {stray[:8]}"
    listed_file = Path(root) / "fieldkit" / "desk" / "find_plain_missing.txt"
    listed = {x for x in listed_file.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")} \
        if listed_file.is_file() else set()
    without = {k for k, row in records.items() if row[1] == "command" and not (len(row) > 6 and "does.ro" in row[6])}
    if without - listed:
        return f"write a line in find_plain.txt for: {sorted(without - listed)[:10]}"
    if listed - without:
        return f"take these out of find_plain_missing.txt: {sorted(listed - without)[:10]}"
    return None


def registry_gate(root):
    """A new command is in every list that names it: a short name (aliases, generated names current), a man page with
    every section, and docs/METHODS.md for a method (tests/test_alias_coverage.py, test_man.py, test_methods.py)."""
    from fieldkit import aliases as A, man
    from fieldkit.cli import METHODS
    from fieldkit.core import generated
    generated.build_here()                            # built, not committed (G4): judge the live tree
    found = []
    tree = json.loads(A.TREE.read_text(encoding="utf-8"))
    missing = A.uncovered(tree, A.load_all(local="/nonexistent")[0])
    if missing:
        found.append("no short name (run: fk --generate): " + ", ".join(" ".join(c) for c in missing[:8]))
    names, data = A.load(local="/nonexistent")[0], man.load()
    if set(data["pages"]) != set(names):
        found.append("man.yaml pages differ from the short names: add "
                     f"{sorted(set(names) - set(data['pages']))[:6]}, remove {sorted(set(data['pages']) - set(names))[:6]}")
    else:
        for name in names:
            text = NL + man.page(name, data, names) + NL
            gone = [s for s in ("NAME", "WHAT IT DOES", "HOW", "ERRORS", "SEE ALSO") if NL + s + NL not in text]
            if gone:
                found.append(f"fk man {name}: no {', '.join(gone)}")
    doc = (Path(root) / "docs" / "METHODS.md").read_text(encoding="utf-8")
    absent = [n for n in METHODS if f"fieldkit {n}" not in doc]
    if absent:
        found.append(f"docs/METHODS.md does not name: {', '.join('fieldkit ' + n for n in absent[:6])}")
    return "; ".join(found) or None


def compile_gate(root, files=None):
    """Every changed Python file compiles (a syntax error fails here in milliseconds, not in 40 CI shards)."""
    files = changed_files(root) if files is None else files
    bad = []
    for f in files:
        p = Path(root) / f
        if f.endswith(".py") and p.is_file():
            try:
                compile(p.read_bytes(), f, "exec", dont_inherit=True)   # nothing written, no bytecode file
            except (SyntaxError, ValueError) as e:
                bad.append(f"{f}:{getattr(e, 'lineno', '?')}: {getattr(e, 'msg', str(e))[:160]}")
    return "; ".join(bad[:5]) or None


def main(argv=None, prog="fieldkit ship preflight"):
    import argparse
    ap = argparse.ArgumentParser(prog=prog, description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base", default="main")
    ap.add_argument("--all", action="store_true", help="every gate, not only those whose files changed")
    ap.add_argument("--only", metavar="ID", help="run this one gate, whatever changed (e.g. weaken: fk weaken)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--audit", action="store_true", help="does every CI step have a gate that wakes on every file it reads?")
    a = ap.parse_args(argv)
    if a.audit:
        from . import preflightaudit
        return preflightaudit.main(["--repo", a.repo] + (["--json"] if a.json else []))
    gates = None
    if a.only:
        spec = spec_for(a.repo)
        gates = [g for g in (load(spec) if spec else []) + EVERY_REPO if g["id"] == a.only]
        if not gates:
            print(f"no gate named {a.only!r} in this repository's preflight list")
            return 2
    rep = preflight(a.repo, a.base, everything=a.all or bool(a.only), gates=gates)
    print(json.dumps(rep, indent=1) if a.json else "\n".join(lines(rep)))
    return 0 if rep["ok"] else 3


if __name__ == "__main__":
    sys.exit(main())
