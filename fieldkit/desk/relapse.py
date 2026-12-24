"""fk relapse: which failures came back after a promise to repair them, on one screen a person can read.

    fk relapse                  the last result, worst first
    fk relapse todo             the work list: one row for each concrete failure, with its proof (WORKLIST.md)
    fk relapse todo --json      the same rows for a model, with the barrier and the next step of each
    fk relapse export [DIR]     the same facts as tables for Excel, a database or a model: failures.csv,
                                occurrences.csv, promises.csv, by_day.csv, worklist.json, WORKLIST.md and a
                                README.md that explains every column (DIR: the result folder's export/)
    fk relapse verify           count every call, error and dollar again with a second, separate reader; record the
                                SHA-256 of every file read and written (VERIFY.md, MANIFEST.json); exit 3 if they differ
    fk relapse week             this week's outcomes (worked, refused, failed, timed out, declined, retries, dollars)
                                against the audited week, per 1,000 calls; a class that grew is named (--json too)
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
from fieldkit.readable import err as _readable_err
from pathlib import Path

from ..core import settings
from ..ui import layout
from . import worklist
from fieldkit.core.settings import load_yaml

ENGINE = ("scan", "check", "rules", "pay")         # the program's own verbs: nothing is added to them
PRICES = Path(__file__).resolve().parents[1] / "tokens" / "prices.json"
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
    "scratch-stale": "old work folders were left behind", "gate-agent-model": "a model or a session was refused",
    "gate-session-mode": "a job was started without its model", "router-ci-wait-by-hand": "a hand-made wait for GitHub",
    "router-text-search": "a hand-made search", "router-tests-local": "tests run here instead of on GitHub",
    "router-push-by-hand": "a hand-typed push", "tool-bad-json": "a program read broken data",
    "tool-encoding": "a character Windows could not print", "tool-bad-revision": "a git name that does not exist",
    "tool-permission": "not allowed to do it", "ci-cause-unproven": "a red check nobody could explain",
    "github-rate-limit": "GitHub said: too many requests", "owner-idle": "you found it standing still",
    "owner-abandoned": "you found work left half done", "ci-parity-docs": "the Windows and Linux lists differ",
    "gate-rotation": "a session change was refused", "gate-local-deletes": "a delete was refused",
    "merge-head-moved": "the branch moved during a merge", "merge-refused": "a merge was refused",
    "ci-coverage-map": "a file had no test mapped", "ci-timeout": "a GitHub check ran out of time",
    "push-rejected": "a push was rejected", "push-mandate": "a push had no approval on file",
    "precommit-fail": "a check before saving failed", "wait-gave-up": "a wait gave up",
    "repeated-refusal": "the same refusal again", "github-5xx": "GitHub itself failed", "network": "the network failed",
    "tool-not-read": "a file was changed without being read", "tool-wrong-shell": "a command for the wrong shell",
    "peer-unreachable": "the other computer did not answer",
}


OPENCODE = (".local/share/gorilla-opencode/gorilla-opencode.db", ".gorilla-opencode/gorilla-opencode.db")


def opencode_line(first: str, last: str, home: Path | None = None) -> str:
    """One line with what Gorilla OpenCode itself counted for its sessions last used in these days, "" without a store.
    The store is a database, which the Rust reader (std only) does not open. A session in both folders counts once; a
    helper's cost is already in its main session."""
    import sqlite3
    from contextlib import closing
    found = {}
    for db in (Path(home or Path.home()) / x for x in OPENCODE):
        if not db.is_file():
            continue
        try:
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as con:
                found |= dict(con.execute("SELECT id, cost FROM sessions WHERE parent_session_id IS NULL AND "
                                          "date(updated_at, 'unixepoch') BETWEEN ? AND ?", (first, last)))
        except sqlite3.Error as e:
            return f"  Gorilla OpenCode: not read: {db.name}: {e}"
    return (f"  Gorilla OpenCode: ${sum(found.values()):,.2f} by its own count, {len(found)} session(s); "
            "not in the total above") if found else ""


def cost(where: Path, argv: list[str], run) -> int:
    """`fk relapse cost|models|archive`: every agent's sessions on this machine, one reader (the Rust engine), no model.
    The price table is Fieldkit's own; the files go in the same folder as the relapse ledger."""
    verb, rest = argv[0], _options(where, argv[0], list(argv[1:]))
    rc = run(["relapse", verb, *rest])
    if verb == "cost" and rc == 0 and "--json" not in rest:
        _print_opencode(Path(rest[rest.index("--out") + 1]))
    return rc


