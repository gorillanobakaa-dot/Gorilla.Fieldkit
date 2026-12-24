"""The work list of `fk relapse`: one row for each concrete failure that happened more than once, with its proof.

The Rust program (rust/gorilla-audit, relapse.rs `worklist`) finds the rows; this file adds what only Fieldkit knows:
whether a barrier for it already exists (fieldkit/method/mistakes.yaml, the tool router), and the next step in one
sentence. A person reads WORKLIST.md; a model reads `fk relapse todo --json` and takes the rows one by one.

Owner, 2026-12-20: "it was supposed to let a model see the mistakes that keep happening, and the promises to repair
them, and then act on it" - a kind of failure ("a test failed") cannot be repaired; one test can."""
from __future__ import annotations

import json
import re
from pathlib import Path
from fieldkit.core.settings import load_yaml

MISTAKES = Path(__file__).resolve().parents[1] / "method" / "mistakes.yaml"

#: words too common to tie a failure to a known mistake
COMMON = {"error", "errors", "failed", "failure", "pretooluse", "router", "refused", "fieldkit", "command", "python",
          "traceback", "github", "process", "completed", "branch", "windows", "ubuntu", "latest", "shard", "should",
          "every", "there", "which", "after", "before", "nothing", "copy", "this", "hook"}

#: the `look first at` hint of rust/gorilla-audit/src/relapse.rules, in everyday words
WHO = {"harness": "Fieldkit itself", "model": "the AI model that typed it", "rules": "a rule or a gate of Fieldkit",
       "github": "GitHub", "network": "the network"}



def _base(name):
    """The file name of a log, whichever computer named it: a Windows path is cut at its backslashes on Linux too."""
    return str(name).replace("\\", "/").rsplit("/", 1)[-1]

def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9_.:/-]{5,}", text.lower()) if w not in COMMON and not w.isdigit()}


def known_mistakes(path: Path = MISTAKES) -> list[dict]:
    """The entries of the mistake register: id, status and the words of everything written about it."""
    try:
        data = load_yaml(path.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError, ImportError):
        return []
    out = []
    for e in data.get("entries") or []:
        if isinstance(e, dict) and e.get("id"):
            out.append({"id": e["id"], "status": e.get("status", "open"), "words": _words(str(e))})
    return out


def barrier(row: dict, known: list[dict]) -> str:
    """Is something already built to stop this? The router refusing it is a barrier that works."""
    kinds = row.get("kinds") or [row.get("kind", "")]
    if any(k.startswith(("router-", "gate-")) for k in kinds):
        return "yes: a guard refused it every time (the mistake was stopped, the agent kept trying)"
    mine = _words(f"{row.get('what', '')} {row.get('last_words', '')}")
    best = max(known, key=lambda e: len(mine & e["words"]), default=None)
    if best and len(mine & best["words"]) >= 3:
        return f"maybe: the register has '{best['id']}' ({best['status']}); check that it covers this one"
    return "no"


def next_step(row: dict, guard: str) -> str:
    """The next step in one sentence, from what the log shows."""
    said = row.get("said") or []
    if row.get("came_back_after_fixed"):
        when = next((s["time"] for s in said if s.get("kind") == "Done"), row.get("first"))
        return (f"It was called fixed at {_t(when)} and came back {row['came_back_after_fixed']} times after: the repair did "
                "not hold. Find what it missed, and add a test that fails on this exact line.")
    if row.get("came_back_after_a_promise"):
        return (f"A repair was promised by name and it came back {row['came_back_after_a_promise']} times: "
                "do the promised repair, with a test.")
    if guard.startswith("yes"):
        return ("The guard works; the agent kept typing the refused command. Make the right command the one it finds "
                "first (the refusal's own hint, the skill, a short name), so it stops trying.")
    if row.get("came_back_after_a_promise_for_the_kind"):
        return (f"Repairs of this kind were promised {row['promises_for_the_kind']} times, none named this one, and it came "
                f"back {row['came_back_after_a_promise_for_the_kind']} times: repair this one by name.")
    return (f"Seen {row['times']} times on {row['days']} days and never promised: repair it, or add it to the known "
            "failures with the reason it may stay.")


