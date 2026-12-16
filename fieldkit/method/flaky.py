# Version: 1.2.0 · updated 26-12-11 (the automatic flaky list of dispatcher batches)
"""fieldkit flaky: a test that fails sometimes is measured, explained and fixed, never only logged.

2026-10-16: tests/test_peers.py was written to state/flaky-tests.log at 10:58 and again at 12:01 and nothing read the
log; by evening it refused three commits. The cause took a hand-made loop (run the file 10 times), a pytest warning
(the real error was an exception in a thread, shown only as PytestUnhandledThreadExceptionWarning) and reading the
code: on Windows every test in one pytest process named its pipe after the same pid. Each of those steps is here.

    fieldkit flaky repeat TEST... [-n 10]   failure rate over n fresh runs -> REAL (every run) | FLAKY k/n | STABLE;
                                            the first failure and any swallowed thread exception, and the scan's
                                            findings for the test's file
    fieldkit flaky log [-n 5]               every test in state/flaky-tests.log, measured again (exit 3 while any is
                                            still flaky: a logged flake is a defect with a test, not a note)
    fieldkit flaky scan [PATH...]           names tests can collide on: fixed named pipes, fixed TCP ports, Global\\
                                            mutexes, names built from the pid (os.getpid() in a pipe/socket/lock name)
    fieldkit flaky list                     the tests batch CI skips (fieldkit/desk/flaky.yaml)
    fieldkit flaky drop NODE...             the cause is fixed: take the test off the list (then commit the file)

The list fills itself. A red dispatcher batch re-runs only its failed jobs, once (`judge`). A test that failed and then
passed is recorded with date, run link and count, and the batch is green. `carry` writes the record into the next batch
the dispatcher builds, so it reaches main with no pull request of its own. CI skips listed tests in batch runs only.
"""
import json
import os
import re
import subprocess
import time
from fieldkit import proc as fkproc
import sys
import tempfile
from pathlib import Path
from ..core.settings import state_root as _state_root

ROOT = Path(__file__).resolve().parents[2]
LOG = _state_root(ROOT) / "state" / "flaky-tests.log"

_THREAD = re.compile(r"PytestUnhandledThreadExceptionWarning: Exception in thread [^\n]*\n(.*?)(?:\n\n|\Z)", re.S)
_ERR = re.compile(r"^E\s+.*$", re.M)

# (kind, regex over source): names that live in the whole operating system, not in a test's own folder
GLOBAL_NAMES = (
    ("named pipe", re.compile(r"""\\\\\\\\\.\\\\pipe\\\\|r?["']\\\\\\\\\.\\\\pipe""")),
    ("named pipe", re.compile(r"\\\\\.\\pipe\\")),
    ("fixed TCP port", re.compile(r"""\.bind\(\s*\(\s*["'][\w.:]*["']\s*,\s*([1-9]\d{2,4})\s*\)""")),
    ("fixed TCP port", re.compile(r"""\b(?:port|PORT)\s*=\s*([1-9]\d{3,4})\b""")),
    ("global mutex/event", re.compile(r"""["']Global\\\\""")),
    ("pid-derived name", re.compile(r"""(?:pipe|sock|lock|mutex|endpoint)\w*\s*[=(+].{0,40}os\.getpid\(\)""", re.I)),
)


def run_once(test, cwd=ROOT, timeout=900):
    bt = tempfile.mkdtemp(prefix="fkflaky-")
    r = fkproc.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--basetemp", bt, "-rw",
                        test], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout)
    out = r.stdout + r.stderr
    return {"ok": r.returncode == 0, "rc": r.returncode, "errors": _ERR.findall(out)[:6],
            "thread": [m.strip()[-600:] for m in _THREAD.findall(out)][:2]}


def verdict(fails, n):
    return "STABLE" if not fails else ("REAL" if fails == n else f"FLAKY {fails}/{n}")


def scan(paths=None):
    """-> [{file, line, kind, text}] OS-wide names in the code under test and in the tests."""
    paths = [Path(p) for p in (paths or [ROOT / "fieldkit", ROOT / "tests"])]
    out = []
    for base in paths:
        files = [base] if base.is_file() else sorted(base.rglob("*.py"))
        for f in files:
            try:
                lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for n, line in enumerate(lines, 1):
                if line.lstrip().startswith("#"):
                    continue
                for kind, rx in GLOBAL_NAMES:
                    if rx.search(line):
                        out.append({"file": str(f.relative_to(ROOT) if f.is_relative_to(ROOT) else f), "line": n,
                                    "kind": kind, "text": line.strip()[:120]})
                        break
    return out


