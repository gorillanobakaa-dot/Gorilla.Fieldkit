# Version: 1.0.0 · updated 26-12-10
"""The Zero anchor: what the coordinator must never forget, on disk, put back into its context. Deterministic.

    fieldkit zero anchor show [--all]               the anchor as it is now (written first); --all: every job line
    fieldkit zero anchor show --shown               the text the hook shows, and its size; exit 3 over the limit
    fieldkit zero anchor add plan|order|decision|succession TEXT
    fieldkit zero anchor drop plan|order|decision|succession N      N as `show` numbers it
    fieldkit zero anchor job SESSION [--brief T] [--branch B] [--pr P] [--state S]      add or update one job
    fieldkit zero anchor check [--sitrep FILE|-]    every open job named in Zero's sitrep? exit 3 when one is missing
                                                    (default: the sitrep Zero last checked in with)
    python -m fieldkit.zero.anchor --hook           Claude Code PreCompact / SessionStart hook (stdin: the hook call)

WHY (owner, 2026-12-10): "0 should have a permanence ... Rotating a 0 ... it's not a very good idea". Zero is never
rotated (fieldkit/tokens/rotate.py); it compacts. A summary drops detail, so the master plan, the open jobs, the
standing orders, the decisions the owner still owes and the succession order live in files and come back after it.

FILES, under state/zero/ (git-ignored, never published): ledger.json (what Zero records) and ANCHOR.md (written from
the ledger, the net's open orders, the net's seat and the owner inbox; no clock in it, so the same facts give the same
bytes). FIELDKIT_ZERO_DIR overrides the folder. No network.
"""
import argparse
import hashlib
import re
import json
import os
import sys
import time
from functools import partial
from pathlib import Path

from ..core.settings import ROOT, state_root
from ..tokens import rotate_stop
from ..core import heldfile

KINDS = ("plan", "order", "decision", "succession")
CLOSED = ("done", "merged", "closed", "cancelled", "released", "dropped")
LIMIT = 9500                    # Claude Code cuts a longer SessionStart context down to a preview
AGAIN_S = 30 * 60               # agents that give no compaction signal get the anchor back at this interval
FINDINGS = 3
DEFAULT_PLAN = "docs/P53-ACTION-PLAN.md"


def folder():
    return Path(os.environ.get("FIELDKIT_ZERO_DIR") or (state_root(ROOT) / "state" / "zero"))


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    heldfile.replace_quiet(tmp, path)


LOCK_WAIT_S = 10          # how long a verb waits for the ledger lock (FIELDKIT_ANCHOR_LOCK_S)
BUDGET_S = 30             # the whole process (FIELDKIT_ANCHOR_BUDGET_S): 28 anchors hung for up to 30 hours on 2026-12-11


def _env_s(name, default):
    try:
        return max(0.05, float(os.environ.get(name) or default))
    except ValueError:
        return float(default)


def _born(pid):
    """-> the start time of a live process, or None."""
    import psutil
    try:
        p = psutil.Process(int(pid))
        return None if p.status() == psutil.STATUS_ZOMBIE else p.create_time()
    except (psutil.Error, ValueError, OverflowError, TypeError):
        return None


class LockBusy(Exception):
    """The ledger lock is held by a live process for longer than this verb waits."""