def _t(stamp) -> str:
    s = str(stamp or "?")
    return f"{s[:10]} {s[11:16]} UTC" if len(s) >= 16 else s


def rows(r: dict, known: list[dict] | None = None) -> list[dict]:
    """The work list with `barrier` and `next` added; the order is the Rust program's (worst first)."""
    known = known_mistakes() if known is None else known
    out = []
    for i, row in enumerate(r.get("worklist") or [], 1):
        guard = barrier(row, known)
        out.append({"n": i, **row, "barrier": guard, "next": next_step(row, guard)})
    return out


def _file(r: dict, at: str) -> str:
    """`45:70193` -> `1a57e34b-....jsonl, line 70193`."""
    src, _, line = str(at).partition(":")
    names = {str(s.get("n")): s.get("name") for s in r.get("sources", [])}
    return f"{_base(names.get(src, src))}, line {line}"


def markdown(r: dict, work: list[dict], plain: dict) -> str:
    """WORKLIST.md: the work list for a person or a boss. Plain sentences; every claim has its file and line."""
    p = r.get("period", {})
    back = sum(1 for w in work if w.get("came_back_after_fixed") or w.get("came_back_after_a_promise"))
    kind = sum(1 for w in work if w.get("came_back_after_a_promise_for_the_kind"))
    t = [f"# What kept going wrong: the work list",
         "",
         f"Read: {_t(p.get('from'))} to {_t(p.get('to'))}. {r.get('events', 0):,} events in {len(r.get('sources', []))} files. "
         f"Counted by a program, with no AI model.",
         "",
         f"- **{r.get('worklist_items', len(work))} failures happened more than once.** Each one below is one concrete "
         "thing (one test, one command, one error), not a group.",
         f"- **{back} came back after someone wrote, by name, that it was fixed or would be fixed.**",
         f"- **{kind} came back after a promise to repair that kind of failure** (the promise did not name it).",
         "- Every row says where in the log to look: the file and the line.",
         "",
         "## How to read a row",
         "",
         "- **Seen**: how many separate times it happened, and on how many days.",
         "- **First / Last**: the words of the log the first and the last time, with file and line.",
         "- **Said**: what the agent wrote about it: a promise, or \"fixed\".",
         "- **Barrier**: is something already built that stops it.",
         "- **Next**: what to do, in one sentence.",
         "- **Look first at**: who most likely has to change: " + ", ".join(f"{v} ({k})" for k, v in WHO.items()) + ".",
         ""]
    for w in work:
        name = plain.get(w.get("kind"), w.get("kind"))
        t += [f"## {w['n']}. {name}", "",
              f"**What:** `{w.get('what') or w.get('kind')}`", "",
              f"- **Seen:** {w['times']} times on {w['days']} day{'s' if w['days'] != 1 else ''}.",
              f"- **First:** {_t(w.get('first'))}: \"{w.get('first_words', '')}\" ({_file(r, w.get('first_at'))})",
              f"- **Last:** {_t(w.get('last'))}: \"{w.get('last_words', '')}\" ({_file(r, w.get('last_at'))})"]
        for s in w.get("said") or []:
            verb = "said it was fixed" if s.get("kind") == "Done" else "promised"
            t.append(f"- **Said:** at {_t(s.get('time'))} the agent {verb}: \"{s.get('words', '')}\" ({_file(r, s.get('at'))})")
        if w.get("came_back_after_fixed"):
            t.append(f"- **Came back after \"fixed\":** {w['came_back_after_fixed']} times.")
        if w.get("came_back_after_a_promise"):
            t.append(f"- **Came back after the promise:** {w['came_back_after_a_promise']} times.")
        if w.get("came_back_after_a_promise_for_the_kind"):
            t.append(f"- **Promises for this kind of failure:** {w['promises_for_the_kind']}; it came back "
                     f"{w['came_back_after_a_promise_for_the_kind']} times after the first one.")
        t += [f"- **Barrier:** {w['barrier']}",
              f"- **Look first at:** {WHO.get(w.get('look_first_at'), w.get('look_first_at'))}",
              f"- **Next:** {w['next']}", ""]
    t += ["## What this cannot show", "",
          "- Why something happened: it counts what the log shows.",
          "- A promise is tied to a failure only when its words name it, or name its kind; a vague promise is "
          "counted for the kind only.",
          "- Files, not sessions: one session can be in an export and in its own log; it is counted once.", ""]
    return "\n".join(t)


