"""Start a job from a brief file with no click: a headless autopilot run here, or the peer's link listener over the
cable. Never a desktop session card (2026-10-26: a session-started turn cannot start a desktop session, so relief and
side jobs became cards the owner had to click, on the VAIO and on Windows).

    here       a one-step runbook (`agent:` = the brief) under fieldkit autopilot, in its own window: the hard lines,
               the budget, checkpoints and the owner inbox hold; `fieldkit ship push` is open under the mandate
    --on DEV   verb `ask` over the cable (HMAC-signed, cable only): the peer's link listener starts `fieldkit
               autopilot claude` under ITS owner's approved link.yaml. No session on the peer is asked anything, so
               none can refuse a relayed order or ask its owner (2026-10-26 18:4x: the VAIO session did both)
    --on DEV --run --tree DIR -- LINE
               no AI (HARNESS-PLAN C3 a): the tree and a `run` job go over the cable, the worker runs the build or
               test line on a copy and signs the exit code, test count, artefact sha256s and log tail (start_run).
               A model only where one is needed: a brief is an AI task, a command line is not

Every brief gets the side-jobs rule and the done protocol appended (protocol.brief_tail) with the task's id, so the
job reports back by itself: here `fieldkit task report ID ...`, on a peer `fieldkit peers link send "fieldkit-task ID
done ..."`, which `fieldkit task status` reads from the link inbox. Every start and report is a ROOM line (every
session, the command post included, sees it at its next hook) and a ledger line in state/lifecycle/tasks.jsonl.
"""
import hashlib
import json
import os
import subprocess
import re
import socket
import time
from pathlib import Path

from .. import proc
from ..core import filecache
from . import jobcard, protocol
from .roles import kept
from fieldkit.core.settings import load_yaml

REPORT = re.compile(r"fieldkit-task (?P<id>T-[\w.-]+) (?P<status>done|failed|blocked)"
                    r"(?: branch=(?P<branch>\S+))?(?: pr=(?P<pr>\S+))?(?: (?P<note>.*))?")
STATUSES = ("started", "done", "failed", "blocked")
SLACK_MINUTES = 30                      # past wall + this, a started task cannot still run: the budget stopped it
LIVE = ("started", "waiting-auth")
ENDED_SHOWN = 15                        # `task status` lists this many ended jobs; --all lists every one


_SHELL_OPS = ("|", "||", "&&", ";", ">", ">>", "<", "&")


def accept_shell_ops(cmd):
    """G15.4: -> the shell operators an acceptance command uses outside quotes ([] when none or no command). The
    reviewer runs the command with no shell, so `a | grep b` hands `|` to `a` as an argument and fails every time
    (2026-12-20: three jobs sent back on `gh pr view N ... | grep`, `accepts at most 1 arg(s), received 4`)."""
    if not cmd:
        return []
    import shlex
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        toks = list(lex)
    except ValueError:                               # unbalanced quotes: not ours to judge here
        return []
    return [t for t in toks if t in _SHELL_OPS]


class BriefRefused(ValueError):
    """The brief fails the lint (brieflint): no plan id. The message says what to add."""


class AlreadyStarted(ValueError):
    """The same brief is started and not finished; the message names the task."""


def state_dir():
    from .friction import state_dir as d
    return d()


LEGACY = "tasks.jsonl"          # the one file before 2026-12 (G17.52): never changed, never deleted
_ENDED = {"done", "failed", "blocked", "cancelled", "merged"}


def ledger_path(month=None):
    """The CURRENT month's ledger file (tasks-YYYYMM.jsonl). An ordinary call reads only this one."""
    return state_dir() / f"tasks-{month or time.strftime('%Y%m')}.jsonl"


def ledger_files():
    """-> every ledger file, oldest first: the legacy file, then one per month."""
    d = state_dir()
    return ([d / LEGACY] if (d / LEGACY).is_file() else []) + sorted(d.glob("tasks-??????.jsonl"))


CARRY_DAYS = 2          # not measured: a green change waited at most a day for its merge (2026-12-30), and a longer time costs memory


def _carried(jobs):
    """-> the jobs a new month's file starts with: each one that did not end, each one that ended in the last days, and
    the newest verdict of a pull request while it sends the work back. 2026-12-30: with only the running ones a job that
    ended an hour before the month did was unknown an hour later, its row was free to start again for money, and a pull
    request that had been sent back was free to merge."""
    since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - CARRY_DAYS * 86400))
    judged = {}
    for t in jobs.values():
        if t.get("pr") and stands_sent_back(t) is not None:
            judged[t["pr"]] = max(judged.get(t["pr"], t), t, key=lambda x: (str(x.get("reported") or ""), bool(stands_sent_back(x))))
    held = {t["id"] for t in judged.values() if stands_sent_back(t)}
    return [t for t in jobs.values() if t.get("status") not in _ENDED or t["id"] in held
            or str(t.get("reported") or t.get("at") or "") >= since]


def _carry_over(path):
    """A new month's file starts with what still counts (`_carried`), each job as one merged line, so it is found in the
    current file; the old files stay as they are."""
    older = [f for f in ledger_files() if f != path]
    if path.exists() or not older:
        return
    out = {}
    try:
        with open(older[-1], "rb") as fh:
            _fold(out, fh, ended=True)
    except OSError:
        return
    lines = "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in _carried(out))
    path.write_text(lines, encoding="utf-8", newline="\n")
    _seen_legacy(_size(state_dir() / LEGACY))


LATE_BYTES = 1 << 20    # with no mark yet, only this much of the end of the old file is read: a late line is always at its end


def _size(f):
    try:
        return f.stat().st_size
    except OSError:
        return 0


