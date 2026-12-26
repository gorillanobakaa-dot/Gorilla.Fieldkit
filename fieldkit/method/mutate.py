"""Prove a test can fail (docs/METHODS.md #2): break a rule on purpose, run the test, put the file back.

    fieldkit mutate FILE --swap "!ok || u" "ok && u" -- go test ./internal/llm/agent/ -run Local
    fieldkit mutate --plan mutations.yaml -- python -m pytest -q tests/test_x.py

A test that passes whatever the code does proves nothing. For each mutation:

  1. the test command must PASS on the untouched file first (otherwise a failure proves nothing either);
  2. the text to swap must occur exactly once (or --count times): an ambiguous swap is refused, never guessed;
  3. the file is changed, the test runs, and the file is put back byte for byte - also on Ctrl+C or a crash;
  4. verdict: CAUGHT (the test failed, as it should) or SURVIVED (the test passed with the rule broken: the test
     does not hold that rule).

A plan file holds several mutations: [{file: PATH, swap: [OLD, NEW], why: "what rule this breaks"}].
A row may name the pytest test that must catch it: `tests: [tests/test_x.py::test_name]`. That test runs first, alone; only
when it does not catch the swap does the whole command run. The test that caught a row is remembered for the next run.
A plan goes stale when the code moves on: `fieldkit mutate --check-plans` lists the rows that can no longer run
(text only, nothing runs); `fieldkit mutate --check-plans origin/main` lists only the rows your branch killed.
Exit 0 when every mutation was caught, 3 when one survived, 2 for bad input or a test that fails untouched.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
from fieldkit import proc as fkproc
import time
from pathlib import Path

import yaml

from . import emit
from fieldkit.core.settings import load_yaml
from ..core import heldfile


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _msys_roots():
    """Where Git for Windows lives, as Git Bash writes it into a rewritten argument (C:/Program Files/Git)."""
    roots = set()
    for exe in ("git", "bash"):
        w = shutil.which(exe)
        if w:
            p = Path(w).resolve()
            for up in (p.parent, p.parent.parent, p.parent.parent.parent):
                if (up / "usr" / "bin").is_dir():
                    roots.add(str(up).replace("\\", "/"))
    if os.name == "nt":
        roots.add("C:/Program Files/Git")
    return sorted(roots, key=len, reverse=True)


def msys_rewritten(arg, text, roots=None, guess=True):
    """Git Bash rewrites an argument that starts with / into a Windows path before Python sees it:
    '"/usr/share/x.sh", 0o755' arrives as '"C:/Program Files/Git/usr/share/x.sh", 0o755' (2026-10-25: a swap
    refused as 'occurs 0 times', fixed by MSYS_NO_PATHCONV=1). -> the argument as it was typed, when it holds a Git
    root the file does not (or, with guess, when cutting a drive path's first folders gives text the file holds);
    else None."""
    if arg in text:
        return None
    for root in (roots if roots is not None else _msys_roots()):
        for r in {root, root.replace("/", "\\")}:
            if r in arg and r not in text:
                return arg.replace(r, "")
    if guess:                                             # a Git installed somewhere else: try each folder cut
        for m in re.finditer(r"[A-Za-z]:/", arg):
            rest = arg[m.start():]
            for k, c in enumerate(rest):
                if c == "/" and k > 2 and (arg[:m.start()] + rest[k:]) in text:
                    return arg[:m.start()] + rest[k:]
    return None


def msys_refusal(m, text, roots=None):
    """-> a refused result when Git Bash rewrote the OLD or the NEW text of a swap, else None."""
    for which, arg, guess in (("OLD", m["swap"][0], True), ("NEW", m["swap"][1], False)):
        typed = msys_rewritten(arg, text, roots, guess)
        if typed is not None:
            return {"verdict": "refused", "file": str(m["file"]), "msys": True,
                    "detail": f"Git Bash rewrote the {which} text: typed {typed!r}, arrived as {arg!r}. Run it "
                              "again with MSYS_NO_PATHCONV=1 in front (MSYS_NO_PATHCONV=1 fieldkit mutate ...), "
                              "from PowerShell, or with the swaps in a --plan file"}
    return None


def _decode(data):
    """Child output as UTF-8, never the locale: text=True used cp1252 on Windows and a byte it leaves undefined
    (0x81 in a Go test's UTF-8) crashed the whole plan (2026-10-26). Bad bytes become U+FFFD, never an error."""
    return (data or b"").decode("utf-8", errors="replace").replace("\r\n", "\n")


TICK_S = 1.0                               # how often the programs below a running test are looked at


class _Below:
    """Every program seen below one process while it ran. After it ended its children no longer name it as their parent,
    so what it left behind can only be stopped by the ones written down here (G19.189)."""

    def __init__(self, pid):
        self.pid, self.seen = pid, []

    def look(self):
        try:
            self.seen += [p for p in fkproc.tree(self.pid)[1:] if p not in self.seen]
        except ImportError:                    # no psutil: a child cannot be told from a stranger, so nothing is stopped
            pass

    def stop(self):
        self.look()
        for p in reversed(self.seen):
            try:
                if p.is_running():
                    p.kill()
            except Exception:  # noqa: BLE001 - it ended between the look and the stop
                pass


def run_test(test, cwd=None, timeout=1800):
    """Run the test command once. -> (passed, or None when it proves nothing; the end of its output). What the test
    started is stopped with it at its bound and after its end: a swap that breaks a stop rule leaves a program that spins
    for ever, and from 2026-12-24 to 26 those cost the proofs run one CI machine a day (G19.189)."""
    try:
        proc = fkproc.Popen(test, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd)
    except OSError as e:
        return None, str(e)
    below, end = _Below(proc.pid), time.monotonic() + timeout
    while True:
        try:
            out, err = proc.communicate(timeout=min(TICK_S, timeout))      # waiter: one look a tick; `end` decides
            break
        except subprocess.TimeoutExpired:
            below.look()
            if proc.poll() is not None:        # the test ended: what it left running still holds its output open
                below.stop()
            elif time.monotonic() >= end:
                below.stop()
                proc.kill()
                proc.communicate()
                return None, (f"with this swap the test never ends (stopped after {timeout:.0f} s): write a swap that breaks the "
                              "same rule and lets the test end, or give the test a bound of its own")
    below.stop()
    return proc.returncode == 0, (_decode(out) + _decode(err))[-1500:]


HANG_S, HANG_TIMES = 120, 20               # a row that runs longer than both waits for ever
_NODE = re.compile(r"^FAILED (\S+?\.py::.+?)(?: - .*)?$", re.M)


_TAKES_A_FILE = ("-c", "--deselect", "--ignore")          # the next word is this option's value, no test to run


def narrowed(test, node):
    """The same pytest command with its test files replaced by one test; None when it is no pytest command with files."""
    at = next((i for i, a in enumerate(test) if Path(a).stem in ("pytest", "py.test")), None)
    if at is None:
        return None
    files = [i for i, a in enumerate(test) if i > at and a.split("::")[0].endswith(".py") and test[i - 1] not in _TAKES_A_FILE]
    return [node if i == files[0] else a for i, a in enumerate(test) if i not in files[1:]] if files else None


class Hints:
    """Which test caught a row, so a proof asks that test first (G17.89: 11 rows ran the whole file 11 times and held the
    one heavy slot for 19 minutes). A hint can only save time, never decide "survived": when the named test passes, the
    whole command runs. It decides "caught" only if that test, alone, passes on the untouched code."""

    def __init__(self, test, cwd, timeout):
        self.test, self.cwd, self.timeout, self.clean = test, cwd, timeout, {}
        self.file = proof_dir() / "hints" / "caught-by.json"
        try:
            self.seen = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.seen = {}

    @staticmethod
    def key(m):
        return _sha(repr((Path(m["file"]).as_posix(), list(m["swap"]))).encode("utf-8"))[:16]

    def nodes(self, m):
        """The tests to ask first, each proven to pass alone on the untouched code. Called before the swap is made."""
        out = []
        named = m.get("tests") or []
        named = [named] if isinstance(named, str) else named
        for node in dict.fromkeys([*named, *filter(None, [self.seen.get(self.key(m))])]):
            cmd = narrowed(self.test, node)
            if cmd and node not in self.clean:
                self.clean[node] = run_test(cmd, self.cwd, self.timeout)[0] is True
            if cmd and self.clean[node]:
                out.append(cmd)
        return out

    def learn(self, m, out):
        found = _NODE.search(out)
        if found:
            self.seen[self.key(m)] = found.group(1)

    def save(self):
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.file.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(self.seen, indent=0), encoding="utf-8")
            heldfile.replace_quiet(tmp, self.file)
        except OSError:
            pass                                           # no memory: the next run asks the whole command again


def _journal_dir():
    """Where the pending-restore notes live: outside every repository, so a killed run never leaves a stray file to
    commit. FIELDKIT_MUTATE_JOURNAL overrides it (tests)."""
    import tempfile
    return Path(os.environ.get("FIELDKIT_MUTATE_JOURNAL") or (Path(tempfile.gettempdir()) / "fieldkit-mutate-journal"))


def _journal_file(p):
    return _journal_dir() / (hashlib.sha1(str(Path(p).resolve()).encode("utf-8")).hexdigest() + ".json")


def _proc_start(pid):
    """Start time of a process, None when it is gone (psutil: Windows and Linux)."""
    import psutil
    try:
        return psutil.Process(pid).create_time()
    except (psutil.Error, OSError, ValueError):
        return None


def _owner_alive(note):
    """True only on proof: the note's process still runs AND started when the note says (a reused pid is another run).
    A note with no pid (older run) counts as dead: recover restores it, as before."""
    pid = note.get("pid")
    if not isinstance(pid, int):
        return False
    now = _proc_start(pid)
    if now is None:
        return False
    began = note.get("started")
    return not isinstance(began, (int, float)) or abs(now - began) < 2


def staged_now(repo="."):
    """-> the staged files that hold a broken line a mutate run put there for its test. 2026-12-22: a commit made while
    a run was testing took the broken line with it, and it was pushed. Read by hooks/pre-commit; changes nothing."""
    import base64
    notes = sorted(_journal_dir().glob("*.json"))
    if not notes:
        return []
    def git(*a):
        return fkproc.run(["git", *a], cwd=repo, capture_output=True, text=True).stdout

    top = git("rev-parse", "--show-toplevel").strip()
    good = {}
    for j in notes if top else []:
        try:
            note = json.loads(j.read_text(encoding="utf-8"))
            rel = Path(note["file"]).resolve().relative_to(Path(top).resolve()).as_posix()
            original = base64.b64decode(note["original"])
        except (OSError, ValueError, KeyError):            # just ended, or a file of another checkout
            continue
        good[rel] = {hashlib.sha1(b"blob %d\0" % len(t) + t).hexdigest() for t in (original, original.replace(b"\r\n", b"\n"))}
    if not good:
        return []
    staged = {}                                            # path -> blob: two git calls, however many files are tested
    for line in git("-C", top, "-c", "core.quotepath=off", "ls-files", "--stage").splitlines():
        meta, _, path = line.partition("\t")
        if path in good:
            staged[path] = meta.split()[1]
    changed = set(git("-C", top, "-c", "core.quotepath=off", "diff", "--cached", "--name-only").splitlines())
    return sorted(f for f, blob in staged.items() if f in changed and blob not in good[f])


def recover():
    """Put back every file a killed mutate run left mutated (lesson 2026-12-11: a run killed by a timeout, SIGKILL or
    taskkill cannot run its finally, and the broken line was nearly committed). -> the paths restored."""
    import base64
    restored = []
    for j in sorted(_journal_dir().glob("*.json")):
        try:
            note = json.loads(j.read_text(encoding="utf-8"))
            if _owner_alive(note):                         # a run still testing: its mutation is live, leave it
                continue
            target = Path(note["file"])
            original = base64.b64decode(note["original"])
            if target.exists() and target.read_bytes() != original:
                target.write_bytes(original)
                restored.append(str(target))
            j.unlink()
        except (OSError, ValueError, KeyError):
            continue
    return restored


def _until_caught(cmds, cwd, timeout):
    """Run the commands in order until one fails. The whole command is the last one: only it decides "survived"."""
    for cmd in cmds:
        passed, out = run_test(cmd, cwd, timeout)
        if passed is False:
            break
    return passed, out


def mutate_once(file, old, new, test, count=1, cwd=None, timeout=1800, first=()):   # waiter: as before, a run past it is refused, never called caught
    """-> {verdict: caught|survived|refused, ...}. The file is always restored. first = commands to try before `test`."""
    p = Path(file)
    recover()                                              # a file an earlier, killed run left mutated comes back first
    original = p.read_bytes()
    text = original.decode("utf-8")
    n = text.count(old)
    if n != count:
        return {"verdict": "refused", "file": str(p), "found": n,
                "detail": f"{old!r} occurs {n} time(s) in {p.name}, expected {count}: make the swap unambiguous"}
    mutated = text.replace(old, new).encode("utf-8")

    def restore(*_):
        p.write_bytes(original)

    def interrupted(*_):
        restore()
        raise KeyboardInterrupt

    prev = {}
    for s in (signal.SIGINT, signal.SIGTERM):
        try:
            prev[s] = signal.signal(s, interrupted)       # put the file back on Ctrl+C too
        except (ValueError, OSError):                       # not the main thread: the finally still restores
            pass
    import base64
    note = _journal_file(p)
    try:
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(json.dumps({"file": str(p.resolve()), "original": base64.b64encode(original).decode("ascii"),
                                    "pid": os.getpid(), "started": _proc_start(os.getpid())}), encoding="utf-8")
    except OSError:
        note = None                                        # no journal: the finally below still restores
    try:
        p.write_bytes(mutated)
        passed, out = _until_caught((*first, test), cwd, timeout)
    finally:
        restore()
        if note:
            note.unlink(missing_ok=True)
        for s, h in prev.items():
            signal.signal(s, h)
    assert _sha(p.read_bytes()) == _sha(original), f"{p} was not restored"
    if passed is None:
        return {"verdict": "refused", "file": str(p), "detail": out}
    row = {"file": str(p), "swap": [old, new]}
    if passed:
        return {"verdict": "survived", **row, "test_output": out[-600:], "caught_output": ""}
    return {"verdict": "caught", **row, "test_output": "", "caught_output": out}


def mutate(plan, test, cwd=None, timeout=1800, roots=None):
    # a swap Git Bash rewrote is refused before anything runs: the test result would be about text nobody typed.
    # Only swaps from the command line: a --plan file is read by Python, never rewritten.
    rewritten = [r for r in (msys_refusal(m, Path(m["file"]).read_text(encoding="utf-8"), roots)
                             for m in plan if m.get("from_argv")) if r]
    if rewritten:
        return {"ok": False, "baseline": "not run", "results": rewritten, "caught": 0, "survived": 0,
                "refused": len(rewritten), "next": "MSYS_NO_PATHCONV=1 in front of the command"}
    began = time.monotonic()
    ok, out = run_test(test, cwd, timeout)
    if not ok:
        return {"ok": False, "baseline": "failed", "detail": out[-800:], "results": [],
                "next": "make the test pass on the untouched code first: a failure proves nothing yet"}
    # a broken rule can make its test wait for ever (2026-12-23: one such row held the heavy slot for 22 minutes, 8 more
    # to go). The bound is this computer's own time for the untouched code, 20 times over, so a slow one gets more.
    timeout = min(timeout, max(HANG_S, HANG_TIMES * (time.monotonic() - began)))
    results, hints = [], Hints(test, cwd, timeout)
    for m in plan:
        old, new = m["swap"]
        began = time.monotonic()
        r = mutate_once(m["file"], old, new, test, m.get("count", 1), cwd, timeout, hints.nodes(m))
        hints.learn(m, r.pop("caught_output", ""))
        r["why"], r["seconds"] = m.get("why", ""), round(time.monotonic() - began, 1)
        results.append(r)
    hints.save()
    survived = [r for r in results if r["verdict"] == "survived"]
    refused = [r for r in results if r["verdict"] == "refused"]
    return {"ok": not survived and not refused, "baseline": "passed", "results": results,
            "caught": sum(r["verdict"] == "caught" for r in results), "survived": len(survived),
            "refused": len(refused),
            "next": ("write a test that fails when this rule breaks: " + "; ".join(
                r.get("why") or f"{Path(r['file']).name}: {r['swap'][0]!r}" for r in survived)) if survived else
            ("fix the refused swaps" if refused else "")}


def proof_dir():
    """Where mutate proofs live: the checkout's shared state/ (a model may not write there: hard line 3)."""
    from ..core.settings import state_root
    return Path(os.environ.get("FIELDKIT_MUTATE_PROOFS") or (state_root(Path.cwd()) / "state" / "mutate-proofs"))


def write_proof(r, plan, test):
    """2026-10-28 (owner: a headless run may change a hook or guard for an approved plan item "with tests that prove
    the check still fails"): the record a commit of a guard file is checked against. Per file: the sha256 of its
    content (restored, so the content that is committed) and whether every mutation of it was caught. -> the path."""
    files = {}
    for m, res in zip(plan, r.get("results") or []):
        f = Path(m["file"]).resolve()                 # as the plan is read: from this process's folder
        e = files.setdefault(str(f), {"sha256": _sha(f.read_bytes()), "caught": 0, "other": 0})
        e["caught" if res.get("verdict") == "caught" else "other"] += 1
    if not files:
        return None
    d = proof_dir()
    d.mkdir(parents=True, exist_ok=True)
    rec = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "test": " ".join(test), "baseline": r.get("baseline"),
           "files": files}
    out = d / f"{_sha(repr(sorted((k, v['sha256']) for k, v in files.items())).encode())[:16]}.json"
    out.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    return out