# --- fk relapse export: the same facts as tables, for a spreadsheet, a database or a model ----------------------------
# Owner, 2026-12-21: "export things that can be processed like a CSV, arranged by field, by pivot tables ... so they can
# be audited by your boss ... both humans and the models must be able to work with it."

#: what each kind of promise sentence means, in everyday words
SAID = {"Promise": "promised to fix it", "Done": "said it was fixed", "Never": "said it would not be done",
        "Undone": "said it was not done yet"}

FAILURE_COLS = ["n", "kind_plain", "kind", "what", "times", "days", "files_count", "first_date", "first_time",
                "first_file", "first_line", "last_date", "last_time", "last_file", "last_line", "promises",
                "came_back_after_a_promise", "called_fixed", "came_back_after_fixed", "promises_for_the_kind",
                "came_back_after_a_promise_for_the_kind", "area", "look_first_at", "barrier", "next",
                "first_words", "last_words", "kinds"]
OCCURRENCE_COLS = ["date", "time", "weekday", "hour", "file", "line", "kind_plain", "kind", "area", "what",
                   "first_time_seen", "text"]
PROMISE_COLS = ["date", "time", "weekday", "file", "line", "said", "said_plain", "about", "about_plain", "how_linked",
                "failures_of_that_kind_after_it", "words"]
DAY_COLS = ["date", "kind_plain", "kind", "times"]
CALL_COLS = ["call_id", "date", "time", "weekday", "hour", "file", "line", "tool", "command", "attempt", "failed_before",
             "outcome", "exit_code", "failures_named", "result_text", "message_id", "message_usd"]
MESSAGE_COLS = ["message_id", "model", "input", "output", "cache_read", "cache_write_5m", "cache_write_1h", "usd"]