def _module_of(test):
    """tests/test_x.py::name -> the fieldkit modules that test file imports (to scan the code it exercises)."""
    f = ROOT / test.split("::")[0]
    mods = set()
    try:
        for m in re.finditer(r"^\s*from fieldkit(?:\.([\w.]+))? import ([\w, ]+)", f.read_text(encoding="utf-8"), re.M):
            pkg = (m.group(1) or "").replace(".", "/")
            for name in m.group(2).split(","):
                p = ROOT / "fieldkit" / pkg / f"{name.strip()}.py"
                if p.is_file():
                    mods.add(p)
                d = ROOT / "fieldkit" / pkg / name.strip()
                if d.is_dir():
                    mods.update(d.glob("*.py"))
    except OSError:
        pass
    return sorted(mods)


def repeat(tests, n=10, run=run_once):
    rows = []
    for t in tests:
        runs = [run(t) for _ in range(n)]
        fails = [r for r in runs if not r["ok"]]
        first = fails[0] if fails else None
        hints = scan([ROOT / t.split("::")[0], *_module_of(t)]) if fails else []
        rows.append({"test": t, "runs": n, "failed": len(fails), "verdict": verdict(len(fails), n),
                     "errors": first["errors"] if first else [], "thread": first["thread"] if first else [],
                     "collision_hints": hints[:8]})
    return rows


def logged(log=LOG):
    """Unique tests named in the flaky log, newest last."""
    if not Path(log).is_file():
        return []
    seen = {}
    for line in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.search(r"passed when run again: (\S+)", line)
        if m:
            seen.pop(m.group(1), None)
            seen[m.group(1)] = line[:19]
    return list(seen)


# -- the automatic list: what a dispatcher batch proved flaky ----------------------------------------------------------
LIST = "fieldkit/desk/flaky.yaml"
BATCH_HEADS = ("night/dispatch-", "night/batch-")
WAIT_DONE_S = 1800      # a red batch waits this long for its other jobs (GitHub re-runs only a finished run)
SWAP_S = 600            # ... and this long for GitHub to replace the old red check runs after a re-run
_HEAD = ("# Tests that failed in a dispatcher batch and passed when only the failed jobs ran again (fieldkit/method/flaky.py).\n"
         "# The dispatcher writes this file inside the next batch it builds. CI skips a listed test in batch runs only and\n"
         "# reports it as `quarantined`; a pull request's own CI still runs it. Fix the cause, then: fieldkit flaky drop NODE\n")


def parse_list(text):
    """-> {node: {"first", "last", "run", "count"}}. A malformed file fails loud (never silently skips tests)."""
    import yaml
    tests = (yaml.safe_load(text or "") or {}).get("tests") or {}
    if not isinstance(tests, dict) or any(not isinstance(v, dict) or "::" not in str(k) for k, v in tests.items()):
        raise ValueError(f"{LIST}: `tests:` must map a test id (file::test) -> its record")
    return tests


def load_list(path=None):
    p = Path(path or ROOT / LIST)
    return parse_list(p.read_text(encoding="utf-8")) if p.is_file() else {}


def dump_list(tests):
    import yaml
    return _HEAD + yaml.safe_dump({"tests": {k: tests[k] for k in sorted(tests)}}, sort_keys=False, width=4000)


def batch_run(head_ref=None):
    """True inside the CI run of a batch pull request; only there is a listed test skipped."""
    head_ref = os.environ.get("GITHUB_HEAD_REF", "") if head_ref is None else head_ref
    return head_ref.startswith(BATCH_HEADS)


def quarantined(selected, head_ref=None, path=None):
    """-> {node: record} to skip in this run: listed tests of a selected file, in a batch run only."""
    if not batch_run(head_ref):
        return {}
    files = {s.replace("\\", "/") for s in selected} if selected else None
    return {n: r for n, r in load_list(path).items() if files is None or n.split("::", 1)[0] in files}


TTL_DAYS = 14           # a quarantine lasts this long from its first day, then it is red until fixed or dropped
REPAIR_ROW = "G15.44"   # the plan row that owns repairing a quarantined test (override per record with `row:`)


def status(rec, today=None):
    """-> {"age": days since first, "expires": YYYY-MM-DD, "expired": bool, "row": repair row} for one list record."""
    import datetime as dt
    day = dt.date.fromisoformat(today) if isinstance(today, str) else (today or dt.datetime.now(dt.timezone.utc).date())
    try:
        first = dt.date.fromisoformat(str(rec.get("first") or day)[:10])
        exp = dt.date.fromisoformat(str(rec["expires"])[:10]) if rec.get("expires") else first + dt.timedelta(days=TTL_DAYS)
    except ValueError:
        first = exp = day - dt.timedelta(days=1)          # an unreadable date fails closed: expired
    return {"age": (day - first).days, "expires": exp.isoformat(), "expired": day > exp,
            "row": str(rec.get("row") or REPAIR_ROW)}