def proven(path, data):
    """-> True when a mutate proof covers `path` with this exact content: at least one mutation, every one caught."""
    key, sha = str(Path(path).resolve()), _sha(data)
    for f in proof_dir().glob("*.json") if proof_dir().is_dir() else []:
        try:
            e = (json.loads(f.read_text(encoding="utf-8")).get("files") or {}).get(key)
        except (OSError, ValueError):
            continue
        if e and e.get("sha256") == sha and e.get("caught", 0) > 0 and not e.get("other"):
            return True
    return False


PLAN_GLOB = "tests/*mutations*.yaml"


def plan_rows(text):
    """-> [(row number, file, text to swap, count)] as `--plan` reads a plan's text; None when it is no list of rows."""
    try:
        plan = load_yaml(text) or []
    except yaml.YAMLError:
        return None
    if not isinstance(plan, list):
        return None
    return [(n, str(m["file"]).replace("\\", "/"), str(m["swap"][0]), int(m.get("count", 1)))
            for n, m in enumerate(plan, 1) if isinstance(m, dict) and m.get("file") and len(m.get("swap") or []) == 2]


def row_refusal(old, count, text):
    """-> "" when `mutate_once` would run this row on `text` (the file's content; None = no such file), else why it
    refuses it. The one rule, the tool's own: the text to swap occurs exactly `count` times."""
    if text is None:
        return "names a file that is gone"
    n = text.count(old)
    if n == count:
        return ""
    folded = n == 0 and " ".join(text.split()).count(" ".join(old.split())) == count
    return f"occurs {n} time(s), expected {count}" + (
        " (the plan has spaces where the file has line breaks: a quoted YAML text folds them; write one line, or "
        "\\n inside double quotes)" if folded else "")