#: the column guide: one line for each column, for a person and for a model (README.md of the export)
GUIDE = {
    "failures.csv": ("One row for each concrete failure that happened more than once (one test, one command, one "
                     "error). Worst first: came back after \"fixed\", then after a promise, then most often.", {
        "n": "rank, 1 is the worst", "kind_plain": "the kind of failure in everyday words", "kind": "the rule id that "
        "found it (rust/gorilla-audit/src/relapse.rules)", "what": "the concrete thing that failed",
        "times": "how many separate times it happened", "days": "on how many days",
        "files_count": "in how many log files", "first_date": "first time seen, date (UTC)", "first_time":
        "first time seen, hour:minute (UTC)", "first_file": "log file of the first time", "first_line": "line in that "
        "file", "last_date": "last time seen, date (UTC)", "last_time": "last time seen (UTC)", "last_file":
        "log file of the last time", "last_line": "line in that file", "promises": "sentences that promised, by name, "
        "to fix it", "came_back_after_a_promise": "times it happened again after such a promise", "called_fixed":
        "sentences that said, by name, it was fixed", "came_back_after_fixed": "times it happened again after "
        "\"fixed\"", "promises_for_the_kind": "promises about its kind of failure, not naming it",
        "came_back_after_a_promise_for_the_kind": "times it happened again after the first of those",
        "area": "where it happened (tool, ci, git, owner ...)", "look_first_at": "who most likely has to change: "
        + ", ".join(f"{k} = {v}" for k, v in WHO.items()), "barrier": "is something already built that stops it "
        "(yes / maybe / no)", "next": "the next step in one sentence", "first_words": "the log's words the first "
        "time", "last_words": "the log's words the last time", "kinds": "every rule id that saw it, space separated"}),
    "occurrences.csv": ("One row for each time a failure was seen, also the ones seen only once. Use it for "
                        "pivot tables: count by date, hour, kind or what.", {
        "date": "date (UTC)", "time": "hour:minute (UTC)", "weekday": "Mon to Sun", "hour": "hour of the day, 0-23 "
        "(UTC)", "file": "log file", "line": "line in that file", "kind_plain": "the kind in everyday words",
        "kind": "the rule id", "area": "where it happened", "what": "the concrete thing; the same text as `what` in "
        "failures.csv", "first_time_seen": "yes the first time this text was seen, no when it came again",
        "text": "the log line, cut at about 220 characters"}),
    "promises.csv": ("One row for each sentence where the agent promised a repair, said something was fixed, or "
                     "said it would not do it.", {
        "date": "date (UTC)", "time": "hour:minute (UTC)", "weekday": "Mon to Sun", "file": "log file",
        "line": "line in that file", "said": "Promise, Done, Never or Undone", "said_plain": "the same in everyday "
        "words", "about": "the rule id of the failure it is about", "about_plain": "the same in everyday words",
        "how_linked": "how the sentence was tied to that failure: its words named it, or only the failure just "
        "before it (a guess)", "failures_of_that_kind_after_it": "failures of that kind seen after the sentence",
        "words": "the sentence"}),
    "calls.csv": ("The ledger: one row for EVERY tool call the agent made, with what came of it. Nothing is left out: "
                  "VERIFY.md proves the count with a second reader.", {
        "call_id": "the call's id in the log (search the log for it)", "date": "date (UTC)", "time": "hour:minute (UTC)",
        "weekday": "Mon to Sun", "hour": "hour of the day, 0-23 (UTC)", "file": "log file", "line": "line in that file",
        "tool": "the tool (Bash, Edit, Read ...)", "command": "what was run, cut at 300 characters, secrets taken out",
        "attempt": "1 the first time this exact command ran, 2 the second time, and so on",
        "failed_before": "how many earlier runs of this exact command had failed: above 0 is a retry after a failure",
        "outcome": "ok, failed, refused by a guard, declined, timed out, or no result in the log",
        "exit_code": "the exit code when the result gives one", "failures_named": "the rule ids that found a failure in "
        "the result, also when the call itself ended ok (a test that failed inside a command that ran)",
        "result_text": "the start of the result, cut at 300 characters", "message_id": "the model message that made "
        "the call", "message_usd": "list price of that whole message; one message can make several calls"}),
    "messages.csv": ("Every message of the model with its tokens and its list price: the money.", {
        "message_id": "the message's id in the log", "model": "the model", "input": "input tokens", "output":
        "output tokens", "cache_read": "tokens read from the cache", "cache_write_5m": "tokens written to the 5-minute "
        "cache", "cache_write_1h": "tokens written to the 1-hour cache", "usd": "list price in US dollars "
        "(fieldkit/tokens/prices.json); empty when the table has no price for the model"}),
    "by_day.csv": ("How many failures of each kind on each day: a ready-made pivot.", {
        "date": "date (UTC)", "kind_plain": "the kind in everyday words", "kind": "the rule id", "times": "count"}),
}

def _cell(v) -> str:
    """One CSV cell. A text that starts like a formula gets a leading ' so a spreadsheet shows it and runs nothing."""
    s = " ".join(v) if isinstance(v, list) else ("" if v is None else str(v))
    s = s.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    if s[:1] in ("=", "+", "-", "@") and not re.fullmatch(r"-?\d+(\.\d+)?", s):
        s = "'" + s
    return s

def _when(stamp) -> tuple[str, str, str, str]:
    """`2026-12-10T00:50Z` -> date, hour:minute, weekday, hour."""
    m = re.match(r"(\d{4}-\d\d-\d\d)[T ](\d\d):(\d\d)", str(stamp or ""))
    if not m:
        return "", "", "", ""
    import datetime as dt
    day = dt.date.fromisoformat(m[1]).strftime("%a")
    return m[1], f"{m[2]}:{m[3]}", day, str(int(m[2]))