def _options(where: Path, verb: str, rest: list[str]) -> list[str]:
    """`rest` with what the person did not say: the price table, the folder, and this week."""
    if "--prices" not in rest:
        rest += ["--prices", str(PRICES)]                    # without the price table every dollar would be a guess
    if verb == "archive" and "--dest" not in rest:
        rest += ["--dest", str(where / "logs")]
    elif verb != "archive" and "--out" not in rest:
        where.mkdir(parents=True, exist_ok=True)
        rest += ["--out", str(where)]
    if verb != "archive" and not {"--week", "--from", "--to"} & set(rest):
        rest.append("--week")                                # a bare `fk relapse cost` is this week, never "since the start"
    return rest


def _print_opencode(out: Path) -> None:
    """The line of `opencode_line` for the same days as the result in `out`."""
    try:
        days = json.loads((out / "cost.json").read_text(encoding="utf-8"))
        line = opencode_line(days["from"], days["to"])
    except (OSError, ValueError, KeyError):                  # no result file: the reader has said why
        return
    if line:
        print(line)


def folder() -> Path:
    return Path(os.environ.get("FIELDKIT_RELAPSE_DIR") or (settings.state_root() / "state" / "relapse"))


def result(where: Path) -> dict | None:
    try:
        return json.loads((where / "relapse.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _day(stamp) -> str:
    return str(stamp or "?")[:10]


def _clip(x, n: int) -> str:
    x = " ".join(str(x).split())
    return x if len(x) <= n else x[:n - 3] + "..."


def work_lines(r: dict) -> list[str]:
    """The middle of the screen from the work list: plain sentences, one count each, the same counts as WORKLIST.md."""
    work = r.get("worklist") or []
    p = r.get("period", {})
    back = sum(1 for w in work if w.get("came_back_after_fixed") or w.get("came_back_after_a_promise"))
    kind = sum(1 for w in work if w.get("came_back_after_a_promise_for_the_kind"))
    out = [f"{r.get('worklist_items', len(work))} failures happened more than once, "
           f"{_day(p.get('from'))} to {_day(p.get('to'))}.",
           f"{back} came back after someone wrote, by name, that it was fixed or would be.",
           f"{kind} came back after a promise to repair that kind of failure."]
    rows = [f"  {w['times']:>4}x  {_clip(PLAIN.get(w.get('kind'), w.get('kind')), 32)}: {_clip(w.get('what') or '', 40)}"
            for w in work[:ROWS]]
    if rows:
        out += layout.section("Worst first (times seen)", rows)
    return out


def lines(r: dict) -> list[str]:
    """The middle of the screen: what came back, the jobs started again, what was read."""
    if "worklist" in r:
        return work_lines(r) + _rest(r)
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
    return out + _rest(r)


def _rest(r: dict) -> list[str]:
    out: list[str] = []
    jobs = r.get("jobs") or {}
    if jobs.get("extra_starts"):
        top = (jobs.get("started_again") or [{}])[0]
        out += layout.section("Jobs started again", [
            f"  {jobs['extra_starts']:>5}  starts of a job that had already run",
            f"  {top.get('starts', 0):>5}  starts of one single job (the worst)"])
    quiet = [s for s in r.get("sources", []) if s.get("note") not in (None, "", "not text")]     # a picture has no words
    if quiet:
        out += layout.section("Not read whole", [f"  {worklist._base(s.get('name'))[:50]}: {s.get('note')}" for s in quiet[:3]])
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
        ("fk relapse todo", "the work list: each failure, its proof, what to do"),
        ("fk relapse export", "the same as tables for Excel or a database (CSV)"),
        ("fk relapse debts", "what is owed: each failure seen twice, until a commit with a test repairs it"),
        ("fk relapse verify", "count it all again with a second reader, for an audit"),
        ("fk relapse open", "the whole count, as text"),
        ("fk relapse FILE", "read another file")])
    layout.show("RELAPSE  which failures came back", body, "Next: fk relapse todo")
    if "worklist" in r:
        return 3 if r["worklist"] else 0
    return 3 if any(f.get("after_first_promise") or f.get("after_called_fixed") for f in r.get("failures", [])) else 0


BASELINE = Path(__file__).resolve().parent / "relapse_week.yaml"

