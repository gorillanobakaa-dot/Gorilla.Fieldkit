"""No timer kills, cancels or takes over on time alone (owner 2026-12-11, emergency audit L2).

Why: the keeper cancelled every CI run older than 30 min, queued ones included. With about 20 PRs sharing the runners
every run went to the back of the queue and read as red. A slow queue at the post office is not a closed post office.

The rule (rules/CORE.md LONG HORIZON, "idle is not dead"): act on PROOF only (the process is gone, the job failed, the
lock owner's PID is dead). Where a time limit must exist it counts only while the thing runs, never while it waits.

fieldkit timers              the inventory table (also docs/LONG-HORIZON-TIMERS.md)  (fk timers)
fieldkit timers check        exit 3 when a function that kills/cancels/stops AND reads a clock is not in the inventory,
                             or an entry has no written reason, or an entry's basis is "time"  (a test runs it in CI)
fieldkit timers write        rewrite docs/LONG-HORIZON-TIMERS.md from the inventory

The inventory is data: fieldkit/lifecycle/timers.yaml. Each entry: where (path:function), acts_on, trigger, basis, reason.
basis:  proof     the trigger is a fact (process gone, failure recorded, owner dead, step ended)
        runtime   a limit on a process THIS code started and waits for; it counts only while that process runs
        symptom   a measured fault (a flood of windows, a core spinning), not elapsed time
        waiter    the waiter gives up and says who holds the lock; it never breaks a live holder
        report    time only decides what is SHOWN (one line); nothing is stopped
        fixed     was time only; now fixed (the row says how)
        time      NOT ALLOWED: the check fails on it
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).resolve().parent
INVENTORY = HERE / "timers.yaml"
ROOT = HERE.parent.parent
DOC = ROOT / "docs" / "LONG-HORIZON-TIMERS.md"
BASES = ("proof", "runtime", "symptom", "waiter", "report", "fixed")
STOP_CALLS = re.compile(r"^(kill|terminate|cancel|kill_tree|killpg|_stop_tree|stop_pid)$")
CLOCK = re.compile(r"time\.time|monotonic|perf_counter|deadline|timeout|older|\bage_|_age\b|\bidle|stale|elapsed|expire|"
                   r"\bttl\b|\bwall|\bnow\s*-|datetime\.now")


def _name(call):
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")


VERBS = ("cancel", "archive_session", "taskkill", "depose", "failover")


def _verb(n):
    """True when a call passes a stopping verb as data (a CI cancel, archive_session, taskkill, depose)."""
    return any(isinstance(c, ast.Constant) and c.value in VERBS for a in n.args for c in ast.walk(a))


MAY_STOP = re.compile(r"kill|terminate|cancel|_stop_tree|stop_pid|" + "|".join(VERBS))


def _tree(src):
    """The parsed file; an empty one when it has no stopping word or does not parse, so nothing is found in it."""
    try:
        return ast.parse(src if MAY_STOP.search(src) else "")
    except SyntaxError:
        return ast.parse("")


def scan(root=None, only=None):
    """-> {"path:function": [clock words]} for each function that stops something and (for a plain kill call) reads a
    clock; a stopping VERB is listed whether or not it reads one (pure).
    only: the files a push changed (shippreflight.read_changed); None reads every file."""
    from ..method.shippreflight import product_files
    top, out = Path(root or ROOT / "fieldkit").parent, {}
    for f in product_files(top, only):
        rel = f.relative_to(top).as_posix()
        for name, words in _in_file(f.read_text(encoding="utf-8", errors="ignore")):
            out[f"{rel}:{name}"] = words
    return out


def _stops(fn):
    """-> (it says a stopping VERB, it stops something at all)"""
    calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
    verb = any(_verb(n) for n in calls)
    return verb, verb or any(STOP_CALLS.match(_name(n) or "-") for n in calls)


def _in_file(src):
    """-> (function, its clock words) for each function of one file that stops something."""
    lines = src.splitlines()
    for fn in ast.walk(_tree(src)):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        verb, stops = _stops(fn)
        if not stops:
            continue
        body = "\n".join(lines[fn.lineno - 1:fn.end_lineno])
        words = sorted({m.group(0).strip() for m in CLOCK.finditer(body)})
        if words or verb:
            yield fn.name, words or ["(verb)"]


def load(path=None):
    data = load_yaml(Path(path or INVENTORY).read_text(encoding="utf-8")) or {}
    return data.get("timers") or []


def check(root=None, inventory=None, only=None):
    """-> [finding text]. Empty = pass. only: read these files' code; the inventory is always read whole."""
    rows = load(inventory)
    where = {}
    for r in rows:
        where.setdefault(r.get("where"), []).append(r)
    out = []
    for r in rows:
        w = r.get("where", "?")
        if r.get("basis") not in BASES:
            out.append(f"{w}: basis {r.get('basis')!r} is not allowed (one of {', '.join(BASES)}): a kill, cancel, "
                       "takeover or archive on time alone is forbidden; act on proof or report once")
        elif r.get("basis") == "fixed" and re.search(r"\b\d+\s*(min|minutes|h|hours|days?)\b", str(r.get("trigger") or "")):
            out.append(f"{w}: basis fixed, but the trigger still names a time ({r.get('trigger')!r}): write what the "
                       "trigger is now (proof or a report), or the row is not fixed")
        elif not str(r.get("reason") or "").strip() or len(str(r["reason"]).split()) < 4:
            out.append(f"{w}: write the reason (what the proof or the run-time limit is)")
        for k in ("acts_on", "trigger"):
            if not str(r.get(k) or "").strip():
                out.append(f"{w}: {k} is empty")
    for w in scan(root, only):
        if w not in where:
            out.append(f"{w}: stops, cancels or ends something AND reads a clock, but is not in "
                       "fieldkit/lifecycle/timers.yaml. Act on PROOF (process gone, failure recorded), or add a row "
                       "with basis runtime|symptom|waiter|report and a written reason (fieldkit timers)")
    return out