def scan_plans(root=".", changed=None):
    """Every plan row the proof tool would refuse today. Text only: nothing runs, no file is written.

    G17.102 (2026-12-23): 266 of 3,548 rows on main named text that was no longer in the code (230 occurred 0 times,
    35 twice or more), one more than ten minutes earlier. A dead row proves nothing and says nothing: the test it once
    proved can stop holding its rule and every check stays green. Nobody read a plan after its first run.

    changed = the paths a branch touched: only plans among them, or naming one of them, are read (a push on a 2010
    laptop parses a few plans, not 369). -> (dead rows [{plan, row, file, why, old, count}], rows read, plans read);
    a plan the tool cannot read is row 0."""
    root = Path(root)
    texts, dead, rows, plans = {}, [], 0, 0

    def on_disk(rel):
        if rel not in texts:
            try:
                texts[rel] = (root / rel).read_bytes().decode("utf-8")
            except (OSError, UnicodeDecodeError):
                texts[rel] = None
        return texts[rel]

    for p in sorted(root.glob(PLAN_GLOB)):
        plan = p.relative_to(root).as_posix()
        text = on_disk(plan) or ""
        if changed is not None and plan not in changed and not any(f in text for f in changed):
            continue
        plans += 1
        found = plan_rows(text)
        if found is None:
            dead.append({"plan": plan, "row": 0, "file": plan, "why": "is not a list of {file, swap} rows", "old": "",
                         "count": 1})
            continue
        for n, f, old, count in found:
            if changed is not None and plan not in changed and f not in changed:
                continue
            rows += 1
            why = row_refusal(old, count, on_disk(f))
            if why:
                dead.append({"plan": plan, "row": n, "file": f, "why": why, "old": old, "count": count})
    return dead, rows, plans