def week_table(r: dict, base: dict | None = None) -> dict:
    """G17.28: the outcome table of one result against the audited week. -> {rows, grew, calls}; a row has the count,
    the count per 1,000 calls, the audited week's, and `grew` when the rate per 1,000 is higher than the audited one."""
    if base is None:
        base = load_yaml(BASELINE.read_text(encoding="utf-8"))
    calls = max(int(r.get("calls") or 0), 1)
    out = (r.get("ledger") or {}).get("outcomes") or {}
    retries = sum(int(x.get("times") or 0) for x in r.get("same_command_again_after_it_failed") or [])
    dollars = float((r.get("usage") or {}).get("usd_at_list_price") or 0)
    items = [(row["words"], int(out.get(row["ledger"], 0)), base[row["key"]]) for row in base["rows"]]
    items += [("retried unchanged", retries, base["retries"]), ("dollars (list price)", dollars, base["dollars"])]
    rows = []
    for words, n, was in items:
        rate, was_rate = n * 1000 / calls, was * 1000 / base["calls"]
        rows.append({"what": words, "now": n, "per_1000": round(rate, 1), "audited": was, "audited_per_1000": round(was_rate, 1),
                     "grew": words not in ("worked",) and rate > was_rate})
    return {"calls": calls, "audited_calls": base["calls"], "rows": rows, "grew": [x["what"] for x in rows if x["grew"]]}

SAME_WEEK = ("This is the audited week itself: no newer week has been read, so nothing is compared.\n"
             "NEXT: fk relapse FULL-PATH-OF-THE-WEEK'S-SESSION-LOG")


def week(where: Path, argv: list[str]) -> int:
    r = result(where)
    if r is None:
        print("No week has been read yet.\nNEXT: fk relapse FULL-PATH-OF-THE-WEEK'S-SESSION-LOG")
        return 1
    t = week_table(r)
    if "--json" in argv:
        print(json.dumps(t, ensure_ascii=False))
        return 0
    print(f"{t['calls']:,} calls this week, {t['audited_calls']:,} in the audited week. Per 1,000 calls:")
    for x in t["rows"]:
        print(f"  {x['what']:<22} {x['now']:>9,}  {x['per_1000']:>7}/1000   audited {x['audited_per_1000']:>7}/1000"
              + ("   GREW" if x["grew"] else ""))
    if t["calls"] == t["audited_calls"] and all(x["now"] == x["audited"] for x in t["rows"]):
        print(SAME_WEEK)           # G17.23: the audited week compared with itself proves nothing
        return 1
    if t["grew"]:
        print("Grew: " + ", ".join(t["grew"]) + ".\nNEXT: each class that grew becomes a row of the plan (fk master)")
    else:
        print("No class grew.")
    return 3 if t["grew"] else 0

def todo(where: Path, argv: list[str]) -> int:
    """The work list: WORKLIST.md for a person (paged here), the rows with barrier and next step for a model."""
    from . import worklist
    r = result(where)
    if r is None or not r.get("events"):
        return screen(where)
    if "worklist" not in r:
        print("This result was counted by an older gorilla-audit, without a work list.\nNEXT: fk relapse FILE   (read the log again)",
              file=sys.stderr)
        return 1
    work = worklist.rows(r)
    if "--json" in argv:
        print(json.dumps({"period": r.get("period"), "items": r.get("worklist_items"), "rows": work}, ensure_ascii=False))
        return 3 if work else 0
    doc = where / "WORKLIST.md"
    doc.write_text(worklist.markdown(r, work, PLAIN), encoding="utf-8")
    from fieldkit import pager
    rows = doc.read_text(encoding="utf-8").rstrip("\n").split("\n")
    pager.expect(rows)
    print("\n".join(rows))
    print(f"\nSaved: {doc}")
    return 3 if work else 0


def export(where: Path, argv: list[str]) -> int:
    """CSV tables of the last result, for a spreadsheet, a database or a model, with a README for every column."""
    from . import worklist
    r = result(where)
    if r is None or not r.get("events"):
        return screen(where)
    if "worklist" not in r:
        print("This result was counted by an older gorilla-audit, without a work list.\nNEXT: fk relapse FILE   (read the log again)",
              file=sys.stderr)
        return 1
    args = [a for a in argv if not a.startswith("-")]
    dest = Path(args[0]) if args else where / "export"
    counts = worklist.export(r, where, dest, PLAIN)
    if "--json" in argv:
        print(json.dumps({"folder": str(dest), "files": counts}, ensure_ascii=False))
        return 0
    print(f"Saved in {dest}:")
    for name, n in counts.items():
        print(f"  {name:<16} {n:>7,} rows")
    print("  worklist.json    the same rows for a model\n  WORKLIST.md      the work list to read\n"
          "  README.md        what every column means")
    print("NEXT: open failures.csv in Excel or LibreOffice; README.md says what each column means")
    return 0