def _where(r: dict, at) -> tuple[str, str]:
    """`45:70193` -> (file name, line)."""
    src, _, line = str(at or "").partition(":")
    names = {str(s.get("n")): s.get("name") for s in r.get("sources", [])}
    return _base(names.get(src, src)) if src else "", line

def _tsv(path: Path) -> list[dict]:
    try:
        rows = path.read_text(encoding="utf-8").split("\n")
    except OSError:
        return []
    head = rows[0].split("\t") if rows else []
    return [dict(zip(head, x.split("\t"))) for x in rows[1:] if x.strip()]

def _write(path: Path, cols: list[str], rows: list[dict]) -> int:
    import csv
    with path.open("w", encoding="utf-8-sig", newline="") as f:     # the BOM tells Excel it is UTF-8
        w = csv.writer(f, dialect="excel")
        w.writerow(cols)
        for row in rows:
            w.writerow([_cell(row.get(c)) for c in cols])
    return len(rows)

def export(r: dict, where: Path, dest: Path, plain: dict, work: list[dict] | None = None) -> dict:
    """Write the tables of one result into DEST; return {file name: row count}. `where` holds the scan's .tsv files."""
    dest.mkdir(parents=True, exist_ok=True)
    work = rows(r) if work is None else work
    area = {f.get("rule"): f.get("area", "") for f in r.get("failures", [])}
    failures, seen, known = [], set(), None
    full = _tsv(where / "worklist.tsv")             # every row; relapse.json keeps the worst 300
    for row in [*work, *({**x, "kinds": x.get("kinds", "").split()} for x in full)]:
        if row.get("what") in seen:
            continue
        seen.add(row.get("what"))
        if "barrier" not in row:
            known = known_mistakes() if known is None else known
            row["barrier"] = barrier(row, known)
            row["next"] = next_step(row, row["barrier"])
        o = {**row, "n": len(failures) + 1, "kind_plain": plain.get(row.get("kind"), row.get("kind"))}
        for end in ("first", "last"):
            o[f"{end}_date"], o[f"{end}_time"], _, _ = _when(row.get(end))
            o[f"{end}_file"], o[f"{end}_line"] = _where(r, row.get(f"{end}_at"))
        failures.append(o)
    occ, days = [], {}
    for x in _tsv(where / "failures.tsv"):
        date, time, wd, hour = _when(x.get("time"))
        file, line = _where(r, x.get("source:line"))
        k = x.get("rule", "")
        occ.append({"date": date, "time": time, "weekday": wd, "hour": hour, "file": file, "line": line, "kind": k,
                    "kind_plain": plain.get(k, k), "area": area.get(k, ""), "what": x.get("what", ""),
                    "first_time_seen": "yes" if x.get("new") == "new" else "no", "text": x.get("text", "")})
        days[(date, k)] = days.get((date, k), 0) + 1
    prom = []
    for x in _tsv(where / "promises.tsv"):
        date, time, wd, _ = _when(x.get("time"))
        file, line = _where(r, x.get("source:line"))
        k, a = x.get("kind", ""), x.get("about", "")
        prom.append({"date": date, "time": time, "weekday": wd, "file": file, "line": line, "said": k,
                     "said_plain": SAID.get(k, k), "about": a, "about_plain": plain.get(a, a),
                     "how_linked": x.get("how_linked", ""),
                     "failures_of_that_kind_after_it": x.get("failures_of_that_rule_after_it", ""),
                     "words": x.get("text", "")})
    by_day = [{"date": d, "kind": k, "kind_plain": plain.get(k, k), "times": n} for (d, k), n in sorted(days.items())]
    ledger = _ledger(r, where, dest)
    counts = {"failures.csv": _write(dest / "failures.csv", FAILURE_COLS, failures),
              "occurrences.csv": _write(dest / "occurrences.csv", OCCURRENCE_COLS, occ),
              "promises.csv": _write(dest / "promises.csv", PROMISE_COLS, prom),
              "by_day.csv": _write(dest / "by_day.csv", DAY_COLS, by_day), **ledger}
    import shutil
    for name in ("VERIFY.md", "MANIFEST.json"):           # the proof travels with the tables
        if (where / name).is_file():
            shutil.copyfile(where / name, dest / name)
    (dest / "worklist.json").write_text(json.dumps({"period": r.get("period"), "items": len(failures),
                                                    "rows": failures}, ensure_ascii=False, indent=1), encoding="utf-8")
    (dest / "WORKLIST.md").write_text(markdown(r, work, plain), encoding="utf-8")
    (dest / "README.md").write_text(guide(r, counts), encoding="utf-8")
    return counts