def describe(node, rec, today=None):
    st = status(rec, today)
    return (f"{node}: flaky x{rec.get('count')}, age {st['age']} d, expires {st['expires']}"
            f"{' EXPIRED' if st['expired'] else ''}, repair row {st['row']}, last {rec.get('last')}, {rec.get('run')}")


def _main_list(repo):
    r = fkproc.run(["git", "-C", str(repo), "show", f"refs/remotes/origin/main:{LIST}"], capture_output=True,
                   text=True, encoding="utf-8", errors="replace", timeout=60)
    try:
        return parse_list(r.stdout) if r.returncode == 0 else {}
    except ValueError:
        return {}


def _pending_path(slug):
    from . import dispatch
    return dispatch.home(slug) / "flaky-pending.json"


def pending(slug):
    from . import dispatch
    return dispatch._read(_pending_path(slug), {})


def record(slug, nodes, run, now=None, main=None):
    """Remember tests proven flaky until they are in main. count = every time it was proven."""
    from . import dispatch
    day = time.strftime("%Y-%m-%d", time.gmtime(now or time.time()))
    have, main = pending(slug), main or {}
    for n in nodes:
        old = max((have.get(n) or {}, main.get(n) or {}), key=lambda r: int(r.get("count", 0)))
        have[n] = {"first": old.get("first", day), "last": day, "run": run, "count": int(old.get("count", 0)) + 1}
        have[n].update({k: old[k] for k in ("expires", "row") if old.get(k)})
    dispatch._write(_pending_path(slug), have)
    return {n: have[n] for n in nodes}


def carry(work, slug=None, who=()):
    """Write the pending records into the batch being built in `work` and commit them. -> the node ids written."""
    from . import dispatch
    f = Path(work) / LIST
    if not f.is_file():
        return []
    if slug is None:
        from ..core import sync
        slug = sync._slug(str(work))
    have = pending(slug) if slug else {}
    if not have:
        return []
    main = _main_list(work)
    left = {n: r for n, r in have.items() if int((main.get(n) or {}).get("count", 0)) < r["count"]}
    if left != have:                                      # in main: forgotten here, so `flaky drop` stays dropped
        dispatch._write(_pending_path(slug), left)
    tests = load_list(f)
    new = {n: r for n, r in left.items() if int((tests.get(n) or {}).get("count", 0)) < r["count"]}
    if not new:
        return []
    f.write_text(dump_list(dict(tests, **new)), encoding="utf-8", newline="\n")
    for args in (["add", "--", LIST], [*who, "commit", "-m", "batch: flaky tests recorded (fieldkit/desk/flaky.yaml)"]):
        r = fkproc.run(["git", "-C", str(work), *args], capture_output=True, text=True, timeout=300)
        if r.returncode:                                  # refused: the batch is built without it, the record stays
            fkproc.run(["git", "-C", str(work), "checkout", "HEAD", "--", LIST], capture_output=True, timeout=60)
            return []
    return sorted(new)


def _run_ids(checks):
    ids = {str(c.get("details_url") or "").partition("/actions/runs/")[2].split("/")[0] for c in checks}
    return sorted(i for i in ids if i.isdigit())


def _failed_nodes(gh, failed):
    from . import cihang, strikes
    nodes = set()
    for c in [x for x in failed if not str(x.get("name", "")).startswith("test (")][:6]:   # `test (os)` only adds up
        log = gh.log(c.get("id"))
        nodes |= strikes.failed_tests(log)
        hung = cihang.hung_node("\n".join(log))
        if hung:
            nodes.add(hung)
    return sorted(nodes)