class Lock:
    """One writer of ledger.json at a time. The file names its holder (pid, start time); a holder whose process is gone,
    or whose pid was reused by another process, is proof of a stale lock and is taken over at once. A live holder is
    waited for `wait` seconds, then LockBusy says who it is."""

    def __init__(self, wait=None):
        self.wait = _env_s("FIELDKIT_ANCHOR_LOCK_S", LOCK_WAIT_S) if wait is None else wait
        self.path = folder() / "ledger.lock"

    def _holder(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            return {}                                         # being written this instant

    def _stale(self, h):
        if not h or not h.get("pid"):
            try:
                return time.time() - self.path.stat().st_mtime > 5     # an unreadable lock: only its age counts
            except OSError:
                return False
        born = _born(h["pid"])
        return born is None or (h.get("born") is not None and abs(born - h["born"]) > 2)

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        end = time.monotonic() + self.wait
        while True:
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                try:
                    os.write(fd, json.dumps({"pid": os.getpid(), "born": _born(os.getpid()), "at": time.time()}).encode())
                finally:
                    os.close(fd)
                return self
            except (FileExistsError, PermissionError):        # Windows: a lock file another thread is deleting this instant answers PermissionError, not FileExists
                h = self._holder()
                if h is not None and self._stale(h):
                    try:
                        self.path.unlink()                    # taken over: its owner's process is gone
                    except OSError:
                        pass
                    continue
                if time.monotonic() >= end:
                    who = f"process {h['pid']} (running for {int(time.time() - h.get('at', time.time()))} s)" if h and h.get("pid") else "another process"
                    raise LockBusy(f"zero anchor: the ledger lock is held by {who}; gave up after {self.wait:g} s. "
                                   f"Try again, or stop that process through its own session")
                time.sleep(0.05)

    def __exit__(self, *a):
        try:
            h = self._holder()
            if h == {}:                                       # Windows: our own read met a sharing violation; the file is ours, look again
                for _ in range(50):
                    time.sleep(0.02)
                    h = self._holder()
                    if h != {}:
                        break
            if h == {} or (h and h.get("pid") == os.getpid()):    # still unreadable: we hold it, so release it rather than starve every start
                for _ in range(100):                          # Windows: a thread reading the file this instant blocks the delete (PermissionError); a lock left behind would stay "live" (same PID) forever
                    try:
                        self.path.unlink()
                        break
                    except FileNotFoundError:
                        break
                    except PermissionError:
                        time.sleep(0.02)
        except OSError:
            pass


def _budget(seconds, hook=False):
    """The whole process has a wall clock: when it runs out the process ends at once (exit 1 with one plain line; a hook
    exits 0, it never stops a session)."""
    import threading

    def end():
        if not hook:
            sys.stderr.write(f"zero anchor: gave up after {seconds:g} s (something it reads did not answer); try again" + chr(10))
            sys.stderr.flush()
        os._exit(0 if hook else 1)
    t = threading.Timer(seconds, end)
    t.daemon = True
    t.start()
    return t


def load():
    """-> the ledger. A damaged file raises: an anchor written from nothing would erase the orders."""
    try:
        data = json.loads((folder() / "ledger.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    return {**{k: [] for k in KINDS}, "job": {}, **data}


def save(data):
    _write(folder() / "ledger.json", json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True) + "\n")


def net_facts():
    """-> {"seat", "2ic", "epoch", "orders": [(station, objective, state)], "sitrep"} from the agent net."""
    from . import command, net as zero_net
    n = zero_net.load_net()
    seat = zero_net.zero_of(n)
    rec = zero_net.load_stations()["stations"].get(seat) or {}
    return {"seat": seat, "2ic": (n.get("2ic") or {}).get("station"), "epoch": n.get("epoch"), "sitrep": rec.get("sitrep"),
            "orders": [(r["station"], r["order"].get("objective", ""), r["state"]) for r in command.orders() if r["open"]]}


def inbox_titles():
    from ..autopilot import inbox
    return [str(i.get("title") or "") for i in inbox.items("open")]


def _try(fn, empty):
    try:
        return fn(), ""
    except Exception as e:  # noqa: BLE001 - one unreadable source is said in the anchor, never hidden or fatal
        return empty, f"NOT READ: {type(e).__name__}"


def jobs(data, net):
    """-> {session: job}: the recorded ledger plus every open order of the net that it does not hold yet."""
    out = {k: dict(v) for k, v in data["job"].items()}
    for station, objective, state in net.get("orders") or []:
        out.setdefault(station, {"brief": objective, "state": f"ordered ({state})"})
    return out


ENDED = ("done", "failed", "cancelled", "merged", "stopped")   # a task that ended; "blocked" still waits on Zero
SHOWN = 30                                                    # job lines in the anchor; the rest is counted


TASK_ID = re.compile(r"T-\d{8}-\d{6}-[0-9a-f]+")


def task_id(key):
    """The task id a job key starts with (a key may be a whole pasted line), or ''."""
    m = TASK_ID.match(str(key))
    return m.group(0) if m else ""


def task_status():
    """-> {task id: {status, verdict, failures, pr}} from every task ledger file (the old one too), line by line;
    a later line changes only the fields it holds."""
    from ..lifecycle import tasks
    out = {}
    for f in tasks.ledger_files():
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    try:
                        r = json.loads(line)
                        out.setdefault(r["id"], {}).update({k: r[k] for k in ("status", "verdict", "failures", "pr") if r.get(k)})
                    except (ValueError, KeyError, AttributeError, TypeError):
                        continue
        except OSError:
            continue
    return out


def _waits(tid, status):
    """True while an ended task still waits on Zero: its newest verdict sends it back and no other task finished that PR."""
    from ..lifecycle import tasks
    t = status[tid]
    if not tasks.stands_sent_back(t):
        return False
    return not (t.get("pr") and any(o.get("pr") == t["pr"] and i != tid and o.get("status") == "done"
                                    and task_id(i)[2:17] > task_id(tid)[2:17] and not tasks.stands_sent_back(o)
                                    for i, o in status.items()))


def open_jobs(all_jobs, status=None):
    """The jobs not closed. A task that ended (proof of the end, never age) is left out unless it still waits on Zero."""
    status = task_status() if status is None else status

    def living(k, v):
        tid = task_id(k)
        if str(v.get("state") or "").split(" ")[0].rstrip(":;,.").lower() in CLOSED:
            return False
        return not (tid in status and status[tid].get("status") in ENDED and not _waits(tid, status))
    return {k: v for k, v in all_jobs.items() if living(k, v)}


def job_time(key, job):
    """Sort key: the date in a task id, else the time `anchor job` recorded, else '' (undated, after the dated)."""
    return task_id(key)[2:17] if task_id(key) else str(job.get("at") or "")


SHOW_ALL = "`fieldkit zero anchor show --all`"
# The shown text: each section's share of LIMIT in percent. The standing orders have none: they get all that is left.
SHARE = {"plan": 10, "job": 15, "decision": 8, "inbox": 6, "succession": 6}
READABLE = 40                   # a shown text is never cut shorter than this; items are left out and counted instead
KEY_CUT = 80                    # a job key may be a whole pasted line


def _cut(text, width):
    return text if not width or len(text) <= width else text[:width - 3] + "..."


def _item(prefix, text, width=0):
    """One line; with a `width`, the text's first sentence cut to it."""
    if not width:
        return prefix + text
    return prefix + _cut(" ".join(re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0].split()), width)


def _numbered(items):
    return [partial(_item, f"{i}. ", str(t)) for i, t in enumerate(items, 1)]


def _job_line(s, j, width=0):
    """One job; with a `width`, each field cut to it and a pull request address as REPO#N."""
    brief, branch, pr, state = (str(j.get(f) or "-") for f in ("brief", "branch", "pr", "state"))
    if width:
        pr = re.sub(r"^https://github\.com/[^/]+/([^/]+)/pull/(\d+)$", r"\1#\2", pr)
    return " | ".join([f"- {_cut(s, width and KEY_CUT)}", *(_cut(t, width) for t in (brief, branch, pr, state))])


def _count_line(shortened, left, what=""):
    return [f"- {shortened} shortened, {left}{what} left out: {SHOW_ALL}"] if shortened or left else []


def _size(lines):
    return sum(len(x) + 1 for x in lines)


def _widest(rows, room):
    """The widest cut, from READABLE up, at which the lines of every row fit in `room` characters together."""
    low, high = READABLE, LIMIT
    while low < high:
        mid = (low + high + 1) // 2
        low, high = (mid, high) if _size(r(mid) for r in rows) <= room else (low, mid - 1)
    return low


def _kept_end(pairs, room, newest_last):
    """The (line, whole line) pairs of the kept end (the newest) that fit in `room` characters, in their own order."""
    kept = []
    for line, was in reversed(pairs) if newest_last else pairs:
        room -= len(line) + 1
        if room < 0:
            break
        kept.append((line, was))
    if newest_last:
        kept.reverse()
    return kept


def _fit(rows, room, newest_last=True, left=0, what=""):
    """The lines of `rows` (each a function of a width, 0 = whole) in at most `room` characters, the count line included.
    Whole when they fit; else the widest cut at which every row keeps its line; else, at READABLE, the rows of the kept
    end (the newest), the rest counted. `left`: rows the caller already left out."""
    whole = [r(0) for r in rows]
    if _size(whole + _count_line(0, left, what)) <= room:
        return whole + _count_line(0, left, what)
    room -= _size(_count_line(len(rows), len(rows) + left, what))
    low = _widest(rows, room)
    kept = _kept_end([(r(low), w) for r, w in zip(rows, whole)], room, newest_last)
    return [line for line, _ in kept] + _count_line(sum(line != was for line, was in kept), left + len(rows) - len(kept), what)


def _living(all_jobs, status):
    """-> (the open jobs, the keys with a task record newest first, the keys whose task has no record)."""
    rows = open_jobs(all_jobs, status)
    unknown = sorted(k for k in rows if task_id(k) and task_id(k) not in status)
    order = sorted((k for k in rows if k not in unknown), key=lambda k: (job_time(k, rows[k]), k), reverse=True)
    return rows, order, unknown


def job_lines(all_jobs, every=False, status=None, room=0):
    """The job lines: living jobs newest first (task ids carry their date), the older ones counted. With a `room`, all
    of it in that many characters."""
    status = task_status() if status is None else status
    rows, order, unknown = _living(all_jobs, status)
    left = 0 if every else max(0, len(order) - SHOWN)
    lines = [partial(_job_line, k, rows[k]) for k in order[:len(order) - left]]
    names = f": {', '.join(unknown)}" if every else f" ({SHOW_ALL} names them)"
    tail = [f"- UNKNOWN: no task record: {len(unknown)} job(s){names}"] if unknown else []
    what = " older job(s)"
    out = (_fit(lines, room - _size(tail), newest_last=False, left=left, what=what) if room
           else [r(0) for r in lines] + _count_line(0, left, what))
    return (out or ["none"]) + tail


def _part(limit, name, rows, newest_last=True):
    """One section's lines: inside its SHARE of the limit, or whole when no limit is asked."""
    return _fit(rows, LIMIT * SHARE[name] // 100, newest_last) if limit else [r(0) for r in rows]


def _before(data, net, every, status, limit):
    """What stands above the standing orders: the plans and the open jobs."""
    part = partial(_part, limit)
    plans = data["plan"] or ([str(Path(ROOT) / DEFAULT_PLAN)] if (Path(ROOT) / DEFAULT_PLAN).is_file() else [])
    return ["# Zero anchor", "",
            "Facts the Zero session keeps across every compaction. Change them with `fieldkit zero anchor`.", "",
            "## Master plan", *(part("plan", _numbered(plans)) or ["none recorded"]), "",
            "## Open jobs (session | brief | branch | PR | state)",
            *job_lines(jobs(data, net), every, status, LIMIT * SHARE["job"] // 100 if limit else 0), "",
            "## Owner's standing orders"]


def _after(data, net, inbox, limit):
    """What stands below the standing orders: the pending decisions, the inbox and who takes the seat."""
    part = partial(_part, limit)

    def cut(value, empty):
        return _cut(str(value or empty), limit and KEY_CUT)

    return ["", "## Pending owner decisions", *(part("decision", _numbered(data["decision"])) or ["none recorded"]),
            *part("inbox", [partial(_item, "- inbox: ", t) for t in inbox]), "",
            "## Succession order",
            f"Seat: {cut(net.get('seat'), 'none')} (epoch {net.get('epoch') or '-'}); 2IC: {cut(net.get('2ic'), 'none named')}",
            *(part("succession", _numbered(data["succession"]), newest_last=False) or ["no further order recorded"])]


def render(data, net, inbox, notes=(), every=False, status=None, limit=0):
    """The anchor's text: whole, or with a `limit` in at most that many characters (each section in its SHARE, the
    standing orders in all the rest)."""
    before = _before(data, net, every, status, limit)
    after = _after(data, net, inbox, limit)
    if notes:
        after += ["", *notes]
    orders = _numbered(data["order"])
    orders = _fit(orders, limit - _size(before + after)) if limit else [r(0) for r in orders]
    return "\n".join(before + (orders or ["none recorded"]) + after) + "\n"


def _facts():
    """-> what render() is made from: the ledger, the net, the inbox titles, and a note for each one not read."""
    data = load()
    net, e1 = _try(net_facts, {})
    inbox, e2 = _try(inbox_titles, [])
    return data, net, inbox, [f"{what} {e}" for what, e in (("agent net", e1), ("owner inbox", e2)) if e]


def write(every=False):
    """Rewrite ANCHOR.md from the facts. -> its text."""
    text = render(*_facts(), every=every)
    _write(folder() / "ANCHOR.md", text)
    return text


def after_action(env=None):
    """After a `fieldkit zero` verb: rewrite the anchor when the seat holder ran it. Never raises."""
    try:
        from ..tokens import rotate
        me = rotate.caller(env)
        if me and rotate_stop.permanent_zero(me[1]):
            write()
    except Exception:  # noqa: BLE001 - the verb already ran; the next hook writes the anchor
        pass


def injection(text=None):
    """The anchor as it goes into a context: whole, or in at most LIMIT characters with what is left out counted.
    `text` is what write() just returned: a caller that wrote it does not make write() read the net and inbox again."""
    path = folder() / "ANCHOR.md"
    text = write() if text is None else text
    if len(text) <= LIMIT:
        return text
    head = f"The anchor is longer than a context line allows. The whole of it is in {path}.\n"
    return head + render(*_facts(), limit=LIMIT - len(head))


def _seen(sid):
    return folder() / "seen" / f"{sid}.json"


def _read_seen(sid):
    try:
        return json.loads(_seen(sid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _compactions(transcript):
    from ..tokens import rotate, session_cost as sc
    return rotate.measure(sc.ClaudeCode(), Path(transcript))["compactions"]


SEAT_NAME = "Zero.Control.Session"


def seat_title():
    """The title the owner's sidebar shows for the seat: '[TAG] Zero.Control.Session'. Never raises."""
    try:
        from ..peers import machine
        return f"{machine.name(save=False)['tag']} {SEAT_NAME}"
    except Exception:  # noqa: BLE001 - no tag known: the name alone is still checked
        return SEAT_NAME


def title_ok(title):
    """True when a title still names the seat (P107: the title became '7' and Zero vanished from the sidebar)."""
    return SEAT_NAME.lower() in str(title or "").lower()


def holds_seat(sid, net=None):
    """False only when the net names ANOTHER session as Zero. rules/permanent_zero.json also lists a session that is
    merely never rotated; on 2026-12-22 such a session was told at every prompt to take the seat's title while the
    net named the real Zero: two sessions with one title would have hidden Zero from the owner. No net, a closed
    net or an unreadable one names nobody else: True."""
    try:
        from . import net as zero_net
        seat = zero_net.zero_of(zero_net.load_net() if net is None else net)
    except Exception:  # noqa: BLE001 - a hook never stops the session
        return True
    name = str(seat or "").split(":", 1)[-1].split("@", 1)[0]
    return not name or name == "?" or str(sid or "").startswith(name)


def title_guard(call):
    """-> a notice telling the seat holder to restore its title, or "" when it is right, empty or unreadable.
    Runs every turn; it only speaks, it never edits the transcript."""
    try:
        from ..tokens import rotate
        title = rotate._title_from_transcript(call.get("transcript_path"))
    except Exception:  # noqa: BLE001 - a hook never stops the session
        return ""
    if not title or title_ok(title):
        return ""
    return (f"SEAT TITLE LOST: this session is Zero but its title is {title!r}, so the owner cannot find it. "
            f"Rename it now to exactly {seat_title()!r}; do not start another session to replace it.")


REPEAT_WORDS = re.compile(r"\b(again|same mistake|over and over|repeat(ed|s)?)\b", re.I)


def repeat_notice(call):
    """-> a reminder to record the mistake when the owner's prompt says it happened again (G15.4), else ""."""
    if REPEAT_WORDS.search(str((call or {}).get("prompt") or "")):
        return ("REPEATED MISTAKE? The owner's message says it happened again: run `fk mistake ID` in this turn "
                "(fieldkit lessons mistake ID), then fill every barrier.")
    return ""


def on_zero_event(sid, call, event, now=None):
    """Seat title guard first, then the repeat reminder, then the anchor (see _anchor_event)."""
    notice = title_guard(call) if event == "UserPromptSubmit" and holds_seat(sid) else ""
    repeats = ""
    if event == "UserPromptSubmit":                    # G15.46: the repeat count of conduct slips, quiet at the target 0
        try:
            from ..method import lessons
            repeats = lessons.conduct_notice()
        except Exception:  # noqa: BLE001 - a hook never stops the session
            repeats = ""
    again = repeat_notice(call) if event == "UserPromptSubmit" else ""
    text = _anchor_event(sid, call, event, now)
    return "\n\n".join(t for t in (notice, again, repeats, text) if t)


def _anchor_event(sid, call, event, now=None):
    """The room hook's call for the seat holder (Claude Code): rewrite the anchor; -> its text after a start or a new
    compaction, else "". This also covers a computer whose PreCompact / SessionStart hooks are not wired yet."""
    now = time.time() if now is None else now
    written = write()
    if event not in ("UserPromptSubmit", "SessionStart"):
        return ""
    seen = _read_seen(sid)
    count, _ = _try(lambda: _compactions(call.get("transcript_path")), 0)
    if seen and seen.get("compactions") == count and not (event == "SessionStart" and now - seen.get("at", 0) > 30):
        return ""
    _write(_seen(sid), json.dumps({"compactions": count, "at": now}))
    return injection(written)


def inject_for(sid, agent, event, now=None):
    """Codex, Gemini CLI, Antigravity (fieldkit/zero/hooks.py): the anchor at a session start, and at a prompt when it
    changed or AGAIN_S passed (these agents do not say when they compact). "" for every other session."""
    if event not in ("SessionStart", "UserPromptSubmit", "BeforeAgent", "PreInvocation"):
        return ""
    if not rotate_stop.permanent_zero(sid):
        return ""
    now = time.time() if now is None else now
    text = injection()
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    seen = _read_seen(sid)
    if event != "SessionStart" and seen.get("digest") == digest and now - seen.get("at", 0) < AGAIN_S:
        return ""
    _write(_seen(sid), json.dumps({"digest": digest, "at": now}))
    return text


def hook(stdin=None):
    """Claude Code PreCompact (plain text = instructions to the summarizer) and SessionStart (additionalContext).
    Silent for every session that does not hold the seat. Never blocks a compaction."""
    try:
        call = json.loads((stdin or sys.stdin).read() or "{}")
        tp = call.get("transcript_path")
        sid = Path(tp).stem if tp else str(call.get("session_id") or "")
        if not rotate_stop.permanent_zero(sid):
            return 0
        event = call.get("hook_event_name")
        if event == "PreCompact":
            sys.stdout.write("This session is Zero. The summary keeps every entry of this anchor word for word:\n\n"
                             + write())
        elif event == "SessionStart":
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": injection()}}))
    except Exception:  # noqa: BLE001 - a hook never stops the session
        pass
    return 0


def _pr_marks(pr):
    number = str(pr).rstrip("/").rsplit("/", 1)[-1].lstrip("#")
    return [f"#{number}", f"/pull/{number}", f"PR {number}"] if number.isdigit() else [str(pr)]


def missing_from(sitrep, rows):
    """-> the sessions of `rows` that the sitrep names by neither session, branch nor PR."""
    import re
    text = str(sitrep or "").casefold()

    def named(mark):
        mark = str(mark or "").casefold()
        return bool(mark) and re.search(r"(?<![\w-])" + re.escape(mark) + r"(?![\w-])", text) is not None

    out = []
    for session, job in sorted(rows.items()):
        marks = [session, job.get("branch"), *(_pr_marks(job["pr"]) if job.get("pr") else [])]
        if not any(named(m) for m in marks):
            out.append(session)
    return out


def check(sitrep=None):
    """-> {"open", "missing"}. sitrep None: the one Zero last checked in with over the net."""
    net, error = _try(net_facts, {})
    if sitrep is None:
        sitrep = net.get("sitrep")
        sitrep = "\n".join(str(v) for v in sitrep.values() if v) if isinstance(sitrep, dict) else sitrep
    rows = open_jobs(jobs(load(), net))
    return {"open": len(rows), "missing": missing_from(sitrep, rows), "net": error}


def main(argv=None, prog="fieldkit zero anchor"):
    argv = sys.argv[1:] if argv is None else list(argv)
    timer = _budget(_env_s("FIELDKIT_ANCHOR_BUDGET_S", BUDGET_S), hook=argv[:1] == ["--hook"])
    try:
        return _main(argv, prog)
    except LockBusy as e:
        print(str(e), file=sys.stderr)
        return 1
    finally:
        timer.cancel()


def _check_verb(sitrep, as_json):
    """`check`: is every open job named in the sitrep? exit 3 when one is missing."""
    text = None
    if sitrep:
        text = sys.stdin.read() if sitrep == "-" else Path(sitrep).read_text(encoding="utf-8")
    r = check(text)
    if as_json:
        print(json.dumps(r))
    else:
        for s in r["missing"]:
            print(f"MISSING from the sitrep: {s}")
        print(f"ZERO ANCHOR CHECK: {r['open']} open job(s), {len(r['missing'])} missing" +
              (f" ({r['net']})" if r["net"] else ""))
        if r["missing"]:
            print("NEXT: name each missing job in the sitrep, or close it: fieldkit zero anchor job S --state done")
    return FINDINGS if r["missing"] else 0


def _shown_verb(as_json):
    """`show --shown`: the text the hook shows and its size; exit 3 over the limit."""
    text = injection()
    print(json.dumps({"size": len(text), "limit": LIMIT, "text": text}) if as_json else
          f"{text}\nSHOWN: {len(text)} of at most {LIMIT} characters")
    return FINDINGS if len(text) > LIMIT else 0


def _main(argv, prog):
    if argv[:1] == ["--hook"]:
        return hook()
    ap = argparse.ArgumentParser(prog=prog, description="What Zero must never forget, kept on disk.",
                                 epilog="check [--sitrep FILE|-]: every open job named in the sitrep? exit 3 if not")
    sub = ap.add_subparsers(dest="verb")
    p = sub.add_parser("show", help="write the anchor and print it").add_mutually_exclusive_group()
    p.add_argument("--all", action="store_true", help="every job line")
    p.add_argument("--shown", action="store_true", help="the text the hook shows, and its size; exit 3 over the limit")
    for verb in ("add", "drop"):
        p = sub.add_parser(verb, help=f"{verb} a plan, standing order, pending decision or successor")
        p.add_argument("kind", choices=KINDS)
        p.add_argument("value", type=str if verb == "add" else int)
    p = sub.add_parser("job", help="add or update one job of the ledger")
    p.add_argument("session")
    for f in ("brief", "branch", "pr", "state"):
        p.add_argument(f"--{f}")
    p = sub.add_parser("check", help="every open job named in Zero's sitrep? exit 3 when one is missing")
    p.add_argument("--sitrep", help="a file, or - for standard input")
    for p in (ap, *sub.choices.values()):
        p.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    as_json = getattr(a, "json", False)
    if a.verb == "check":
        return _check_verb(a.sitrep, as_json)
    if getattr(a, "shown", False):
        return _shown_verb(as_json)
    import contextlib
    from ..method import undo
    # a person's change is journaled; the hooks that call this on every turn (and `show`) never are
    rec = (undo.record("setting", [folder() / "ledger.json", folder() / "ANCHOR.md"], what="of Zero's anchor")
           if a.verb in ("add", "drop", "job") and sys.stdin.isatty() else contextlib.nullcontext())
    with rec:
        if a.verb in ("add", "drop", "job"):
            with Lock():
                data = load()
                if a.verb == "add":
                    if a.value not in data[a.kind]:
                        data[a.kind].append(a.value)
                elif a.verb == "drop":
                    if not 1 <= a.value <= len(data[a.kind]):
                        print(f"no {a.kind} number {a.value}", file=sys.stderr)
                        return 2
                    data[a.kind].pop(a.value - 1)
                else:
                    job = data["job"].setdefault(a.session, {"state": "open"})
                    job["at"] = time.strftime("%Y%m%d-%H%M%S")
                    job.update({f: getattr(a, f) for f in ("brief", "branch", "pr", "state") if getattr(a, f) is not None})
                save(data)
        text = write(every=bool(getattr(a, "all", False)))
    print(json.dumps({"anchor": str(folder() / "ANCHOR.md"), "text": text}) if as_json else text.rstrip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