def table(rows=None):
    rows = load() if rows is None else rows
    lines = ["| Where | What it acts on | Trigger | Basis | Why it is safe |", "|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda x: (x["basis"] == "proof", x["where"])):
        lines.append("| `{where}` | {acts_on} | {trigger} | {basis} | {reason} |".format(
            **{k: str(r.get(k, "")).replace("|", "/").replace("\n", " ") for k in ("where", "acts_on", "trigger", "basis", "reason")}))
    return "\n".join(lines)


HEAD = """# Long-horizon timers: nothing is killed, cancelled or taken over on time alone

Owner, 2026-12-11: "We can't afford some stupid hook sabotaging the whole harness. 400-500 PRs in the queue take hours
or days." A slow queue at the post office is not a closed post office: **slow is not stuck**.

**Rule** (rules/CORE.md LONG HORIZON): act on proof only (the process is gone, the job failed, the lock owner's PID is
dead). A time limit counts only while the thing runs, never while it waits. A lock time limit belongs to the waiter
(it gives up and says who holds the lock), never to the holder.

**What happened.** The keeper cancelled every CI run older than 30 minutes, queued ones included. About 20 PRs shared the
runners, so every run went to the back of the queue and read as red.

**Basis** (the check refuses `time`): `proof` a fact; `runtime` a limit on a process this code started and waits for;
`symptom` a measured fault, not elapsed time; `waiter` the waiter gives up, the holder is never broken; `report` time
only decides what is shown; `fixed` was time only, now fixed.

`fk timers` shows this table; `fk timers check` fails when new code kills, cancels, stops or archives AND reads a clock
and has no row here. The table is data: `fieldkit/lifecycle/timers.yaml`; this file is written by `fieldkit timers write`.

"""


def render():
    return HEAD + table() + "\n"


def stale_doc(doc=None):
    """-> [finding]: the page a person reads is not what the inventory writes (2026-12-22: a new row passed `check` here
    and turned CI red one full run later)."""
    p = Path(doc or DOC)
    if p.is_file() and p.read_text(encoding="utf-8").replace("\r\n", "\n") == render():
        return []
    return [f"docs/{p.name} is not what the inventory writes: run `fieldkit timers write`"]


#: a change to one of these judges every file again: the gate's own program and its inventory
WHOLE = ("fieldkit/lifecycle/timers.py", "fieldkit/lifecycle/timers.yaml")



def _asked(argv):
    """-> the files `--changed LIST` names (the push gate), or None: read every file."""
    if "--changed" not in argv[:-1]:
        return None
    from ..method.shippreflight import read_changed
    return read_changed(argv[argv.index("--changed") + 1], WHOLE)


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in a
    a = [x for x in a if x != "--json"]
    verb = a[0] if a else "show"
    if verb == "check":
        f = check(only=_asked(a)) + stale_doc()
        print(json.dumps({"findings": f}) if as_json else "\n".join(f) or "PASS: every stop that reads a clock acts on proof, a run-time limit, a symptom or only reports")
        if f:
            print("NEXT: fieldkit timers   (the inventory); fix the code to act on proof, then add the row")
        return 3 if f else 0
    if verb == "write":
        DOC.write_text(render(), encoding="utf-8", newline="\n")   # git holds LF: CRLF made the page "changed" on Windows
        print(f"wrote {DOC}")
        return 0
    if verb in ("show", "list"):
        rows = load()
        if as_json:
            print(json.dumps(rows, ensure_ascii=False))
        else:
            n = {b: sum(1 for r in rows if r["basis"] == b) for b in BASES}
            print("Left running, slow is not stuck: nothing here stops anything on time alone.")
            print(", ".join(f"{b} {c}" for b, c in n.items() if c), f"({len(rows)} places)")
            print(table(rows))
        return 0
    usage = "usage: fieldkit timers [show|check [--changed LIST]|write] [--json]"
    if verb in ("-h", "--help", "help"):
        print(usage)
        return 0
    print(usage, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