def _git(root, *args, run=None):
    r = (run or fkproc.run)(["git", "-C", str(root), "-c", "core.quotepath=off", *args], capture_output=True,
                            text=True, encoding="utf-8")       # no time limit: a slow disk is slow, not dead
    return r.returncode, r.stdout or ""


def newly_dead(base, root=".", run=None):
    """The rows THIS branch killed or brought in dead: refused in the working tree, and at the merge base alive or
    not there. Judged by the branch's own diff, never the whole tree: a row another change killed is not this
    branch's red, and a change that was green before this check existed cannot turn main red after it merges.
    One `git show` per plan or file of the branch's own dead rows (none on a clean branch).
    -> None when git cannot name the merge base (nothing is judged), else [{plan, row, file, why, old, count, was}]."""
    rc, mb = _git(root, "merge-base", base, "HEAD", run=run)
    mb = mb.strip()
    if rc or not mb:
        return None
    changed = set()
    for args in (("diff", "--name-only", mb, "HEAD"), ("diff", "--name-only", "HEAD")):   # committed, and not yet
        changed |= set(_git(root, *args, run=run)[1].splitlines())
    changed.discard("")
    dead = scan_plans(root, changed)[0] if changed else []
    before = {}

    def at_base(rel):
        if rel not in before:
            rc, text = _git(root, "show", f"{mb}:{rel}", run=run)
            before[rel] = None if rc else text
        return before[rel]

    out = []
    for d in dead:
        plan_then = at_base(d["plan"])
        rows_then = plan_rows(plan_then) if plan_then is not None else []
        if d["row"] == 0:
            if rows_then is None:                          # the tool could not read it before this branch either
                continue
            was = "readable before this branch" if plan_then is not None else "new in this branch"
        elif not any((f, old, count) == (d["file"], d["old"], d["count"]) for _, f, old, count in rows_then or []):
            was = "new in this branch"
        elif row_refusal(d["old"], d["count"], at_base(d["file"])):
            continue                                       # dead before this branch: the standing count, not its red
        else:
            was = "alive before this branch"
        out.append({**d, "was": was})
    return out