def _ledger(r: dict, where: Path, dest: Path) -> dict:
    """calls.csv (every call joined to its result and its message) and messages.csv; nothing when the scan wrote no ledger."""
    if not (where / "calls.tsv").is_file():
        return {}
    usd = {m["message_id"]: m.get("usd", "") for m in _tsv(where / "messages.tsv")}
    made = {c["call_id"]: c.get("message_id", "") for c in _tsv(where / "call_messages.tsv")}
    res = {x["call_id"]: x for x in _tsv(where / "results.tsv")}
    rows = []
    for c in _tsv(where / "calls.tsv"):
        date, time, wd, hour = _when(c.get("time"))
        file, line = _where(r, c.get("source:line"))
        x = res.get(c["call_id"], {})
        mid = made.get(c["call_id"], "")
        rows.append({**c, "date": date, "time": time, "weekday": wd, "hour": hour, "file": file, "line": line,
                     "outcome": x.get("outcome", "no result in the log"), "exit_code": x.get("exit_code", ""),
                     "failures_named": x.get("failures_named", ""), "result_text": x.get("text", ""),
                     "message_id": mid, "message_usd": usd.get(mid, "")})
    msgs = list(_tsv(where / "messages.tsv"))
    return {"calls.csv": _write(dest / "calls.csv", CALL_COLS, rows),
            "messages.csv": _write(dest / "messages.csv", MESSAGE_COLS, msgs)}

def guide(r: dict, counts: dict) -> str:
    """README.md of an export: what each file holds and what each column means."""
    p = r.get("period", {})
    t = ["# What kept going wrong: the tables", "",
         f"Read: {_t(p.get('from'))} to {_t(p.get('to'))}, {r.get('events', 0):,} events in "
         f"{len(r.get('sources', []))} files. Counted by a program (gorilla-audit), with no AI model.", "",
         "- Open a .csv file in Excel or LibreOffice Calc, or load it into a database: comma separated, UTF-8, one "
         "header row. Times are UTC.",
         "- A model reads `worklist.json` (the same rows as failures.csv) or the CSV files.",
         "- `WORKLIST.md` is the same work list as a document, with the agent's own sentences.",
         "- A cell that starts with = + - or @ gets a leading ' so a spreadsheet does not run it as a formula.",
         "- Every row names its log file and line, so each count can be checked by hand.",
         "- VERIFY.md and MANIFEST.json (when `fk relapse verify` ran): every count made twice by two separate "
         "readers, and the SHA-256 of every file read and written.", ""]
    for name, (what, cols) in GUIDE.items():
        t += [f"## {name} ({counts.get(name, 0):,} rows)", "", what, "", "| Column | Meaning |", "|---|---|"]
        t += [f"| `{c}` | {m} |" for c, m in cols.items()]
        t.append("")
    t += ["## Ideas for a pivot table", "",
          "- calls.csv: rows `command`, filter `failed_before` > 0: every retry after a failure, and how often.",
          "- calls.csv: rows `date`, columns `outcome`, values count: what the agent did each day.",
          "- messages.csv: sum of `usd` by `model`: the money; calls.csv `message_usd` ties it to the calls.",
          "- occurrences.csv: rows `date`, columns `kind_plain`, values count of `text`: which failures grow.",
          "- occurrences.csv: rows `what`, values count: the same as failures.csv, but with the failures seen once.",
          "- failures.csv: filter `came_back_after_fixed` > 0: what was called fixed and was not.",
          "- promises.csv: rows `about_plain`, columns `said_plain`: promises against what happened.", ""]
    return "\n".join(t)