def judge(repo, gh, b, runs, v, now, rep, dry_run=False):
    """The dispatcher's hook on a batch verdict. A first red re-runs only the failed jobs, once, and reads as pending;
    green after that records the tests that had failed. -> the verdict the dispatcher acts on."""
    from . import dispatch
    if dry_run:
        return v
    r = b.get("reran")
    failed = [c for c in runs if (c.get("conclusion") or "").lower() in dispatch.RED]
    if r is None:
        ids = _run_ids(failed)
        if v != "red" or not ids:
            return v
        since = b.setdefault("red_since", now)
        if any(c.get("status", "completed") != "completed" for c in runs):
            return "pending" if now - since < WAIT_DONE_S else v
        nodes = _failed_nodes(gh, failed)
        answers = [gh.rerun_failed(i) for i in ids]
        if any(isinstance(a, tuple) and a[0] for a in answers):
            return v                                       # GitHub refused the re-run: the red stands
        run = f"https://github.com/{gh.slug}/actions/runs/{ids[0]}"
        b["reran"] = {"old": [c.get("id") for c in failed], "tests": nodes, "at": now, "run": run}
        rep["notes"].append(f"#{b['pr']} red: its failed jobs run once more before anyone is blamed")
        dispatch.journal(gh.slug, "batch-rerun", pr=b["pr"], tests=nodes, run=run)
        return "pending"
    if v == "red":
        if now - r["at"] < SWAP_S and {c.get("id") for c in failed} & set(r["old"]):
            return "pending"                               # GitHub still shows the old red runs
        dispatch.journal(gh.slug, "batch-red", pr=b["pr"], members=b["members"], tests=r["tests"], run=r["run"])
    elif v == "green" and not r.get("recorded"):
        r["recorded"] = True
        if r["tests"]:
            record(gh.slug, r["tests"], r["run"], now, _main_list(repo))
            rep["notes"].append(f"#{b['pr']} green on the re-run: flaky, listed: {', '.join(r['tests'][:3])}")
            dispatch.journal(gh.slug, "flaky", pr=b["pr"], tests=r["tests"], run=r["run"])
        else:
            rep["notes"].append(f"#{b['pr']} green on the re-run: no test id in the failed log, nothing listed")
    return v


def lines(rows):
    out = []
    for r in rows:
        out.append(f"  {r['verdict']:<12} {r['test']}  ({r['failed']} of {r['runs']} runs failed)")
        out += [f"      {e}" for e in r["errors"][:3]]
        for t in r["thread"]:
            out.append("      exception in a thread (pytest shows it only as a warning):")
            out += [f"        {l}" for l in t.splitlines()[-4:]]
        for h in r["collision_hints"]:
            out.append(f"      shared OS name? {h['kind']} at {h['file']}:{h['line']}: {h['text']}")
    bad = [r for r in rows if r["verdict"] != "STABLE"]
    out.append("FLAKY: " + ("none - every test passed every run" if not bad else
                            f"{len(bad)} test(s) not stable; fix the cause (a shared OS name, a timing assumption), then "
                            f"repeat until STABLE"))
    return out


def main(argv=None, prog="fieldkit flaky"):
    import argparse
    ap = argparse.ArgumentParser(prog=prog)
    ap.add_argument("action", choices=["repeat", "log", "scan", "list", "drop"])
    ap.add_argument("targets", nargs="*")
    ap.add_argument("-n", type=int, default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check", action="store_true", help="list: exit 3 while a quarantine is expired")
    a = ap.parse_args(argv)
    if a.action == "list":
        tests = load_list()
        late = sum(status(r)["expired"] for r in tests.values())
        print(json.dumps(tests, indent=1) if a.json else "\n".join(
            [f"  {describe(n, r)}" for n, r in sorted(tests.items())] +
            [f"FLAKY LIST: {len(tests)} test(s) skipped in batch CI, {late} expired" +
             (" - fix the cause, then fieldkit flaky drop NODE" if tests else "")]))
        return 3 if late and a.check else 0
    if a.action == "drop":
        tests = load_list()
        unknown = [n for n in a.targets if n not in tests]
        if unknown or not a.targets:
            print("FLAKY: not on the list: " + (", ".join(unknown) or "(name a test id)"))
            return 2
        for n in a.targets:
            del tests[n]
        (ROOT / LIST).write_text(dump_list(tests), encoding="utf-8", newline="\n")
        print(f"FLAKY LIST: dropped {len(a.targets)}\nNEXT: commit {LIST}")
        return 0
    if a.action == "scan":
        found = scan(a.targets or None)
        print(json.dumps(found, indent=1) if a.json else
              "\n".join([f"  {f['kind']:<20} {f['file']}:{f['line']}: {f['text']}" for f in found] +
                        [f"SCAN: {len(found)} OS-wide name(s); a test that uses one needs its own (see tests/test_peers.py reg)"]))
        return 0
    tests = a.targets if a.action == "repeat" else logged()
    if not tests:
        print("FLAKY: nothing to measure" + (" (the log is empty)" if a.action == "log" else ""))
        return 0
    rows = repeat(tests, n=a.n or (10 if a.action == "repeat" else 5))
    print(json.dumps(rows, indent=1) if a.json else "\n".join(lines(rows)))
    return 3 if any(r["verdict"] != "STABLE" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