MISTAKES = Path(__file__).resolve().parents[1] / "method" / "mistakes.yaml"
_RUST_HAS: dict = {}


def _rust_program(verb: str):
    """G17.29 wave 3: the built gorilla-audit that has this relapse verb, else None. Said once to stderr when it is missing."""
    from . import audit
    for exe in audit.binaries():
        key = (str(exe), verb)
        if key not in _RUST_HAS:
            try:
                r = audit.fkproc.run([str(exe), "help", "relapse"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
                _RUST_HAS[key] = f"{verb} DIR" in r.stdout or f"{verb} DIR" in r.stderr
            except (OSError, ValueError):
                _RUST_HAS[key] = False
        if _RUST_HAS[key]:
            return exe
    return None


def _rust_args(where: Path, argv: list[str]) -> list[str] | None:
    """The Rust spelling of one of the old screens (todo, export, week, open, verify, --json), or None when it has none."""
    verb, rest = (argv[0], list(argv[1:])) if argv and argv[0] != "--json" else ("json", [])
    fmt = ["--format", "json"] if "--json" in rest else []
    pos = [a for a in rest if not a.startswith("-")]
    if verb == "todo":
        return ["relapse", "todo", str(where), "--mistakes", str(MISTAKES), *fmt]
    if verb == "export":
        return ["relapse", "export", str(where), *(["--dest", pos[0]] if pos else []), "--mistakes", str(MISTAKES), *fmt]
    if verb == "week":
        return ["relapse", "week", str(where), "--baseline", str(BASELINE), *fmt]
    if verb == "verify":
        return ["relapse", "verify", str(where), *pos, "--prices", str(PRICES), *fmt]
    if verb in ("open", "json"):
        return ["relapse", verb, str(where)]
    return None


def _rust_first(where: Path, argv: list[str]):
    """The Rust program answers; when it is not here, one line says so and the old reader answers (never a silent switch).
    -> the exit code, or None to let the Python reader do it."""
    args = _rust_args(where, argv)
    if args is None:
        return None
    exe = _rust_program(args[1])
    if exe is None:
        print(f"relapse: the Rust reader for `{args[1]}` is not installed here; the Python reader answers (fk installed sync)", file=sys.stderr)
        return None
    from . import audit
    return audit.fkproc.run([str(exe), *args]).returncode


def main(argv: list[str], run=None) -> int:
    """`run(args) -> exit code` runs the Rust program (fieldkit/desk/audit.py gives it)."""
    own = run is None                                       # the real engine, not a test's stand-in
    if run is None:
        from . import audit
        run = audit.engine
    where = folder()
    if argv and argv[0].lower() in (*ENGINE, "open", "debts", "todo", "export", "verify", "week", "help") and not Path(argv[0]).exists():
        argv = [argv[0].lower(), *argv[1:]]                 # FK RELAPSE OPEN with Caps Lock on (owner, 2026-12-20)
    if own and (argv[:1] in (["todo"], ["export"], ["week"], ["verify"], ["open"]) or argv == ["--json"]):
        code = _rust_first(where, argv)
        if code is not None:
            return code
    if argv[:1] == ["week"]:
        return week(where, argv[1:])
    if argv[:1] in (["cost"], ["models"], ["archive"]):
        return cost(where, argv, run)
    if argv[:1] == ["todo"]:
        return todo(where, argv[1:])
    if argv[:1] == ["export"]:
        return export(where, argv[1:])
    if argv[:1] == ["verify"]:
        from . import forensic
        return forensic.main(where, argv[1:], PRICES)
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
        _readable_err(f"There is no file or folder named {missing[0]}\nNEXT: fk relapse FULL-PATH-OF-THE-FILE")
        return 2
    where.mkdir(parents=True, exist_ok=True)
    # The files read, by full path: `fk relapse verify` counts them again with a second reader.
    (where / "inputs.json").write_text(json.dumps([str(Path(a).resolve()) for a in argv if not a.startswith("-")], indent=1),
                                       encoding="utf-8")
    if "--prices" not in argv and PRICES.is_file():
        argv = [*argv, "--prices", str(PRICES)]              # without the price table every dollar is $0
    code = run(["relapse", "scan", *argv, "--out", str(where)])
    if code in (0, 3) and "--format" not in argv:
        return screen(where)
    return code