def _seen_legacy(size=None):
    """The mark: how many bytes of the old ledger file are already taken over (read, or written when `size` is given)."""
    f = state_dir() / "tasks-legacy.seen"
    if size is None:
        try:
            return int(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
    try:
        f.write_text(str(size), encoding="utf-8", newline="\n")
    except OSError:
        pass                                                           # not marked: the same lines are looked at again, no harm
    return size


def _take_late_lines(path):
    """An update can come while jobs run. A job started from an older copy still writes to the old file, and its "done"
    was then read by nobody: the job looked dead and was started again, for money (2026-12-22, four jobs at once). Lines
    added to the old file after the split are taken over here. A job that already ended in the current file is left
    alone. The old file is never changed; nothing new in it costs one look at its size."""
    old = state_dir() / LEGACY
    size, seen = _size(old), _seen_legacy()
    if not size or size == seen or not path.exists():
        return
    start = seen if seen is not None and seen < size else max(0, size - LATE_BYTES)
    late, now = {}, {}
    try:
        with open(old, "rb") as fh:
            fh.seek(start)
            data = fh.read(size - start)
        with open(path, "rb") as fh:
            _fold(now, fh, ended=True)
    except OSError:
        return
    end = data.rfind(b"\n") + 1                                       # a half-written last line waits for its end
    _fold(late, data[:end].splitlines(True))
    out = []
    for tid, t in late.items():
        cur, ended = now.get(tid), t.get("status") in _ENDED
        if cur and cur.get("status") in _ENDED:
            continue
        if seen is not None or bool(cur) == ended:                     # no mark: only the end of a job still open here, or a new start
            out.append(json.dumps(t, ensure_ascii=False) + "\n")
    if out:
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write("".join(out))
    _seen_legacy(start + end)


def find(tid):
    """-> the job `tid` from whichever ledger file holds it (the current one first), or None."""
    t = ledger().get(tid)
    if t:
        return t
    for f in reversed(ledger_files()):
        if f == ledger_path():
            continue
        out = {}
        try:
            with open(f, "rb") as fh:
                _fold(out, fh, ended=True)
        except OSError:
            continue
        if tid in out:
            return out[tid]
    return None


# ---- a job's full report: one file per job; the ledger line keeps the first line, the path and ROWS ----------------
def reports_dir():
    return state_dir() / "reports"


def verdict_text(v):
    """G19.171: what the report file says after the report: the verdict and, after the reviewer's own repair, its commit, the
    answer to each point, the last review and the repair report, whole. The ledger line gets none of these long texts."""
    from . import roles
    parts = [f"VERDICT: {v['kind']}: {roles.ends(v.get('why'))}"]
    parts += [f"{head}{v[k]}" for k, head in (("commit", "REPAIR COMMIT: "), ("points", ""), ("last_review", "THE LAST REVIEW:\n"),
                                              ("repair_report", "THE REPAIR REPORT:\n")) if v.get(k)]
    return "\n\n" + "\n\n".join(parts) + "\n"


def _short(text):
    """-> (the ledger's short note of a report, its ROWS line, whether the note is the whole text)."""
    rows = (re.findall(r"ROWS:[^\n]*", text) or [""])[-1].strip()
    first = next((l.strip() for l in text.splitlines() if l.strip()), "")[:300]
    said = re.search(r"\| worker said:[^\n]*", text)           # a refused done: why it was refused AND what the worker claimed
    if said and said.group(0) not in first:
        first = f"{first} {said.group(0)[:300]}"
    if len(text) <= len(first) + len(rows) + 2:
        return text, rows, True
    return (first if not rows or rows in first else f"{first} {rows}"), rows, False


def stored(tid, text, verdict=None):
    """-> the ledger fields for a report: `note` (first line, the worker's own first line and ROWS), `note_file`, `rows`. The whole text
    (up to report.max_words) goes to reports/<id>.md. A judged report always has its file, with the verdict in it."""
    from . import roles
    text = roles.kept(text)
    short, rows, is_whole = _short(text)
    named = {"rows": rows} if rows else {}
    if is_whole and not verdict:
        return {"note": text, **named}
    whole = text + (verdict_text(verdict) if verdict else "")
    d = reports_dir()
    path = d / f"{tid}.md"
    try:
        d.mkdir(parents=True, exist_ok=True)
        path.write_text(whole, encoding="utf-8", newline="\n")
    except OSError:
        return {"note": whole, **named}                                 # no file: the line keeps the text, as before
    return {"note": short, "note_file": str(path), **named}


def full_note(t):
    """The ONE reader of a job's whole report: its file, or (an old line, a missing file) the ledger line's note."""
    f = (t or {}).get("note_file")
    if f:
        try:
            return Path(f).read_text(encoding="utf-8")
        except OSError:
            pass
    return str((t or {}).get("note") or "")


_CACHE = {}
PARSED = [0]          # lines parsed since the program began: a test counts them (a round parses the ledger once)
_TAIL = 64
_FRESH_NS = 2 * 10 ** 9   # a file changed this short a time before it was read can change again with the same size and time


def _fold(out, lines, ended=False):
    """Merge the ledger's lines into `out`, one line in memory at a time (G19.521: the 6 MB file read in one piece cost
    every program that asks about a job 24 MB). A name or short value many jobs share is kept once.
    `ended`: nobody writes to this file any more, so its last line counts without its line end too.
    -> (bytes read up to the last whole line, True when no half-written line waits after it)."""
    seen, size = {}, 0
    for raw in lines:
        if not (ended or raw.endswith(b"\n")):
            return size, False                                         # a half-written last line waits for its end
        size += len(raw)
        PARSED[0] += 1
        try:
            r = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            continue
        # a new record for each line, never the old one changed: who holds the list of before keeps what it read (_handed)
        out[r["id"]] = {**_as_read(out.get(r["id"], {})), **{seen.setdefault(k, k): seen.setdefault(v, v) if type(v) is str and len(v) < 40
                                                   else v for k, v in r.items() if v not in (None, "")}}
    return size, True


class _Ended(dict):
    """An ended job, one record for every caller. A caller that writes into it keeps what it wrote, and the record as
    it was read is put aside (`was`): the next caller gets that one, never the changed one."""
    was = None


def _noting(name):
    def change(self, *args, **kwargs):
        if self.was is None:
            self.was = dict(self)
        return getattr(dict, name)(self, *args, **kwargs)
    return change


for _name in ("__setitem__", "__delitem__", "__ior__", "clear", "pop", "popitem", "setdefault", "update"):
    setattr(_Ended, _name, _noting(_name))


def _as_read(rec):
    """-> the record as the file says it, without what a caller wrote into it."""
    return rec.was if type(rec) is _Ended and rec.was is not None else rec


def _handed(out):
    """-> the list a caller gets. Its own copy of each job that can still change (settle writes into it); an ended job is
    handed as it is kept, because nothing ends it twice. 2026-12-30: 2,262 of 2,263 jobs had ended and a keeper round held
    each of them three times, 1.8 MB a copy."""
    handed = {}
    for k, kept in out.items():
        v = _as_read(kept)
        if v.get("status") in _ENDED:
            if type(kept) is not _Ended or v is not kept:          # new from the file, or a caller wrote into it
                kept = out[k] = _Ended(v)
            handed[k] = kept
        else:
            handed[k] = dict(v)
    return handed


def ledger():
    """-> {id: the task, its later reports merged in order}. The file only grows: what was read is kept (by size, time
    and the last bytes read) and only the new tail is parsed; a changed or shorter file is read whole again. The caller
    gets its own copy of each task that has not ended (_handed)."""
    path = ledger_path()
    try:
        _carry_over(path)                                              # a new month: the running jobs come along
        _take_late_lines(path)                                         # and what an older copy still wrote to the old file
        read_ns = time.time_ns()
        st = path.stat()
        key = (str(path), st.st_size, st.st_mtime_ns)
        c = _CACHE
        if c.get("key") == key and st.st_mtime_ns < c["read_ns"] - _FRESH_NS:
            return _handed(c["out"])
        with open(path, "rb") as f:
            pos = c.get("pos", 0)
            fresh = True
            if c.get("path") == str(path) and 0 < pos <= st.st_size:
                f.seek(max(0, pos - _TAIL))
                fresh = f.read(min(pos, _TAIL)) != c.get("tail")       # the bytes before the old end are the same: it only grew
            out = {} if fresh else c["out"]
            f.seek(0 if fresh else pos)
            end, whole = _fold(out, f)
        base = 0 if fresh else pos
        _CACHE.clear()
        if base + end:
            with open(path, "rb") as f:
                f.seek(max(0, base + end - _TAIL))
                tail = f.read(min(base + end, _TAIL))
            _CACHE.update(path=str(path), pos=base + end, tail=tail, out=out)
            if whole:
                _CACHE.update(key=key, read_ns=read_ns)
        return _handed(out)
    except OSError:
        return {}


def _append(rec):
    _carry_over(ledger_path())
    with open(ledger_path(), "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _room(obj, detail):
    try:
        from ..autopilot import room
        from ..peers import machine                    # the line says which computer wrote it ([VAIO-LNX] task ...)
        room.append(room.line_for(os.environ.get("CLAUDE_CODE_SESSION_ID", "fieldkit-task"), os.getcwd(), "start",
                                  obj, machine.prefix(detail, tag_for())))
    except Exception:  # noqa: BLE001 - the ledger is the record; the room line is a courtesy
        pass


def task_id(brief_text, now=None):
    return (f"T-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}-"
            f"{hashlib.sha256(brief_text.encode('utf-8')).hexdigest()[:6]}")


def tag_for(on=None):
    """-> the machine tag of where the task runs: this machine, or the device it was sent to (peers/machine.py)."""
    try:
        from ..peers import machine
        return machine.tag_of(on) if on else machine.current()
    except Exception:  # noqa: BLE001 - no registry: no tag, said by the check (fieldkit sessions tag --check)
        return ""


def full_brief(text, tid, on=None, title=""):
    head = f"\nSESSION TITLE: {title} (title yourself exactly this; it starts with the machine's tag)\n" if title else ""
    back = (f"\nREPORT BACK (the command post reads it; do this before you exit): `fieldkit peers link send "
            f"\"fieldkit-task {tid} done branch=<branch> <one line>\"` (failed or blocked instead of done when so).\n"
            if on else "")
    from ..method import mistakes
    known = mistakes.dont_brief(text)                  # the known roadblocks of the areas this brief names, never the whole list
    head += f"\n{known.strip()}\n" if known else ""
    return text.rstrip() + "\n" + head + protocol.brief_tail(None if on else tid, headless=True) + back


def runbook_text(tid, brief, cwd, wall, model=None, agent=None, thinking=None, title=""):
    import yaml
    step = {"id": "work", "title": title or f"task {tid}", "agent": brief, "cwd": str(cwd),
            "budget": {"wall_minutes": int(wall)}}
    if model:
        step["model"] = model                  # the worker's model, from roles.yaml or --model (HARNESS-PLAN I5)
    if agent:
        step["coding_agent"] = agent
    if thinking:
        step["thinking"] = thinking
    body = yaml.safe_dump({"steps": [step]}, sort_keys=False, allow_unicode=True)
    fence = "`" * max(3, 1 + max((len(r) for r in re.findall(r"`+", body)), default=0))   # longer than any run inside
    return (f"# fieldkit task {tid}\n\nWritten by `fieldkit task start`; run headless by fieldkit autopilot.\n\n"
            f"{fence}runbook\n" + body + f"{fence}\n")


def brief_hash(text):
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def limit_of(t):
    """The minutes a job was started with; 0 = none. A record without the field is an old one, started with 120."""
    return 120 if t.get("wall") is None else int(t["wall"])      # waiter: reads an old record, gives no job a limit


def past_wall(t, minutes):
    """Has a job of this age outlived its time limit plus SLACK_MINUTES? Never when it has none (wall 0): then only
    its process says whether it runs."""
    wall = limit_of(t)
    return bool(wall) and minutes > wall + SLACK_MINUTES


def running_twin(h, title, now=None, tasks=None):
    """-> the started task with this brief hash or title that may still run, or None. A task whose process is gone
    (settle) or whose wall budget plus SLACK_MINUTES has passed does not count."""
    tasks = ledger() if tasks is None else tasks
    settle(tasks)
    now = time.time() if now is None else now
    for t in tasks.values():
        if t.get("status") != "started" or not (t.get("hash") == h or t.get("title") == title):
            continue
        try:
            age = (now - time.mktime(time.strptime(t["at"], "%Y-%m-%d %H:%M:%S"))) / 60
        except (KeyError, ValueError):
            age = 0
        if not past_wall(t, age):
            return t
    return None


ROW_ID = re.compile(r"^[A-Z]+\d+\.\d+[a-z]?$")       # a plan ROW (G11.36, C8.2), not a whole plan (P56)
AGAIN_MIN = 8                                          # --again WHY: the reason is words, not a flag


class AlreadyDone(AlreadyStarted):
    """The same brief (or plan row) already has a finished job; --again WHY runs it once more, logged."""


def row_still_open(plan, root=None, unquote=False):
    """-> True when the plan row's file (docs/plan/rows/ROW.md in root, else in Fieldkit) says it is not DONE.

    A row with many stages (G17.29: front door, cost, waves 1-5) gets one job per stage; one finished stage
    must not refuse the next. An unknown row keeps the old guard (I-59): False."""
    for base in (Path(root) if root else None, Path(__file__).resolve().parents[2]):
        if base is None:
            continue
        f = base / "docs" / "plan" / "rows" / f"{plan}.md"
        if not f.is_file():
            f = base / "docs" / "plan" / "done" / f"{plan}.md"       # a finished row (G19.166)
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.search(r"^state:\s*(.+)$", text, re.M)
        state = m.group(1).strip().strip("\"'") if unquote and m else ""     # a quoted state: "DONE ..."
        return bool(m) and not (state or m.group(1).strip()).upper().startswith("DONE")
    return False


ROW_IN_TEXT = re.compile(r"(?<![\w.])([A-Z]{1,3}\d+\.\d+[a-z]?)(?!\w|\.\w)")


def rows_named(text, root=None):
    """G19.161: -> the open plan rows (ids, in order) a brief's text names. A row with no file or already DONE is only a
    mention. Two jobs once built the same row because the brief named it and `--plan` did not."""
    seen = []
    for m in ROW_IN_TEXT.finditer(text or ""):
        if m.group(1) not in seen and row_still_open(m.group(1), root, unquote=True):
            seen.append(m.group(1))
    return seen


def split_plans(plan, brief_path, text, root):
    """-> (the first row, all rows) after --plan A,B,C; BriefRefused with the whole command when the text names one more."""
    plans = [x for x in re.split(r"[,\s]+", plan or "") if x]
    left_out = unnamed_rows_refusal(brief_path, text, plans, root)
    if left_out:
        raise BriefRefused(left_out)
    return (plans[0] if plans else plan), plans


def unnamed_rows_refusal(brief_path, text, plans, root=None):
    """-> one line with the whole command when the brief's text names an open plan row that --plan leaves out, else "". """
    out = [r for r in rows_named(text, root) if r not in plans] if plans else []
    return (f"the brief names plan row(s) {', '.join(out)} that --plan leaves out: two jobs would build the same row. "
            f"Run: fieldkit task start {brief_path} --plan {','.join(plans + out)}") if out else ""


def _edited_since(brief, t):
    """True when the brief file was changed after the finished job `t` started: new words are new work, not a repeat."""
    try:
        began = time.mktime(time.strptime(t["at"], "%Y-%m-%d %H:%M:%S"))
        return Path(brief).stat().st_mtime > began + 2
    except (KeyError, ValueError, TypeError, OSError):
        return False


def _is_repair(title):
    """A repair job ("Repair red pull request N", "Fix the red CI of PR N", "no merge into main for N minutes") or a
    decision the keeper asks for names itself so: its plan row only carries it, its subject is another than the row's
    own work."""
    return bool(re.search(r"\brepair\b|\bDecide what only a model can\b|\bred CI of PR\b|\bno merge into main\b",
                          title or "", re.I))


def _same_subject(title, other):
    """May two jobs of one plan row be the same work? Not when one of them is a repair, unless both have the same title."""
    return title == other or not (_is_repair(title) or _is_repair(other))


def finished_twin(h, brief, plan="", tasks=None, root=None, title=""):
    """-> the finished (done) task with this brief hash, this brief file or this plan row, or None (I-59).

    The same plan row counts only while the row is not known to be open: a stage of an open row is new work, and a REPAIR
    job with another title (a repair of a pull request that carries the row's id) is another subject, whichever of the two
    is the repair; any other job of a done row is refused (L09, G18.31)."""
    tasks = ledger() if tasks is None else tasks
    want = os.path.normcase(str(Path(brief).resolve())) if brief else ""
    row_counts = bool(plan and ROW_ID.match(plan)) and not row_still_open(plan, root)
    for t in tasks.values():
        if t.get("status") != "done":
            continue
        same_file = bool(want and t.get("brief")) and os.path.normcase(str(t["brief"])) == want \
            and not _edited_since(brief, t)
        same_row = row_counts and t.get("plan") == plan and _same_subject(title, t.get("title"))
        if t.get("hash") == h or same_file or same_row:
            return t
    return None


def again_why(again):
    """-> the reason given with --again WHY ('' for a bare --again or none)."""
    return again.strip() if isinstance(again, str) else ""


def again_origin(h, plan, tasks=None):
    """G19.170: -> the newest earlier job of this brief or plan row that named a branch, or None."""
    tasks = ledger() if tasks is None else tasks
    best = None
    for t in tasks.values():
        if t.get("branch") and (t.get("hash") == h or (plan and t.get("plan") == plan)):
            if best is None or str(t.get("at", "")) >= str(best.get("at", "")):
                best = t
    return best


def again_text(text, why, prev):
    """G19.170: the reason and the old branch and pull request are the FIRST lines of the second round's order."""
    lines = [f"SECOND ROUND. Reason it was sent back: {why}"]
    if prev:
        lines.append(f"Continue on branch {prev['branch']}" + (f" and push to pull request {prev['pr']}" if prev.get("pr") else "")
                     + ". Open no second pull request; do not build the change again, repair it.")
    return "\n".join(lines) + "\n\n" + text


def again_branch(wt, branch, run=None):
    """G19.170: put the second round's folder on the first round's branch. -> '' when done, else one line why not."""
    from . import worktrees
    kw = {"run": run} if run else {}
    rc, out = worktrees._git(wt, "fetch", "origin", branch, **kw)
    if rc != 0:
        return f"the first round's branch {branch} is not on GitHub ({out[:120]}): the second round starts from main"
    rc, out = worktrees._git(wt, "checkout", "-B", branch, "FETCH_HEAD", **kw)
    return "" if rc == 0 else f"the first round's branch {branch} cannot be checked out ({out[:120]}): the second round starts from main"


def again_apply(text, why, h, plan):
    """G19.170: -> (the order with the reason first, the first round's record or None); nothing changes without a reason."""
    if not why:
        return text, None
    plan = plan or (re.search(r"PLAN ITEM:\s*([A-Z]\d+(?:\.\d+[a-z]?)?)", text) or [None, ""])[1]
    prev = again_origin(h, plan)
    return again_text(text, why, prev), prev


def again_start(rec, wt, prev):
    """G19.170: the folder of a second round stands on the first round's branch; one line when that cannot be."""
    bad = again_branch(wt, prev["branch"]) if wt and prev else ""
    if bad:
        rec["again_branch_why"] = bad
        print(bad)


class DefectOpen(ValueError):
    """P23: the brief's earlier run was refused a read-only command; it is not run again until that defect is closed."""


class Parked(ValueError):
    """The brief names a branch or PR that was parked by strikes (its own CI failures beat every allowed model); the message says which."""


def money_gate(launch, now=None):
    """G11.40: over the money cap no real job starts (an injected launch is a test or a dry run)."""
    if launch is None:
        from . import costguard
        costguard.require_money(now)


class _StartLock:
    """One start at a time between the admit check and the ledger line (2026-12-13: seven jobs ran against a cap of
    six because parallel starts all read the ledger before any of them wrote its record). Same holder proof as the Zero
    anchor lock: a holder whose process is gone is taken over; a live one is waited for, then the start is queued."""

    def __init__(self, wait=None):
        from ..zero import anchor
        self.wait = float(os.environ.get("FIELDKIT_START_LOCK_S") or 180) if wait is None else wait
        self._lock = anchor.Lock(wait=self.wait)
        self._lock.path = state_dir() / "tasks.start.lock"

    def __enter__(self):
        from ..zero import anchor
        from . import routing                            # 2026-12-16: a held lock raised NameError, not "queued"
        try:
            self._lock.__enter__()
        except anchor.LockBusy as e:
            raise routing.ModeRefused(f"another job start holds the admit lock; this one stays queued ({e})")
        return self

    def __exit__(self, *a):
        self._lock.__exit__(*a)


def start(*args, **kw):
    """The ledger record of one started job (see _start). Admit and the ledger write are one atomic step: parallel
    starts take turns, so the cap in routing.yaml is never passed."""
    with _StartLock():
        return _start(*args, **kw)


def _start(brief_path, on=None, cwd=None, wall=0, title=None, call=None, launch=None, now=None, again=False,   # waiter: 0 = no limit
          worktree=None, plan=None, model=None, accept=None, allow_expensive=False, unpark=None, pin=False,
          park=None, agent=None, thinking=None, require_choice=False, by=None, need_question=False, difficulty=None,
          need_accept=False):
    """-> the ledger record. Raises ValueError when the brief is missing or empty or the worker model is an expensive
    one, Parked when it names a parked branch or PR (strikes), BriefRefused when it names no plan id
    (HARNESS-PLAN O3; `plan` gives one from outside), AlreadyStarted when the same brief is still started somewhere
    (unless again). `worktree`: (repo, tid) -> (path or None, why); default
    worktrees.make. `model`: the worker's model (default: roles.yaml worker.default); `accept`: the acceptance
    command a reviewer verdict needs before the task counts as done (I5, I7, gate())."""
    from . import waiting
    p = waiting.find(brief_path)                       # a queued brief that already started is kept in waiting/started/
    text = p.read_text(encoding="utf-8").strip() if p.is_file() else ""
    if not text:
        raise ValueError(f"no brief in {brief_path}")
    from ..method import strikes
    if unpark:                                         # owner-only flag; strikes logs it
        strikes.unpark(unpark, "task start --unpark")
    hits = strikes.named_in(text)
    if hits:
        raise Parked(strikes.refusal(hits))
    from . import brieflint
    root = cwd or os.getcwd()
    plan, plans = split_plans(plan, brief_path, text, root)   # --plan A,B: every row the brief serves (G19.161)
    missing = brieflint.start_refusals(text, root, plan, title, accept, need_question, need_accept, p)
    if missing:                                        # all of them in one message, never one per try
        raise BriefRefused(brieflint.refusal_text(missing))
    findings = brieflint.lint(text, root, plan, need_question=need_question)
    plain, _found = jobcard.plain_title(text, title)
    from . import acceptline
    accept = accept or acceptline.find(text)          # G15.4: a brief alone is a suggestion; a command is binding
    if plan:
        text += f"\nPLAN ITEM: {plan}"
    tid = task_id(text, now)
    from ..peers import machine
    title = machine.prefix(plain, tag_for(on))
    h = brief_hash(text)
    from .. import refusals
    dfx = refusals.blocking_defect(h, ledger())
    if dfx:
        raise DefectOpen(f"an earlier run of this brief was refused a read-only command ({dfx['key']}): a defect, not an "
                         "owner question. Not re-run until the cause is known: fieldkit refusals close KEY --test FILE::TEST")
    twin = None if again else running_twin(h, title, now)
    if twin:
        raise AlreadyStarted(f"already started: {twin['id']} on {twin.get('on')} at {twin.get('at')} "
                             f"({twin.get('title', '')[:60]}); `fieldkit task status` says how it stands; "
                             "--again WHY starts it anyway")
    why_again = again_why(again)
    row = plan or (re.search(r"PLAN ITEM:\s*(\S+)", text) or [None, ""])[1]
    done = None if len(why_again) >= AGAIN_MIN else finished_twin(h, p, row, root=cwd, title=title)
    if done:                                           # I-59: a finished job is never run twice by accident
        raise AlreadyDone(f"already done: {done['id']} at {done.get('at')} ({done.get('title', '')[:60]})"
                          + (f", branch {done['branch']}" if done.get("branch") else "")
                          + (f", PR {done['pr']}" if done.get("pr") else "")
                          + f"; read it with `fieldkit task status`. Running it again redoes its steps: only with "
                          f"--again WHY (at least {AGAIN_MIN} characters, logged)")
    from . import joblease
    if not on and not again:
        joblease.check(brief_hash=h, now=now)          # I-59: a live runner of this brief holds it (raises Held)
    from . import routing
    from . import modelexception as _mx                  # G10.5: the owner's standing worker choice (models allow)
    st = _mx.standing(now)
    from . import jobmodel                               # P78: the ONE decision; a grant is permission, never a choice
    difficulty = jobmodel.level_in(difficulty, text)     # G19.168: the level is known before any model is filled in
    model = typed = jobmodel.typed_model(model)          # only a typed model counts as asked; `opus` = the allowed one
    if st and not model and agent in (None, st["agent"]):
        model = jobmodel.decide({"agent": agent or st["agent"], "difficulty": difficulty})["model"]
        if require_choice:
            agent, thinking = agent or st["agent"], thinking or st["thinking"]
    if require_choice or agent is not None or thinking is not None:
        from . import models as _models
        ch = routing.choice()
        eff_agent = agent or ch.get("agent") or None
        eff_model = model or (ch.get("ceiling") if ch.get("agent") else None)
        eff_thinking = thinking or ch.get("thinking") or None
        vchk = _models.validate_agent_choice(
            agent=eff_agent,
            model=eff_model,
            thinking=eff_thinking,
            require_explicit=True,
            role="worker",
            origin="task start" + (f" --on {on}" if on else ""),
        )
        if not vchk["ok"] and vchk.get("needs_choice"):     # P39: the person picks from what works now; headless:
            from . import choice, counsel                    # the owner's recorded choice per job type, else inbox
            vchk = choice.resolve((counsel.work_kind(text) or {}).get("kind") or "task", origin="task start" + (f" --on {on}" if on else ""))
        if not vchk["ok"]:
            raise ValueError(vchk["why"])
        agent = vchk["agent"]
        model = vchk["model"]
        thinking = vchk["thinking"]
        pin = True
    ok, why = routing.admit(ledger(), on, now)           # solo / multiplayer (routing.yaml): the quota guard
    if not ok:
        routing.log({"id": tid, "action": "refused", "why": why})
        raise routing.ModeRefused(why)
    if not on:                                           # a job here waits while this computer is hot or busy (thermal/budget.yaml)
        from ..thermal import budget as heat
        waits = heat.gate(plain)
        if waits:
            routing.log({"id": tid, "action": "deferred", "why": waits})
            raise routing.ModeRefused(waits)             # nothing is dropped: the brief stays, the keeper asks again in 5 min
    dec = jobmodel.decide({"agent": agent, "model": typed, "thinking": thinking, "difficulty": difficulty}, log=True)
    if dec["refused"]:
        raise ValueError(dec["reason"])
    if difficulty and not typed:
        model = dec["model"]
        jobmodel.say(dec)                                # G19.168: never a silent step down
        thinking = thinking or dec["thinking"]
        pin = True                                       # the level is the owner's pick: the router does not go below it
    if model and not pin:                                # the owner's ceiling passes the cost guard BEFORE the router
        from . import models as _models, roles as _roles
        _models.require(_roles.worker_model(model, allow_expensive=allow_expensive), "worker", "task start")
    if not pin:                                          # the router goes down from the ceiling, never above it
        requested = model or routing.choice()["ceiling"]
        r = routing.route(text, model, pin, plan)
        routing.log({"id": tid, "action": r["action"], "model": r["model"], "why": r["why"]})
        if r["action"] == "park" and r["why"].startswith("risk score"):
            # rules/CORE.md MODELS: "a refusal degrades to Sonnet". 2026-12-14: a 20-row brief scored "needs fable"
            # (its length and the five tests' words), was parked, and 72 open rows waited a day while 5 slots sat idle.
            # The job now starts on Sonnet; a stronger model stays the owner's pasted command (--model X --pin).
            # Owner 2026-12-14: never parked for its size or risk; opus takes it when the owner allows opus
            # (`models allow` or a signed mandate), else sonnet. Fable stays the owner's pasted command.
            from . import slotfill as _sf
            up = jobmodel.typed_model("opus") if _sf.opus_allowed() else "sonnet"
            routing.log({"id": tid, "action": "degrade", "model": up,
                         "why": f"{r['why']}; fable needs the owner's command: runs on {up}, never parked"})
            r = dict(r, action="degrade", model=up)
            if up != "sonnet":
                model, pin, allow_expensive = up, True, True
        if r["action"] == "park":                        # no model available now, or a floor above the owner's ceiling
            (park or routing.park)(plain, f"{r['why']}; start it with --model {model or 'fable'} "
                                   "--pin --allow-expensive if the owner agrees")
            raise routing.ModelParked(f"parked in the owner inbox: {r['why']}")
        if r["model"]:
            model = r["model"]
        from . import counsel                            # P35: the work kind may go lower (gather, report) or up (code)
        k = counsel.apply_kind(text, model or "sonnet")
        rungs = counsel.ladder()
        if k["changed"] and requested and (counsel.rung_index(k["model"], rungs) or 0) > (
                counsel.rung_index(requested, rungs) or 0):
            k["changed"] = False                         # the owner's --model is a ceiling: never raised above it
        if k["changed"]:
            routing.log({"id": tid, "action": "work-kind", "model": k["model"], "why": k["why"]})
            model = k["model"]
    else:
        from . import counsel
        waste = counsel.waste_note(text, model or "")
        if waste:
            findings = list(findings) + [("warn", waste)]
    if not agent or agent == "claude":
        from . import roles
        model = roles.worker_model(model, allow_expensive=allow_expensive)
        from . import models
        model = models.require(model, "worker", "task start" + (f" --on {on}" if on else ""))   # a hard refusal, logged
    money_gate(launch, now)
    from . import smallbrief
    if smallbrief.is_small(model):                     # G15.26: added after routing, so its words never pick the model
        text = smallbrief.with_rules(text)
    text, prev = again_apply(text, why_again, h, plan)    # G19.170: the reason was in the ledger only; the worker never read it
    brief = full_brief(text, tid, on, title)
    began = time.monotonic()
    chosen_agent = agent or "claude"
    rec = {"id": tid, "title": title, "brief": str(p.resolve()), "on": on or "here", "tag": tag_for(on),
           "from": socket.gethostname(), "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
           "status": "started", "hash": h, "wall": int(wall), "agent": chosen_agent, "model": model,
           "thinking": thinking or "",
           "plan": plan or (re.search(r"PLAN ITEM:\s*([A-Z]\d+(?:\.\d+[a-z]?)?)", text) or [None, ""])[1]}
    rec["rows"] = list(dict.fromkeys(plans[:1] + plans[1:] + rows_named(text, root)))   # every row it works on: the keeper and status read this
    roots = [Path(cwd or os.getcwd()).resolve(), jobcard.REPO]
    rec["part_of"] = jobcard.part_of(plain, rec["plan"], text, roots)
    rec["by"] = jobcard.started_by(by)
    if why_again:
        rec["again"] = kept_note(why_again)
    warns = [m for sev, m in findings if sev == "warn"]
    warns += filter(None, [acceptline.general_warning(accept)])     # G19.171: the general check proves nothing about the row
    if warns:
        rec["warnings"] = warns
    if accept:
        rec.update(accept=accept, accept_cwd=str(Path(cwd or os.getcwd()).resolve()), failures=0)
    if on:
        from ..peers import link
        from . import sessionmode
        r = (call or link.call)({"verb": "ask", "agent": chosen_agent, "brief": brief, "model": model,
                                 "thinking": thinking, "session_mode": sessionmode.current(sessionmode.session_id({}))},
                                timeout=30, device=on)
        ok = bool(r.get("ok") and r.get("started"))
        rec.update(how="link ask", answer=r.get("why") or r.get("error") or "",
                   status="started" if ok else "not-started", peer_job=r.get("job") or "")
    else:
        d = state_dir() / "tasks" / tid
        d.mkdir(parents=True, exist_ok=True)
        rb = d / f"{tid}.md"
        from . import worktrees
        try:
            wt, wwhy = worktrees.maker(text, worktree)(Path(cwd or os.getcwd()).resolve(), tid)
        except worktrees.Refused as e:
            rec.update(how="autopilot runbook", status="not-started", answer=kept(f"no worktree of its own: {e}", 300))
            _append(rec)
            _room(f"task:{tid}", f"task not-started {rec['on']}: {rec['title']} ({rec['answer']})")
            return rec
        rec.update(worktree=str(wt) if wt else "", worktree_why=wwhy)
        again_start(rec, wt, prev)
        if wt:
            joblease.check(worktree=wt, now=now)       # I-59: one runner per worktree; a resume waits for the last one
        rb.write_text(runbook_text(tid, brief, wt or Path(cwd or os.getcwd()).resolve(), wall, model,
                                   agent=chosen_agent, thinking=thinking, title=plain),
                      encoding="utf-8")
        jobcard.write(rb, jobcard.build(tid, plain, rec["part_of"], rec["by"], rec["at"], jobcard.why_line(text)))
        if chosen_agent == "claude":
            from . import modelauth
            auth = modelauth.check()
            if not auth["ok"]:                 # P9 f: the job waits for the login, it is not launched into a death
                rec.update(how="autopilot runbook", runbook=str(rb), status=modelauth.WAITING,
                           answer=kept(modelauth.wait_line(auth), 300))
                modelauth.file_inbox(auth["why"])
                worktrees.own(wt, -1, tid)       # no process yet; the ledger says it waits, so its folder stays
                _append(rec)
                _room(f"task:{tid}", f"task {rec['status']} {rec['on']}: {rec['title']} ({rec['answer']})")
                return rec
        launch_given = launch is not None
        if launch is None:
            from ..buildh import window
            launch = window.launch
        try:
            r = launch(["runbook", "run", str(rb)])
            rec.update(how="autopilot runbook", runbook=str(rb), pid=r.get("pid"), log=r.get("log"))
            from . import jobpid
            rec["born"] = jobpid.birth(r.get("pid"))
            worktrees.own(wt, r.get("pid"), tid)
            if r.get("pid"):
                try:
                    lease = joblease.take(tid, r.get("pid"), wt or "", h, r.get("log") or "", wall=wall, now=now)
                    if lease.get("took_over"):
                        rec["took_over"] = lease["took_over"]
                except joblease.Held as e:              # a runner won the race between check and launch: said
                    rec["lease"] = str(e)[:300]
            if not launch_given and rec.get("pid"):     # P9: a real job runs, so the keeper timer is there to move work on
                from . import spares
                spares.stock_later(wt)
                try:
                    from . import keeper
                    rec["keeper"] = keeper.ensure_timer()
                except Exception:  # noqa: BLE001 - the timer is a courtesy of the start, never a reason to fail it
                    pass
        except Exception as e:  # noqa: BLE001 - the refusal is the answer, recorded
            rec.update(how="autopilot runbook", runbook=str(rb), status="not-started", answer=str(e)[:300])
            worktrees.own(wt, -1, tid)               # no process: reap takes the tree back once it is clean
    rec["start_s"] = round(time.monotonic() - began, 1)  # `fk where` shows the median
    _append(rec)
    _room(f"task:{tid}", f"task {rec['status']} {rec['on']}: {rec['title']} ({rec.get('answer') or rec.get('how')})")
    return rec


def start_run(argv, on, tree, project="Gorilla.Fieldkit", artefacts=(), wall=60, send=None, now=None, again=False):
    """A task with no AI (HARNESS-PLAN C3 a): plain heavy work, a build or test line, on a device of the household,
    which needs no model and no agent there (the VAIO and the Mac run no local model). The tree goes first, then a
    `run` job (fieldkit/orchestrate_work.py): `fieldkit ARGS` is a Fieldkit command line, anything else a build or
    test program (orchestrate_work.PROGRAMS). The worker signs a result with the exit code, the test count, every
    artefact's sha256 and the log tail; `fieldkit task status` turns it into done or failed (collect_jobs).
    -> the ledger record. Raises ValueError for a bad line, AlreadyStarted as start() does."""
    from .. import orchestrate_work as ow
    argv = [str(a) for a in argv or []]
    if not on:
        raise ValueError("a run task goes to a device (--on DEVICE); here, run the line itself (fieldkit emerge, "
                         "fieldkit guard --)")
    if not argv or not tree or not Path(tree).exists():
        raise ValueError(f"a run task needs the line after -- and an existing --tree (got {tree!r})")
    plain = argv[0] != "fieldkit"
    line = argv if plain else argv[1:]
    from ..peers import machine
    title = machine.prefix(f"run: {' '.join(argv)}"[:100], tag_for(on))
    blob = json.dumps([line, plain, str(Path(tree).resolve()), list(artefacts), on])
    h = brief_hash(blob)
    twin = None if again else running_twin(h, title, now)
    if twin:
        raise AlreadyStarted(f"already started: {twin['id']} on {twin.get('on')} at {twin.get('at')} "
                             f"({twin.get('title', '')[:60]}); `fieldkit task status` says how it stands; "
                             "--again starts it anyway")
    tid = task_id(blob, now)
    jid, said, t = (send or ow.send)("run", on, str(tree), project, argv=line, artefacts=list(artefacts), wall=wall,
                                     plain=plain)
    rec = {"id": tid, "title": title, "brief": "", "on": on, "tag": tag_for(on), "from": socket.gethostname(),
           "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "hash": h, "wall": int(wall),
           "how": "link job run (no AI)", "job": jid or "", "project": project,
           "digest": (t or {}).get("digest") or "", "answer": said,
           "status": "started" if said == "sent" or str(said).startswith("already") else "not-started"}
    _append(rec)
    _room(f"task:{tid}", f"task {rec['status']} {on}: {title} ({said})")
    return rec


def _run_jobs(tasks):
    return [t for t in tasks.values() if t.get("status") == "started" and t.get("job")]


def collect_jobs(tasks, result_of=None, check=None):
    """Each started run task whose job has a result here -> a done or failed report, once. done needs a result
    signed by a pinned worker key, status pass, and every artefact here with the sha256 the worker signed (the boss
    checks the artefact, not the exit code). -> [report records]."""
    waits = _run_jobs(tasks)
    if not waits:
        return []                          # nothing waits for a result: the worker's modules (4.5 MB) are not loaded
    from .. import orchestrate_work as ow
    from ..mandate import jobs
    result_of = result_of or ow.verified_result
    check = check or ow.artefacts_check
    led = None
    out = []
    for t in waits:
        led = jobs._ledger() if led is None else led
        e = led.get(t["job"]) or {}
        if e.get("status") in (None, "sent"):
            continue
        r = result_of(t["job"], t.get("project") or "Gorilla.Fieldkit", t.get("digest") or "")
        if r is None:
            status, note = "failed", f"the worker said {e.get('status')}, but no result signed by a pinned worker key"
        else:
            bad = [f"{n}: {why}" for n, ok, why in check(r) if not ok]
            first = (r.get("evidence") or "").splitlines()[:1]
            status = "done" if r.get("status") == "pass" and not bad else "failed"
            note = "; ".join([f"{r.get('status')} on {r.get('host')}", *first,
                              *[c.get("text", "") for c in r.get("concerns") or []], *bad])
        rec = report(t["id"], status, note=note, source=f"job {t['job']}")
        t.update(status=status, note=rec["note"])
        out.append(rec)
    return out


def check_folder(task):
    """The folder a job's acceptance command and its reviewer run in: the job's own work folder while it exists. That folder
    is removed once the job's change is merged; the command then could not start, and on 2026-12-22 a merged job was sent
    back as failed for it. Then the check runs on the merged code: the tree that follows every merge when the job was
    started from a Fieldkit folder, else the folder it was started from."""
    work, start = task.get("worktree"), task.get("accept_cwd")
    if work and Path(work).is_dir():
        return work
    if start and (Path(start) / "fieldkit" / "lifecycle").is_dir():
        from ..core import installed
        return str(installed.updated_folder(start))
    return start or work


def _shared_folder(task, cwd):
    """G19.171: -> why the reviewer may not repair in `cwd`, or ''. A repair is committed whole (git add -A), so it is made in
    the job's own work folder only, never in one other sessions work in."""
    own = task.get("worktree")
    if own and cwd == own:
        return ""
    return "this job has no work folder of its own" + (f" any more ({own} is gone)" if own else "")


def gate(tid, task, result, reviewer=None, fixer=None):
    """C3b: an AI task that has an acceptance command is done only on a passing verdict (roles.py). -> the verdict
    {kind, why}; a task without one is not gated (None). The worker's own report of done is only the claim; the
    verdict is recorded on the task (verdict, failures) and sent back/fixed by the reviewer per roles.yaml."""
    if not task.get("accept"):
        return None
    from . import roles
    cwd = check_folder(task)
    failures = int(task.get("failures") or 0)
    brief = Path(task["brief"]).read_text(encoding="utf-8") if task.get("brief") and Path(task["brief"]).is_file() \
        else task.get("title", "")
    if task.get("brief"):
        brief = f"TASK FILE: {task['brief']}\n\n{brief}"
    v = (reviewer or roles.review)(brief, result, task["accept"], failures, cwd=cwd)
    shared = _shared_folder(task, cwd)
    if v["kind"] == "fix_itself" and shared:
        v = dict(v, kind="send_back", why=f"{v['why']}\n\nThe reviewer did not repair it: {shared}")
    if v["kind"] == "fix_itself":
        f = (fixer or roles.fix_itself)(brief, result, v["why"], task["accept"], cwd=cwd)
        v = dict(v, kind=f["kind"], why=f["why"], fixed_by=roles.reviewer_model() if f["kind"] == "pass" else "",
                 **{k: f.get(k, "") for k in REPAIR_KEYS})
    return v


class BeingJudged(ValueError):
    """This job's result is being checked by another process right now, or was checked and passed; the message says which."""


class _Judge:
    """One check of one job at a time (2026-12-22: four reviewers, each allowed to repair, worked in the one worktree of
    job 8e38dd, because `task report` ran three times and every reader of the job list started a check too). The holder is
    known by its process: when that is gone the next check takes over. A second one never waits: the first writes the verdict."""

    def __init__(self, tid):
        from ..zero import anchor
        self._lock = anchor.Lock(wait=0)
        self._lock.path = state_dir() / "judging" / f"{tid}.lock"
        self.tid = tid

    def __enter__(self):
        from ..zero import anchor
        try:
            self._lock.__enter__()
        except anchor.LockBusy:
            h = self._lock._holder() or {}
            since = time.strftime("%H:%M", time.localtime(h["at"])) if h.get("at") else "just now"
            raise BeingJudged(f"{self.tid} is already being checked (process {h.get('pid', '?')}, since {since}); its verdict is "
                              f"written when that check ends. Do not report again: `fieldkit task watch {self.tid}` waits for it")
        return self

    def __exit__(self, *a):
        self._lock.__exit__(*a)


def being_checked(tid):
    """Is a live process checking this job's result right now (its reviewer may be repairing the work)?"""
    lock = _Judge(tid)._lock
    h = lock._holder()
    return bool(h) and not lock._stale(h)


def check_ended(tid):
    """Check one ended job, in a process of its own: a reviewer may read and repair for an hour, and the keeper's round
    waited for it, so nothing was merged or started (2026-12-22, 16:17 to 16:46)."""
    led = {k: t for k, t in ledger().items() if k == tid}
    return settle(led, gate_fn=gate)


class E2EMissing(ValueError):
    """A port-to-an-OS task reported done without the end-to-end CI job that proves it ran there (plan P37)."""


def e2e_refusal(task, note, root="."):
    """-> the sentence refusing `done`, or ''. A task whose brief ports a feature to an OS is done only when its brief
    (an `E2E: JOB` line) or its done note names a job of .github/workflows that exists."""
    from . import brieflint
    b = task.get("brief")
    try:
        text = Path(b).read_text(encoding="utf-8") if b and Path(b).is_file() else ""
    except OSError:
        text = ""
    if not brieflint.ports_to_os(text or task.get("title", "")):
        return ""
    jobs = brieflint.e2e_jobs(root)
    named = brieflint.e2e_named(text)
    if named and named in jobs:
        return ""
    if any(j in (note or "") for j in jobs):
        return ""
    return ("this task ports a feature to an OS, and `done` needs the end-to-end CI job that RAN it there: name a job "
            "of .github/workflows in --note (e.g. e2e-leakgate-linux), or `E2E: JOB` in the brief")


def kept_note(note):
    from . import roles
    return roles.kept(note)


def still_works(task, alive=None):
    """Is the job's own process, proven by its start time and not by its number alone, still running here?"""
    born = task.get("born")
    if task.get("on") != "here" or not task.get("pid") or not isinstance(born, dict) or not born.get("create_time"):
        return False
    from . import jobpid
    try:
        return jobpid.alive(task, alive)
    except (OSError, ValueError):
        return False


def sent_back(rec, task):
    """The ledger line of a job whose `done` was refused. Its worker reads the refusal and goes on in the same process,
    so the job keeps its place and its pull request until that process ends (settle() then judges it again). Written
    as failed while it worked, it was counted as a free place and a second job started on the same work (2026-12-22)."""
    held = dict(rec, pr=rec.get("pr") or task.get("pr"))                   # a report may leave out what an earlier one named
    _hold_if_sent_back(held)                    # first: the hold writes the judged commit (verdict_head), as _close does
    line = dict(rec, status="started", sent_back=rec["reported"]) if still_works(task) else dict(rec)
    _append(dict(line, verdict_head=held.get("verdict_head", "")))         # always written: an older head is never reused


REPAIR_KEYS = ("commit", "points", "last_review", "repair_report")     # G19.171: verdict_text writes them into the report file


HELD = ("send_back", "fix_itself")          # fix_itself: failed twice, and the reviewer's own repair did not pass either
PR_URL = re.compile(r"github\.com/([^/\s]+/[^/\s]+)/pull/(\d+)")


def pr_address(pr):
    """-> (OWNER/NAME in small letters, number) of a pull request's address, or None: a number alone names no repository."""
    m = PR_URL.search(str(pr or ""))
    return (m.group(1).lower(), int(m.group(2))) if m else None


def stands_sent_back(t):
    """-> True (the job's newest verdict sends it back), False (it passed) or None (not judged). A check that did not end
    (`not_finished`) judges nothing: a job that failed before it is still sent back."""
    v = t.get("verdict")
    if v == "not_finished":
        return True if int(t.get("failures") or 0) else None
    return True if v in HELD else False if v == "pass" else None


def _hold_if_sent_back(rec):
    """Both roads that record a verdict end here (G19.156): hold the pull request and say in one room line what came of
    it, a refused hold too."""
    said = hold_pr(rec) if rec.get("verdict") in HELD else ""
    if said:
        _room(f"task:{rec['id']}", f"pull request {rec.get('pr')} " + (said if said.startswith("NOT held") else f"not final: {said}"))


def _gh_of(slug):
    """GitHub for the repository `slug`; ValueError for one of another owner: a verdict is never written on a stranger's page."""
    from ..method import train
    gh = train.GH(Path(__file__).resolve().parents[2])
    if slug.split("/")[0] != gh.slug.lower().split("/")[0]:
        raise ValueError(f"{slug} belongs to another owner")
    gh.slug = slug
    return gh


def hold_pr(rec, gh=None):
    """G19.156: the reviewer sent the job back, so its pull request is not final: the same step as `fieldkit ship ready
    PR --pending TEXT`, in the repository its address names, so the merge queue leaves it. -> one line: why, or "NOT held:
    ..." when GitHub did not do it; "" when there is no pull request to hold."""
    if not rec.get("pr") or (gh is None and os.environ.get("PYTEST_CURRENT_TEST")):   # a test never calls the real GitHub
        return ""
    at = pr_address(rec["pr"])
    if not at:
        return f"NOT held: {rec['pr']} is no pull request address (OWNER/NAME is missing)"
    why = "sent back by its reviewer: " + " ".join(str(rec.get("verdict_why") or "the job's claim failed").split())[:160]
    try:
        return _hold_at(at, why, gh or _gh_of(at[0]), rec)
    except Exception as e:  # noqa: BLE001 - the ledger line is written; a failed hold is said, not hidden
        return f"NOT held: {type(e).__name__}: {e}"


def _hold_at(at, why, gh, rec=None):
    """Hold pull request `at` (repository, number) on GitHub. -> `why`, or "NOT held: ..." with what GitHub said. The
    commit the hold judged goes into `rec["verdict_head"]`: a later commit frees the request (G19.161)."""
    from ..method import train
    if gh.slug.lower() != at[0]:
        return f"NOT held: it is in {at[0]}, not in {gh.slug}"
    r = train.ready(gh.repo, at[1], gh, pending=why)
    if rec is not None:
        rec["verdict_head"] = r.get("head") or ""
    return why if r["ok"] else f"NOT held: {r['state']}: {r.get('error') or r['next']}"


def not_finished(tid, task, branch, pr, source, note):
    """The acceptance command had not ended when the waiter's time did: the job is `blocked`, noted "NOT FINISHED", with
    no failure counted and no send-back; settle or a person runs the command again. Never `failed`."""
    rec = {"id": tid, "status": "blocked", "branch": branch, "pr": pr,
           **stored(tid, "NOT FINISHED: " + note, {"kind": "not_finished", "why": "the acceptance command did not finish"}),
           "source": source, "verdict": "not_finished", "failures": int(task.get("failures") or 0),
           "reported": time.strftime("%Y-%m-%d %H:%M:%S")}
    _append(rec)
    _room(f"task:{tid}", f"task acceptance not finished (not failed): {note[:200]}")
    board(tid)
    return rec


def report(tid, status, branch="", pr="", note="", source="local", reviewer=None, fixer=None):
    """Write one report. A done of a job with an acceptance command is checked first, one check at a time (BeingJudged)."""
    if status not in STATUSES[1:]:
        raise ValueError(f"status is one of {', '.join(STATUSES[1:])}")
    if status == "done" and source != "verdict" and (find(tid) or {}).get("accept"):
        with _Judge(tid):
            last = find(tid) or {}
            if last.get("status") == "done" and last.get("verdict") == "pass" and pr in ("", last.get("pr")):
                return last                             # checked and passed already: the same claim is not checked again
            return _report(tid, status, branch, pr, note, source, reviewer, fixer)
    return _report(tid, status, branch, pr, note, source, reviewer, fixer)

def _report(tid, status, branch, pr, note, source, reviewer, fixer):
    task = find(tid) or {}
    if status == "done" and source != "verdict":
        why = e2e_refusal(task, note)
        if why:
            raise E2EMissing(why)
    verdict = {}
    if status == "done" and task.get("accept") and source != "verdict":
        from . import acceptline                      # G15.4: the command runs here, never taken on the worker's word
        from . import roles                           # a first failure is a plain send_back, no model; from the second the
        need = int(roles.load()["verdict"]["worker_failures_before_fix"])      # gate below lets reviewer and fixer act
        early = int(task.get("failures") or 0) + 1 < need or bool(acceptline.FILE.match(task["accept"].strip()))
        ok, text = acceptline.run(task["accept"], check_folder(task)) if early else (True, "")
        if ok == roles.UNFINISHED:                    # G14.47: the wait ran out, the command did not fail: not sent back
            return not_finished(tid, task, branch, pr, source, f"{text[-1500:]} | worker said: {note}")
        if not ok:
            note = f"NOT DONE: acceptance `{task['accept']}` failed: {text[-4000:]} | worker said: {note}"
            refused = {"kind": "send_back", "why": "the acceptance command failed"}
            rec = {"id": tid, "status": "failed", "branch": branch, "pr": pr, **stored(tid, note, refused), "source": source,
                   "accept_failed": True, "verdict": "send_back", "verdict_why": "the acceptance command failed",
                   "failures": int(task.get("failures") or 0) + 1, "reported": time.strftime("%Y-%m-%d %H:%M:%S")}
            sent_back(rec, task)
            _room(f"task:{tid}", f"task failed acceptance: {note[:200]}")
            board(tid)
            return rec
        verdict = gate(tid, task, note, reviewer, fixer) or {}
        if verdict and verdict["kind"] == "not_finished":
            return not_finished(tid, task, branch, pr, source, f"{verdict['why']} | worker said: {note}")
        if verdict and verdict["kind"] != "pass":
            # not done: the worker's claim failed its acceptance. send_back: the task goes again (failures + 1)
            status = "failed"
            note = f"verdict {verdict['kind']}: {verdict['why']} | worker said: {note}"
    rec = {"id": tid, "status": status, "branch": branch, "pr": pr, **stored(tid, note, verdict), "source": source,
           "reported": time.strftime("%Y-%m-%d %H:%M:%S")}
    unbacked = honesty_of(task, note) if status == "done" else []
    if unbacked:                                      # rule HONESTY: a DONE note's claims against the job's own log
        rec["honesty"] = unbacked
    if verdict:
        rec.update(commit=verdict.get("commit", ""), verdict=verdict["kind"],
                   verdict_why=kept_note(verdict["why"]),
                   failures=int(task.get("failures") or 0) + (0 if verdict["kind"] == "pass" else 1))
    if verdict and verdict["kind"] != "pass":
        sent_back(rec, task)
    else:
        _append(rec)
    _room(f"task:{tid}", f"task {status}: branch {branch or '-'} PR {pr or '-'} {note[:200]}")
    board(tid)
    return rec


def _quoted_evidence(note, log, honesty):
    """The part of a job log the honesty check uses: only the quotes of `note` that the log holds word for word (the check
    asks `quote in evidence` and nothing else). The log is read one line at a time with a window as long as the longest
    quote, never whole."""
    norm = honesty._norm
    want = {norm(q) for ln in note.splitlines() for m in honesty.QUOTE.finditer(ln) if (q := norm(m.group(1) or m.group(2)))}
    found, room = [], max(map(len, want), default=0)
    buf = ""
    if want:
        with open(log, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                buf = (buf + " " + norm(line))[-(room + len(line) + 2):]
                for q in [q for q in want if q in buf]:
                    want.discard(q)
                    found.append(q)
                if not want:
                    break
                buf = buf[-room:]
    return "\n".join(found)


def honesty_of(task, note):
    """-> [detail] of fieldkit honesty findings of a done note against the task's job log (empty: backed, or no log
    to judge from). Recorded on the report and the Board, never blocking: the acceptance gate decides done."""
    log = task.get("log")
    if not note or not log or not os.path.isfile(log):
        return []
    try:
        from ..method import honesty
        found = honesty.check(note, _quoted_evidence(note, log, honesty), offline=True, require_nv=False)
    except Exception:  # noqa: BLE001 - a checker crash never loses the report
        return []
    return [f"{x['kind']}: {x['detail']}"[:200] for x in found]


ATTACH_NEWEST = 30       # G18.25/L30: the status counts owner actions for the newest jobs only (measured below)


def attach_owner_actions(tasks, jobs=None):
    """Each task whose job ran on this computer gets `owner_actions` (its count) and `owner_causes` (HARNESS-PLAN I9;
    owner_actions.py). In place; a task that ran elsewhere is counted there and keeps no number here.
    G18.25/L30: the count reads every session record since the OLDEST job's day; with months of jobs in the ledger
    `fieldkit task status` took 115 s (measured 2026-12-22, 0.1 s of it the ledger). It now reads since the day of
    the ATTACH_NEWEST-th newest job; older jobs show no number here (`fieldkit friction jobs` counts them all)."""
    if jobs is None:
        try:
            from . import owner_actions
            starts = sorted((t.get("at") for t in tasks.values() if t.get("at")), reverse=True)[:ATTACH_NEWEST]
            jobs = owner_actions.count(min(starts)[:10]) if starts else []
        except Exception:  # noqa: BLE001 - the count is a courtesy on the status; `friction jobs` says why
            return tasks
    from .owner_actions import by_task
    for tid, j in by_task(jobs).items():
        if tid in tasks:
            tasks[tid]["owner_actions"] = j["count"]
            tasks[tid]["owner_causes"] = [f"{a['cause']}: {a['detail']}" for a in j["actions"]]
    return tasks


def board(tid, jobs=None):
    """One row per task in state/coordination/PLAN.md (only when the plan exists: a missing plan is said, not made)."""
    t = attach_owner_actions({tid: dict(ledger().get(tid) or {})}, jobs).get(tid) or {}
    try:
        from ..tokens.rotate import coordination_dir
        plan = coordination_dir() / "PLAN.md"
    except Exception:  # noqa: BLE001
        return False
    if not plan.is_file():
        return False
    cell = lambda s: " ".join(str(s or "-").split()).replace("|", "/")   # noqa: E731
    from ..peers import machine
    title = machine.prefix(t.get("title"), t.get("tag") or tag_for(None if t.get("on") in (None, "here") else t["on"]))
    with open(plan, "a", encoding="utf-8") as f:
        f.write(f"| Task (fieldkit task) {cell(tid)} | {cell(t.get('on'))} | {cell(t.get('status'))} | "
                f"{cell(title)} | branch {cell(t.get('branch'))}, PR {cell(t.get('pr'))} | "
                f"{cell(t.get('note'))[:300]}{owner_cell(t)} |\n")
    return True


def owner_cell(t):
    """'; owner actions N' (WARN above 0) when the task was counted here; nothing when it ran elsewhere."""
    if "owner_actions" not in t:
        return ""
    from .owner_actions import label
    return f"; {label(t['owner_actions'])}"


def ingest(items=None):
    """Reports that came over the cable ("fieldkit-task ID done ...") -> the ledger, once each. -> [records]."""
    if items is None:
        try:
            from ..peers import link
            items = link.inbox()
        except Exception:  # noqa: BLE001
            return []
    have = ledger()
    seen = {r.get("link_n") for r in have.values()}
    out = []
    for i in items:
        m = REPORT.search(i.get("text") or "")
        if not m or m["id"] not in have or f"{i.get('from_host')}:{i.get('n')}" in seen:
            continue
        rec = {"id": m["id"], "status": m["status"], "branch": m["branch"] or "", "pr": m["pr"] or "",
               **stored(m["id"], m["note"]), "source": f"link {i.get('from_host')}",
               "link_n": f"{i.get('from_host')}:{i.get('n')}", "reported": i.get("at")}
        _append(rec)
        board(m["id"])
        out.append(rec)
    return out


def settle(tasks, alive=None, merged=None, gate_fn=None):
    """A job with an acceptance command is checked only for the caller that brings `gate_fn` (check_ended, started by the
    keeper): reading the job list never starts a reviewer (2026-12-22). A task started here whose process is gone and that never reported is `died`, not `started` forever
    (2026-10-28: 5 of 12 ledger tasks said "started" for days; one died in the 10-27 17:10 cutoff). In place; -> the
    ids it marked. A peer task is the peer's to report. A PID another program has now is not this job's (jobpid)."""
    from . import jobpid, slotfill
    out = []
    for t in tasks.values():
        if t.get("status") == "started" and t.get("on") == "here" and t.get("pid"):
            try:
                gone = not jobpid.alive(t, alive)
            except (OSError, ValueError):
                gone = False
            if gone and slotfill._once(("died", t["id"]), dict):      # examined earlier in this keeper round: same words
                t.update(slotfill._once(("died", t["id"]), dict))
                out.append(t["id"])
                continue
            if gone:
                if _waits_for_login(t):
                    continue
                fin = finished_ok(t.get("log"))
                if fin:                                  # P59: exit 0 + "ok": true + a done: line is a finished job
                    if _settle_end(t, fin["status"], fin["note"], fin["pr"] or t.get("pr", ""), "log", gate_fn):
                        out.append(t["id"])
                    continue
                pr = merged_pr(t.get("log"), merged)
                if pr:                                   # P120: its PR merged, the process ended before it reported
                    note = f"PR merged ({pr}); the process ended before its report, closed from the merged PR"
                    if _settle_end(t, "done", note, pr, "merged-pr", gate_fn):
                        out.append(t["id"])
                    continue
                if _checkpoint_done(t):                  # keeper item 4: CHECKPOINT.json status done = done, never "died"
                    note = "CHECKPOINT.json says done; the process ended before its report"
                    if _settle_end(t, "done", note, t.get("pr", ""), "checkpoint", gate_fn):
                        out.append(t["id"])
                    continue
                t["status"] = "died"
                _agent_quota(t)                              # P39: a quota error in its log blocks its agent until reset
                t.setdefault("answer", f"process {t['pid']} ended with no report; its log: {t.get('log') or '-'}")
                slotfill._once(("died", t["id"]), dict).update(status="died", answer=t["answer"])
                out.append(t["id"])
    return out


def _waits_for_login(t):
    """P9 f: a worker that died of a lost login waits for it and resumes (resume_waiting). In place; -> True then."""
    from . import modelauth
    # a job that finished (exit 0, a done: line) did not die of a lost login, whatever its report says
    if not t.get("log") or finished_ok(t["log"]) or not modelauth.log_says_auth(t["log"]):
        return False
    t["status"] = modelauth.WAITING
    t["answer"] = f"process {t['pid']} lost the claude login; resumes from its checkpoint once the " \
                  f"CLI can log in again; log {t['log']}"
    if not t.get("auth_marked"):
        modelauth.mark_failed(f"task {t['id']}: see {t['log']}")
        t["auth_marked"] = True
        _append({"id": t["id"], "status": modelauth.WAITING, "answer": t["answer"], "auth_marked": True})
    return True


def _settle_end(t, status, note, pr, source, gate_fn=None):
    """G15.4: every way settle() closes a job whose process ended (its log, its merged PR, its CHECKPOINT.json) is
    only the worker's claim. A job with an acceptance command is done only when that command passes, as in report().
    2026-12-20: the 0.1.187 publish job wrote "not published" and was settled done from its log; the acceptance job
    was settled done from its checkpoint while its PR 2073 was red. In place on t; appends the ledger line.
    -> True when it closed the job; False when its check waits for the keeper or runs in another process."""
    if status == "done" and t.get("accept"):
        if gate_fn is None:
            t["awaits_check"] = True
            return False
        try:
            with _Judge(t["id"]):
                now_said = ledger().get(t["id"])
                if now_said and now_said.get("status") != "started":     # another check ended between our read and the lock
                    t.update(now_said)
                    return True
                return _close(t, status, note, pr, source, gate_fn)
        except BeingJudged:
            t["awaits_check"] = True
            return False
    return _close(t, status, note, pr, source, gate_fn)

def _close(t, status, note, pr, source, gate_fn):
    extra, v = {}, {}
    if status == "done" and t.get("accept"):
        v = gate_fn(t["id"], t, note) or {}
        if v and v.get("kind") != "pass":
            status, note = "failed", f"verdict {v['kind']}: {v['why']} | worker said: {note}"
        if v:
            extra = {"verdict": v["kind"], "verdict_why": kept_note(v.get("why")),
                     "commit": v.get("commit", ""),
                     "failures": int(t.get("failures") or 0) + (0 if v["kind"] == "pass" else 1)}
    kept, held = stored(t["id"], note, v), {"id": t["id"], "pr": pr or t.get("pr"), **extra}
    _hold_if_sent_back(held)                           # G19.156: this road holds the pull request too
    extra = {**extra, "verdict_head": held.get("verdict_head", "")}
    t.update(status=status, pr=pr, source=source, reported=time.strftime("%Y-%m-%d %H:%M:%S"), **kept, **extra)
    _append({"id": t["id"], "status": status, "branch": t.get("branch", ""), "pr": pr, **kept,
             "source": source, "reported": t["reported"], **extra})
    return True


def _checkpoint_done(t):
    """True when the job's work/CHECKPOINT.json (next to its worktree record) has status done."""
    try:
        from ..autopilot import checkpoint
        from ..core import settings
        if checkpoint.load(settings.state_root() / "state" / "jobs" / t["id"] / "work").get("status") != "done":
            return False
    except Exception:  # noqa: BLE001 - unreadable is not proof
        return False
    return not _worktree_dirty(t.get("worktree"))   # done with uncommitted work is NOT done: died_restart resumes it


def _worktree_dirty(path):
    """True when the job's worktree holds uncommitted work (job 679d1e, 2026-12-16: CHECKPOINT said done while the
    whole fix sat staged and uncommitted). Unknown is treated as dirty, so work is never dropped as finished."""
    import os
    if not path or not os.path.isdir(str(path)):
        return False
    from .. import proc
    try:
        r = proc.run(["git", "-C", str(path), "status", "--porcelain"], capture_output=True, text=True, timeout=30)
    except Exception:  # noqa: BLE001 - cannot tell: keep the work
        return True
    return r.returncode != 0 or bool(r.stdout.strip())


def pr_is_merged(url):
    """True only when GitHub says the PR is MERGED; any doubt (no gh, no network, timeout) is False (fail closed)."""
    try:
        r = proc.run(["gh", "pr", "view", url, "--json", "state", "--jq", ".state"], capture_output=True,
                           text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and r.stdout.strip() == "MERGED"


def budgeted_merged(seconds=20, check=None, clock=None):
    """G18.25 (finding L30): `task status` asked GitHub once per dead job (30 s each) and did not answer in 120 s.
    -> a merged-check that stops asking after `seconds` in total; later PRs read as not merged (fail closed, the
    keeper judges them with no time limit). Looking is not acting: the list answers at once."""
    check, clock = check or pr_is_merged, clock or time.monotonic
    start = clock()

    def one(url):
        return clock() - start < seconds and check(url)
    return one


def merged_pr(log, merged=None, read=None):
    """P120: the newest PR URL in a dead job's log whose PR is merged, else ''. A merged PR is proof the work landed."""
    if not log:
        return ""
    try:
        text = (read or (lambda p: Path(p).read_text(encoding="utf-8", errors="replace")))(log)
    except OSError:
        return ""
    for url in reversed(list(dict.fromkeys(re.findall(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+", text)))):
        if (merged or pr_is_merged)(url):
            return url
    return ""


_NOT_DONE = re.compile(r"\bnot (yet )?(done|finished|complete)|needs? the owner|owner[- ]only|\bblocked\b", re.I)


def finished_ok(log, read=None):
    """P59: the runbook log ends `exit 0` after a result with `"ok": true` -> {status done|blocked, note (the done:
    line), pr (URL in the log or '')}; None when the log has no such proof (then silence alone decides nothing more
    than `died`). A done line that says NOT done / needs the owner is `blocked`."""
    if not log:
        return None
    try:
        text = (read or (lambda p: Path(p).read_text(encoding="utf-8", errors="replace")))(log)
    except OSError:
        return None
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines or lines[-1] != "exit 0" or not re.search(r'"ok":\s*true', "\n".join(lines[-20:])):
        return None
    done = [ln for ln in lines if "exit 0" in ln and "done:" in ln]
    if not done:
        return None
    note = done[-1].split("done:", 1)[1].strip()
    prs = re.findall(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+", text)
    return {"status": "blocked" if _NOT_DONE.search(note) else "done", "note": kept_note(note),
            "pr": prs[-1] if prs else ""}


def _agent_quota(t, read=None):
    """A died task's log tail ends in a quota / limit error: block its coding agent until the reset (choice.note_failure).
    -> the block record or None."""
    if not t.get("log"):
        return None
    try:
        tail = read(t["log"])[-4000:] if read else filecache.tail_text(t["log"], 16000)[-4000:]   # 4000 characters: the last bytes only
    except OSError:
        return None
    last = [ln.strip() for ln in tail.splitlines() if ln.strip()][-1:]
    if last == ["exit 0"]:                       # finished fine: the agent's account works (I-34 proof of life)
        try:
            from . import models
            models.note_agent_success(t.get("agent") or "claude")
        except Exception:                        # noqa: BLE001 - the note is best effort, never fails a status read
            pass
    if last in (["exit 0"], ["exit 75"]):        # finished fine, or a deliberate budget PAUSE (autopilot EXIT_PAUSED = 75):
        return None                              # neither is an agent quota error (2026-11-17 exit 0; 2026-11-23 exit 75)
    from . import choice
    return choice.note_failure(t.get("agent") or "claude", tail)


def resume_waiting(tasks, check=None, launch=None):
    """P9 f: relaunch a `waiting-auth` task from its runbook (the job resumes from its checkpoint) once the claude
    CLI can authenticate. At most ONE per pass: a recovered login is not hit by several token refreshes at once.
    In place and in the ledger; -> the ids relaunched. No model call when the login is still lost."""
    from . import modelauth
    waiting = [t for t in tasks.values() if t.get("status") == modelauth.WAITING and t.get("on") == "here"
               and t.get("runbook")]
    if not waiting:
        return []
    if not (check or modelauth.check)()["ok"]:
        return []
    if launch is None:
        from ..buildh import window
        launch = window.launch
    t = waiting[0]
    from . import joblease
    try:
        joblease.check(job=t["id"], worktree=t.get("worktree") or None)
    except joblease.Held as e:                   # I-59: its earlier runner still holds it; never a second one
        t["answer"] = str(e)[:300]
        return []
    try:
        r = launch(["runbook", "run", str(t["runbook"])])
    except Exception as e:  # noqa: BLE001 - it stays waiting; the next pass tries again
        t["answer"] = f"relaunch after the login came back failed: {e}"[:300]
        return []
    from . import jobpid
    t.update(status="started", pid=r.get("pid"), log=r.get("log"), resumed="auth", born=jobpid.birth(r.get("pid")))
    if r.get("pid") and t.get("worktree") and Path(t["worktree"]).is_dir():
        from . import worktrees
        worktrees.own(t["worktree"], r["pid"], t["id"])      # 38 of 91 kept folders had no such record (2026-12-22)
    if r.get("pid"):
        try:
            joblease.take(t["id"], r.get("pid"), t.get("worktree") or "", t.get("hash") or "", r.get("log") or "",
                          wall=limit_of(t))
        except joblease.Held:
            pass
    _append({"id": t["id"], "status": "started", "pid": r.get("pid"), "log": r.get("log"), "resumed": "auth", "born": t["born"],
             "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    _room(f"task:{t['id']}", f"task resumed after the claude login came back: {t.get('title', '')}")
    return [t["id"]]


def is_live(t, now, alive):
    """May this job still run? A start with no report whose process is gone, or past its budget, is not live."""
    if t.get("status") != "started":
        return t.get("status") in LIVE
    if t.get("on") == "here" and t.get("pid"):
        from . import jobpid
        return jobpid.alive(t, alive) or bool(t.get("checking")) or being_checked(t.get("id"))      # its check repairs it: the place is still taken
    if t.get("on") not in (None, "", "here"):
        # G14.47: a job on another computer is that computer's to report (settle): this one cannot see its process, and
        # silence past its limit is not an end, so no second copy starts. It ends by its report or a person's mark.
        return True
    try:
        age = (now - time.mktime(time.strptime(t["at"], "%Y-%m-%d %H:%M:%S"))) / 60
    except (KeyError, ValueError):
        return False
    return not past_wall(t, age)


def _w(key, **blanks):
    """One word of `fk task status` in the person's language (task_status_words.yaml, G17.50); English where one is missing."""
    import yaml
    from fieldkit.core import uilang
    try:
        d = load_yaml(Path(__file__).with_name("task_status_words.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        d = {}
    return (d.get(uilang.pick(), {}).get(key) or d.get("en", {}).get(key, key)).format(**blanks)


def elapsed_cell(t, now):
    """G14.103: 'ran 12 of 120 min' for a job that is running, so the agent and the reader pace against the limit; 'ran 12 min' when it has none."""
    try:
        age = int((now - time.mktime(time.strptime(t["at"], "%Y-%m-%d %H:%M:%S"))) / 60)
    except (KeyError, ValueError, TypeError):
        return ""
    wall = limit_of(t)
    return _w("ran_of", age=max(age, 0), wall=wall) if wall else _w("ran", age=max(age, 0))


def twin_row_lines(live):
    """G19.161: one line for each plan row that two running jobs both name: they build the same work twice."""
    by = {}
    for t in live:
        if t.get("status") == "started":
            for r in dict.fromkeys([t.get("plan") or "", *(t.get("rows") or ())]):
                if r:
                    by.setdefault(r, []).append(t["id"])
    return [f"TWO JOBS ON ROW {r}: {', '.join(ids)}; stop one with `fieldkit task stop JOB`" for r, ids in by.items() if len(ids) > 1]


def lines(tasks, everything=True, roots=None, now=None, alive=None):
    """One entry per job: live ones on top, each group newest first, with the plain title and the PART OF line.
    `everything=False` keeps only the newest ENDED_SHOWN ended jobs and says how many are not shown."""
    roots = roots or [jobcard.REPO]
    newest = sorted(tasks.values(), key=lambda t: (t.get("at") or "", t["id"]), reverse=True)
    now = time.time() if now is None else now
    live = [t for t in newest if is_live(t, now, alive)]
    ended = [t for t in newest if t not in live]
    hidden = 0 if everything else max(0, len(ended) - ENDED_SHOWN)
    L = []
    for t in live + ended[:len(ended) - hidden]:
        title = jobcard.clean(t.get("title"))[:jobcard.TITLE_MAX] or _w("no_title")
        part = t.get("part_of") or jobcard.part_of(title, t.get("plan"), "", roots)
        status = _w("awaits_check") if t.get("awaits_check") else _w("no_report") if t.get("status") == "started" and t not in live else t.get("status", "?")
        L.append(f"{t['id']}  {status:<11} {t.get('on', '?'):<10} {title}"
                 + (elapsed_cell(t, now) if t in live and t.get("status") == "started" else "")
                 + (_w("branch", name=t["branch"]) if t.get("branch") else "") + (f"  PR {t['pr']}" if t.get("pr") else "")
                 + (f"  ({t['answer'][:120]})" if t.get("status") in ("not-started", "died", "waiting-auth") else "")
                 + (f"  {owner_cell(t)[2:]}" if "owner_actions" in t else "")
                 + "\n    " + _w("part_of", part=part))
    if hidden:
        L.append(_w("hidden", n=hidden))
    L += twin_row_lines(live)
    return L or [_w("none")]