SHOWN = 15                                                 # plans a screen shows before --all: a list to read, not a wall
CHECK_FIX = ("change the row's text to swap so that it is in the file exactly once (the rule the row breaks stays the "
             "same), then prove it: fieldkit mutate --plan PLAN -- TEST")


def plans_gate(root):
    """Preflight gate (fieldkit/method/preflight.yaml): -> None, or the first proof row this branch killed. The push
    is refused in a second, with the row named: no CI machine starts for it."""
    bad = newly_dead("origin/main", root)
    if not bad:
        return None
    d = bad[0]
    more = f" (and {len(bad) - 1} more: fieldkit mutate --check-plans origin/main)" if len(bad) > 1 else ""
    return (f"{d['plan']} row {d['row']} ({d['was']}) can no longer run: its text to swap {d['why']} in "
            f"{d['file']}{more}. {CHECK_FIX}")


def check_plans_main(argv, prog="fieldkit mutate"):
    """`fieldkit mutate --check-plans [BASE]`: exit 0 = every row read can run, 3 = a row cannot."""
    ap = argparse.ArgumentParser(prog=f"{prog} --check-plans", description=(
        "Read every proof plan (tests/*mutations*.yaml) and say which rows the tool would refuse today: the text to "
        "swap is no longer in the file exactly once. Text only, nothing runs. With BASE (origin/main): only the rows "
        "this branch killed or brought in dead."))
    ap.add_argument("base", nargs="?")
    ap.add_argument("--root", default=".")
    ap.add_argument("--all", action="store_true", help=f"every plan, not only the {SHOWN} with the most dead rows")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.base:
        dead = newly_dead(a.base, a.root)
        if dead is None:
            print(f"proof rows: git cannot name the merge base with {a.base}: nothing was judged")
            return 0
        d = {"ok": not dead, "base": a.base, "dead": dead, "next": CHECK_FIX if dead else ""}
    else:
        dead, rows, plans = scan_plans(a.root)
        d = {"ok": not dead, "dead": dead, "rows": rows, "plans": plans, "next": CHECK_FIX if dead else ""}

    def lines(d):
        out, by = [], {}
        for r in d["dead"]:
            if "was" in r:
                out.append(f"DEAD {r['plan']} row {r['row']} ({r['was']}): the text {r['why']} in {r['file']}")
            else:
                by.setdefault(r["plan"], []).append(r)
        most = sorted(by.items(), key=lambda kv: -len(kv[1]))      # the whole tree: one line a plan, the worst first
        for plan, rs in most if a.all else most[:SHOWN]:
            out.append(f"DEAD {len(rs):>3}  {plan}  rows {', '.join(str(r['row']) for r in rs)}")
        if len(most) > SHOWN and not a.all:
            out.append(f"... and {len(most) - SHOWN} more plan(s): add --all")
        if "base" in d:
            out.append(f"proof rows: {len(d['dead'])} row(s) this branch killed or brought in dead (against {d['base']})")
        else:
            out.append(f"proof rows: {len(d['dead'])} of {d['rows']} row(s) can no longer run ({len(by)} of "
                       f"{d['plans']} plans)")
        return out

    emit(d, a.json, lines)
    return 0 if d["ok"] else 3


