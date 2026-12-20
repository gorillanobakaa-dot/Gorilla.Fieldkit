"""fk relapse: which failures came back after a promise to repair them, on one screen a person can read.

    fk relapse                  the last result, worst first
    fk relapse PATH ...         read a session log (md, txt, jsonl, SQLite, zip; 1 GB is fine), then show the result
    fk relapse debts            what is owed: each failure seen twice, until a commit with a test repairs it
    fk relapse open             the whole report as text
    fk relapse --json           the last result as data

The counting is done by gorilla-audit (rust/gorilla-audit), with no AI model. Its own verbs (scan, check, rules, pay)
pass through unchanged. The screen follows docs/ui/COOKBOOK.md through fieldkit/ui/layout.py."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from ..core import settings
from ..ui import layout

ENGINE = ("scan", "check", "rules", "pay")         # the program's own verbs: nothing is added to them
ROWS = 8                                           # the screen is one page; the report has the rest

#: the rule ids of rust/gorilla-audit in everyday words; an id that is not here is shown as it is
PLAIN = {
    "tool-timeout": "a command ran out of time", "tool-missing-path": "a file that is not there",
    "tool-traceback": "a program crashed", "ci-run-fail": "a GitHub check run failed",
    "ci-test-fail": "a test failed on GitHub", "ci-shard-fail": "a part of the test run failed",
    "main-red": "the main branch was broken", "router-unknown-command": "a command that does not exist",
    "tool-usage": "a command typed wrongly", "job-refused-start": "a job was refused at its start",
    "router-process-loop": "one program start per file", "action-declined": "an action was declined",
    "router-heavy-work": "heavy work outside the guard", "merge-conflict": "two changes did not fit together",
    "branch-behind": "a branch fell behind main", "owner-again": "you had to say it again",
    "gate-archive": "closing a session was refused", "report-check-fail": "a report broke its own rules",
    "loop-dead": "a background loop had stopped", "release-refused": "a release was refused",
    "installed-stale": "the installed copy was old", "job-failed": "a job failed", "router-other": "a command was refused",
    "owner-stopped": "you had to stop it", "ci-two-strikes": "a change failed twice on GitHub",
    "gate-other": "a step was refused", "merge-queue-stuck": "the merge queue stood still",
}


def folder() -> Path:
    return Path(os.environ.get("FIELDKIT_RELAPSE_DIR") or (settings.state_root() / "state" / "relapse"))


def result(where: Path) -> dict | None:
    try:
        return json.loads((where / "relapse.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _day(stamp) -> str:
    return str(stamp or "?")[:10]


def lines(r: dict) -> list[str]:
    """The middle of the screen: what came back, the jobs started again, what was read."""
    back = [f for f in r.get("failures", []) if f.get("after_first_promise") or f.get("after_called_fixed")]
    back.sort(key=lambda f: -max(f.get("after_first_promise", 0), f.get("after_called_fixed", 0)))
    out = [f"{len(back)} kinds of failure came back after a promise to repair them, or after 'fixed'.",
           f"Read: {_day(r.get('period', {}).get('from'))} to {_day(r.get('period', {}).get('to'))}, "
           f"{r.get('events', 0):,} events, {r.get('errors', 0):,} errors."]
    if back:
        rows = [f"  {max(f.get('after_first_promise', 0), f.get('after_called_fixed', 0)):>5}  "
                f"{PLAIN.get(f['rule'], f['rule'])}" for f in back[:ROWS]]
        if len(back) > ROWS:
            rows.append(f"         and {len(back) - ROWS} more kinds, in the report")
        out += layout.section("Came back (times)", rows)
    jobs = r.get("jobs") or {}
    if jobs.get("extra_starts"):
        top = (jobs.get("started_again") or [{}])[0]
        out += layout.section("Jobs started again", [
            f"  {jobs['extra_starts']:>5}  starts of a job that had already run",
            f"  {top.get('starts', 0):>5}  starts of one single job (the worst)"])
    quiet = [s for s in r.get("sources", []) if s.get("note") not in (None, "", "not text")]     # a picture has no words
    if quiet:
        out += layout.section("Not read whole", [f"  {Path(str(s.get('name'))).name[:50]}: {s.get('note')}" for s in quiet[:3]])
    return out


def screen(where: Path) -> int:
    r = result(where)
    if r is None:
        layout.show("RELAPSE  which failures came back", [
            "Nothing has been read yet.", "",
            "Give it a session log. It reads the file here, with no network and no AI model.",
            "", *layout.keybox([("fk relapse FILE", "read one file (md, txt, jsonl, SQLite, zip)"),
                                ("fk man relapse", "how it works, with examples")])],
            "Next: fk relapse FILE")
        return 0
    if not r.get("events"):                            # nothing read is not "nothing came back" (owner, 2026-12-20)
        layout.show("RELAPSE  which failures came back", [
            "No session was found in what you gave it, so nothing was counted.",
            "It reads conversation logs: who said what, which commands ran, what failed.",
            "A written report or a note about a session has none of that.", "",
            *layout.keybox([("fk relapse FILE", "give it the session log itself (.jsonl, an export .md, a zip)")])],
            "Next: fk relapse SESSION-LOG")
        return 3
    body = lines(r) + [""] + layout.keybox([
        ("fk relapse open", "the whole report"),
        ("fk relapse debts", "what to repair first"),
        ("fk relapse FILE", "read another file")])
    layout.show("RELAPSE  which failures came back", body, "Next: fk relapse debts")
    return 3 if any(f.get("after_first_promise") or f.get("after_called_fixed") for f in r.get("failures", [])) else 0


def main(argv: list[str], run=None) -> int:
    """`run(args) -> exit code` runs the Rust program (fieldkit/desk/audit.py gives it)."""
    if run is None:
        from . import audit
        run = audit.engine
    where = folder()
    if argv[:1] and argv[0] in ENGINE:
        return run(["relapse", *argv])
    if argv and argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    if argv == ["--json"]:
        r = result(where)
        print(json.dumps(r if r is not None else {"read": False}, ensure_ascii=False))
        return 0
    if argv == ["open"]:
        try:
            text = (where / "relapse.md").read_text(encoding="utf-8")
        except OSError:
            return screen(where)
        from fieldkit import pager
        rows = text.rstrip("\n").split("\n")
        pager.expect(rows)
        print("\n".join(rows))
        return 0
    if argv[:1] == ["debts"]:
        if result(where) is None:
            return screen(where)
        return run(["relapse", "debts", str(where), "--ledger", str(where / "debts.tsv"), *argv[1:]])
    if not argv:
        return screen(where)
    missing = [a for a in argv if not a.startswith("-") and not Path(a).exists()]
    if missing:
        print(f"There is no file or folder named {missing[0]}\nNEXT: fk relapse FULL-PATH-OF-THE-FILE", file=sys.stderr)
        return 2
    where.mkdir(parents=True, exist_ok=True)
    code = run(["relapse", "scan", *argv, "--out", str(where)])
    if code in (0, 3) and "--format" not in argv:
        return screen(where)
    return code