def _lines(d):
    if d.get("baseline") == "failed":
        return ["REFUSED: the test fails on the untouched code", d["detail"][-400:]]
    out = []
    for r in d["results"]:
        tag = {"caught": "CAUGHT  ", "survived": "SURVIVED", "refused": "REFUSED "}[r["verdict"]]
        what = r["detail"] if r.get("msys") else r.get("why") or (
            f"{r['swap'][0]!r} -> {r['swap'][1]!r}" if r.get("swap") else r.get("detail", ""))
        out.append(f"{tag} {Path(r['file']).name}: {what}")
    slow = [r for r in d["results"] if r.get("seconds", 0) > 30]
    if slow:
        out.append(f"SLOW: {len(slow)} row(s) took over 30 s each. Name the test that catches the row: `tests: [FILE::TEST]`")
    out.append(f"{d['caught']} caught, {d['survived']} survived, {d['refused']} refused")
    return out


def main(argv=None, prog="fieldkit mutate"):
    argv = list(argv or [])
    if argv[:1] == ["--check-plans"]:          # G17.102: do the plans still match the code? text only, no test command
        return check_plans_main(argv[1:], prog)
    if argv == ["--staged"]:                   # hooks/pre-commit
        bad = staged_now()
        for f in bad:
            print(f"{f}: fieldkit mutate is testing this file now, and the staged copy holds its broken line. "
                  f"NEXT: when that run ends, `git add {f}` and commit again")
        return 1 if bad else 0
    # --help needs no command after --: `fieldkit cards check` asks every tool for its help (2026-10-18: refused)
    if "--" not in argv and any(x in ("-h", "--help") for x in argv):
        argv = argv + ["--"]
    if "--" not in argv:
        print("REFUSED: give the test command after --, e.g. fieldkit mutate F --swap A B -- pytest -q")
        return 2
    i = argv.index("--")
    own, test = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?")
    ap.add_argument("--swap", nargs=2, metavar=("OLD", "NEW"))
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--plan", help="YAML list of {file, swap: [OLD, NEW], why}")
    ap.add_argument("--check-plans", action="store_true",
                    help="as the first word: list the plan rows that can no longer run (text only; add BASE for your branch's)")
    ap.add_argument("--all", action="store_true", help="with --check-plans: every plan, not only the worst")
    ap.add_argument("--cwd")
    ap.add_argument("--timeout", type=float, default=1800)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(own)
    if not test:
        print("REFUSED: no test command after --")
        return 2
    if a.plan:
        plan = load_yaml(Path(a.plan).read_text(encoding="utf-8")) or []
    elif a.file and a.swap:
        plan = [{"file": a.file, "swap": a.swap, "count": a.count, "from_argv": True}]
    else:
        print("REFUSED: give FILE --swap OLD NEW, or --plan FILE")
        return 2
    for m in plan:
        if not Path(m.get("file", "")).is_file() or len(m.get("swap") or []) != 2:
            print(f"REFUSED: bad mutation {m!r}")
            return 2
    from ..core import preflight               # the one run guard (2026-10-26); a STOP refuses with exit 2
    from .. import admission                    # a heavy job: it waits for a slot of the machine-wide gate (stage O4)
    with admission.admitted("mutate", f"mutate {Path(plan[0]['file']).name}"):
        r = preflight.call("fieldkit mutate", "test", mutate, plan, test, a.cwd, a.timeout,
                           refused={"ok": False, "baseline": "not run", "results": [], "caught": 0, "survived": 0,
                                    "refused": 0})
    if r.get("baseline") == "passed":
        r["proof"] = str(write_proof(r, plan, test) or "")
    emit(r, a.json, _lines)
    return 0 if r["ok"] else (2 if r.get("baseline") in ("failed", "not run") else 3)
