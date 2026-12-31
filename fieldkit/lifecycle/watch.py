# Version: 1.0.0 · updated 26-10-30
"""NO PASSIVE WAITING (plan Z1): find the started task that nobody is looking at.

    fieldkit task watch [ID[,ID...]] [--once] [--act] [--stalled MIN] [--hours H] [--json]
                                                with ids: only those tasks (B4, 2026-10-31: a watch woke on
                                                old tasks of another Zero instead of the one it watched)
    fieldkit task watch --schedule [--apply|--remove]        every 5 minutes: `task watch --act --scheduled`

One line per task that needs a decision, exit 3 when there is one:

    UNHANDLED  ended blocked or failed (or never started, or died) and no later task of the same brief was started
    STALLED    still running but silent for more than MIN minutes (default 10): no report, no log growth, no note
               from its device, and, for a task here, its process is alive (a dead one is DIED)
    DIED       started here, its process is gone, no report came: the run ended without saying so

Silence is the newest of: the start, the last report, the job log's mtime, the worker's own files, its room lines (the
room log's lines from its worktree), the newest cable note that names the task or comes from its device. "Stalled"
means stalled (I-59, 2026-12-11): a task here whose process is alive and whose newest room line started a command
that still runs (a child process born after that line) is running a long command, not stalled. Liveness of a process here is `settle` (tasks.py), the same call `task status` makes; a
task on a peer cannot be proven dead from here, only silent.

--act: pings the peer of a silent peer task (a status request over the cable, one per STALLED task per 30 minutes),
and for UNHANDLED and DIED adds an owner-inbox line that names the exact next command (the inbox keeps one open
item per title). Every finding is also written to state/lifecycle/task-watch.json; Zero's hook reads that file
(zero/net.py) so an idle Zero is told at its next prompt, and a room line makes every session see it.

Evidence (2026-10-29 23:17 to 00:04): a VAIO job ended `blocked` at 23:2x; Zero sat idle for about 45 minutes because
nothing woke it and no one polled. Zero tokens: plain code, no model.
"""
import functools
import json
import os
import re
import time
from pathlib import Path

from ..core import stamp
from . import tasks

STALLED_MIN = 10
HOURS = 24                              # an ended task older than this is history, not a finding
PING_EVERY_S = 1800
ENDED = ("blocked", "failed", "not-started", "died")
#: a task a Zero (or the owner) closed by hand with `fieldkit task report ID --status failed --note "closed by ..."`
#: is handled: it is history, not a finding (B4: "closed by Zero 13" tasks kept waking every later Zero)
CLOSED = re.compile(r"\bclosed\b", re.I)


@functools.lru_cache(maxsize=20000)          # a ledger of thousands asks for the same stamps over and over
def _t(s):
    try:
        return stamp.seconds(s)
    except (TypeError, ValueError):
        return 0.0


def _mtime(path):
    try:
        return os.stat(path).st_mtime
    except (OSError, TypeError, ValueError):
        return 0.0


def restart_cmd(t):
    """The command that starts the task again: its brief, or for a no-AI run the line to rerun from `task status`."""
    if not t.get("brief"):
        return f"fieldkit task status   # {t['id']} was a no-AI run ({t.get('how') or '?'}): read why, then rerun its line"
    return f"fieldkit task start {t['brief']} --again" + (f" --on {t['on']}" if t.get("on") not in (None, "here") else "")


#: the keeper's wake jobs all carry one shared plan id: a plan match would hide every one behind the next
WAKE = re.compile(r"Decide what only a model can", re.I)


def plan_id(t):
    """The plan row a job worked for: its `plan`, else the id that leads its `part_of` line; "" when it names none."""
    return str(t.get("plan") or "").strip() or str(t.get("part_of") or "").split(":", 1)[0].strip()


WAKE_PR = re.compile(r"Decide what only a model can:\s*[a-z-]+:(\d+):([0-9a-f]{6,40})", re.I)


def _wake_pr(t):
    """-> (pull request, head) a wake job's title names, or None."""
    m = WAKE_PR.match(str(t.get("title") or ""))
    return (m.group(1), m.group(2)) if m else None


def _wake_followed(t, led):
    """True when a later wake job names the same pull request on a NEW head."""
    wk = _wake_pr(t)
    if not wk:
        return False
    for o in led.values():
        ow = _wake_pr(o)
        if o["id"] != t["id"] and ow and ow[0] == wk[0] and ow[1] != wk[1] and _t(o.get("at")) >= _t(t.get("at")):
            return True
    return False


def _same_work(o, t, pid):
    """True when job `o` is the same brief, the same title, or (with `pid`) a running or done job of the same plan row."""
    if (o.get("hash") and o.get("hash") == t.get("hash")) or (o.get("title") and o.get("title") == t.get("title")):
        return True
    return bool(pid and o.get("status") in ("started", "done") and plan_id(o) == pid)


def _not_before(o, t):
    """True when job `o` was ordered no earlier than `t`. The times are compared as text first (year to second, the
    ledger's one form): it leaves out nearly every job (2026-12-24: 63,000 slower questions in one keeper round)."""
    return str(o.get("at") or "") >= str(t.get("at") or "") and _t(o.get("at")) >= _t(t.get("at"))


def _followed(t, led):
    """True when a later task of the same brief (same hash, else same title) is started or done."""
    if _wake_followed(t, led):
        return True
    pid = "" if WAKE.match(str(t.get("title") or "")) else plan_id(t)
    return any(_not_before(o, t) and o["id"] != t["id"] and o.get("status") not in ENDED and _same_work(o, t, pid)
               for o in led.values())


def rows_worked(t):
    """Every plan row a job was given: the ids in the name of its row brief, else its one plan row. A wake job: none."""
    if WAKE.search(str(t.get("title") or "")):
        return set()
    from .slotfill import _row_ids_of_brief
    return set(_row_ids_of_brief(t.get("brief"))) or ({plan_id(t)} - {""})


def _row_ended(ident):
    """True when the plan row file says the row is finished or was dropped with a reason."""
    from .. import planrows
    try:
        state = planrows.parse(planrows.path_of(ident).read_text(encoding="utf-8"))["state"]
    except (OSError, UnicodeError, planrows.RowError):
        return False
    return bool(re.match(r"(DONE|DROPPED)\b", str(state).strip(), re.I))


PR_NAMED = re.compile(r"\b(?:PR|pull request)\s*#?(\d+)", re.I)


def _pr_gone(t):
    """True when the pull request a repair or wake job names in its title is on no list of open ones read after it ended."""
    m = PR_NAMED.search(str(t.get("title") or ""))
    if not m:
        return False
    from . import nextorder
    seen = nextorder._read(nextorder.home() / "open-prs.json", {})
    after = float(seen.get("at") or 0) > (_t(t.get("reported")) or _t(t.get("at")))
    return after and m.group(1) not in (seen.get("prs") or {})


def _newest_of_rows(led):
    """-> {row: the time its newest job started}, one walk through the jobs (2026-12-30: 52 ended jobs each walked
    through all 2,300, 120,000 looks in every keeper round)."""
    out = {}
    for o in led.values():
        at = _t(o.get("at"))
        for r in rows_worked(o):
            out[r] = max(out.get(r, 0.0), at)
    return out


def handled(t, led, row_ended=None, pr_gone=None, newest=None):
    """G17.112: True when nothing waits on this ended job: the pull request it names is merged or closed, or each of its
    rows is finished or was given to a later job. How that later job ended does not matter: it is judged itself."""
    if (pr_gone or _pr_gone)(t):
        return True
    rows, start = rows_worked(t), _t(t.get("at"))
    if not rows:
        return False
    newest = _newest_of_rows(led) if newest is None else newest
    return all(newest.get(r, 0.0) > start or (row_ended or _row_ended)(r) for r in rows)


def _not_handled(led, since):
    """The jobs the watch looks at: all but the ended ones nothing waits on. One that ended before `since` is history
    for the caller already: its rows are not read."""
    newest = _newest_of_rows(led)
    return [t for t in led.values()
            if t.get("status") not in ENDED or _t(t.get("reported")) < since > _t(t.get("at")) or not handled(t, led, newest=newest)]


def worker_activity(t, home=None):
    """-> the newest sign the worker itself is working (epoch s), not only the runbook log (idea I-08, 2026-11-11: a
    worker committing and editing was flagged silent 120 min because only the runbook log was read): the worktree's own
    git files (HEAD, index, its reflog) and folder, and the newest Claude transcript of that worktree."""
    wt = t.get("worktree")
    if not wt:
        return 0.0
    seen = [_mtime(wt)]
    try:
        gitfile = Path(wt) / ".git"
        gd = Path(gitfile.read_text(encoding="utf-8").split("gitdir:", 1)[1].strip()) if gitfile.is_file() else gitfile
        seen += [_mtime(gd / n) for n in ("HEAD", "index", "logs/HEAD")]
    except (OSError, IndexError, ValueError):
        pass
    try:                                    # the transcript folder is the worktree path with / and . turned into -
        tr = Path(home or Path.home()) / ".claude" / "projects" / re.sub(r"[/.\\]", "-", str(Path(wt).resolve()))
        seen += [_mtime(f) for f in tr.glob("*.jsonl")]
    except (OSError, ValueError, RuntimeError):
        pass
    return max(seen)


ROOM_TAIL_B = 1 << 20                   # the room log's last MiB: a day of lines on a busy machine


def room_last(tail=None):
    """-> {worktree folder name (lower case): epoch s of its newest room line}. One read per watch pass."""
    if tail is None:
        try:
            from ..autopilot import room
            log = room._log()
            with open(log, "rb") as f:
                f.seek(max(0, os.path.getsize(log) - ROOM_TAIL_B))
                tail = f.read().decode("utf-8", "replace").splitlines()
        except (OSError, ImportError):
            return {}
    out = {}
    for ln in tail:
        q = ln.split("\t")
        if len(q) < 4 or "@" not in q[1]:
            continue
        at = _t(q[0])
        folder = q[1].rsplit("@", 1)[1].lower()
        if at > out.get(folder, 0):
            out[folder] = at
    return out


def room_of(t, rooms):
    wt = t.get("worktree")
    return float(rooms.get(Path(wt).name.lower(), 0)) if wt and rooms else 0.0


def command_running(pid, since, children=None):
    """True when a process under `pid` was born at or after `since` (the room line that started the command) and still
    runs: the worker waits on a long command, it is not stalled. Unknown (no psutil, no access): False."""
    if not pid or not since:
        return False
    try:
        if children is None:
            import psutil
            children = [c.create_time() for c in psutil.Process(int(pid)).children(recursive=True)]
        return any(born >= since - 5 for born in children)
    except Exception:  # noqa: BLE001 - not provable: the silence decides
        return False


def committed(t, since, run=None):
    """True when the job's worktree has a commit of its own (not on origin/main) newer than `since`."""
    wt = t.get("worktree")
    if not wt or not os.path.isdir(wt):
        return False
    from fieldkit import proc as fkproc
    try:
        r = (run or fkproc.run)(["git", "-C", str(wt), "log", "-1", "--format=%ct", "origin/main..HEAD"],
                                capture_output=True, text=True, timeout=30)
        return r.returncode == 0 and float(r.stdout.strip() or 0) >= since
    except Exception:  # noqa: BLE001 - not provable: the silence decides, and it never says "failed" for a live job
        return False

def stalled_next(t):
    if t.get("on") == "here" and t.get("pid"):           # settle() already turned a dead process into `died`
        return f"its process (PID {t['pid']}) is alive: leave it; read its log {t.get('log') or '-'}"
    return ("fieldkit peers link inbox; a silent job is not a failed one: report it failed only once its process "
            "is proven gone")

def silence(t, notes=(), rooms=None):
    """-> the newest sign of life (epoch s): start, report, log, the worker's own activity, its room lines, a cable note
    naming the task or from its device."""
    seen = [_t(t.get("at")), _t(t.get("reported")), _mtime(t.get("log")), worker_activity(t), room_of(t, rooms)]
    for n in notes:
        if t["id"] in (n.get("text") or "") or (t.get("on") not in (None, "here") and n.get("from_host") == t.get("on")):
            seen.append(_t(n.get("at")))
    return max(seen)


def closed(t):
    return bool(t.get("closed")) or bool(CLOSED.search(t.get("note") or ""))


def _rooms_asked(led, rooms):
    """Only a running job is asked for its room lines: with no such job the last megabyte of the room is not read."""
    if rooms is not None:
        return rooms
    return room_last() if any(t.get("status") == "started" for t in led.values()) else {}


def findings(led, now=None, stalled_min=STALLED_MIN, hours=HOURS, notes=(), alive=None, read_upto=None, ids=None,
             rooms=None, running=None):
    """-> [{state, id, line, next}]. Pure apart from the files `silence` stats. Marks died tasks in `led` (settle).
    ids: only these tasks (and no note findings)."""
    now = time.time() if now is None else now
    tasks.settle(led, alive)
    if alive is None:                    # a real watch (not a test's fake): a job waiting for the login goes on
        try:
            tasks.resume_waiting(led)
        except Exception:  # noqa: BLE001 - the watch reports; a failed relaunch stays waiting
            pass
    out = []
    rooms = _rooms_asked(led, rooms)
    running = command_running if running is None else running
    for t in _not_handled(led, now - hours * 3600):
        st, tid, title = t.get("status"), t["id"], (t.get("title") or "")[:50]
        if ids and tid not in ids:
            continue
        if st in ENDED and closed(t):
            continue
        if st in ENDED:
            ended = _t(t.get("reported")) or _t(t.get("at"))
            if now - ended > hours * 3600 or _followed(t, led):
                continue
            if st == "died":
                out.append({"state": "DIED", "id": tid, "line": f"DIED {tid} on {t.get('on')}: {title}: process "
                            f"{t.get('pid')} ended with no report and no ok result; log {t.get('log') or '-'}",
                            "next": restart_cmd(t)})
            else:
                why = (t.get("note") or t.get("answer") or "")[:120]
                out.append({"state": "UNHANDLED", "id": tid, "line": f"UNHANDLED {tid} {st} on {t.get('on')}: {title}"
                            f" ({int((now - ended) / 60)} min ago, no follow-up started): {why}",
                            "next": restart_cmd(t)})
        elif st == "started":
            quiet = (now - silence(t, notes, rooms)) / 60
            if quiet > stalled_min and t.get("on") == "here" and t.get("pid") and running(t["pid"], room_of(t, rooms)):
                continue                         # I-59: a long command in the job's own process is not a stall
            if quiet > stalled_min and t.get("on") == "here" and committed(t, now - stalled_min * 60):
                continue
            if quiet > stalled_min:
                out.append({"state": "STALLED", "id": tid, "line": f"STALLED {tid} on {t.get('on')}: {title}: silent "
                            f"{int(quiet)} min (limit {stalled_min})",
                            "next": stalled_next(t)})
    # plan C7 (inbox 204): an idle session never reads a cable note. A [NEEDS YOU] note nobody read within the wait
    # (link_receipt.unread, 10 min) is a finding for Zero, who pokes the addressed session with the app's
    # send_message (Remote Control) instead of waiting for the next hour
    try:
        from ..peers import link_receipt
        late = [] if ids else link_receipt.unread(list(notes), now=now, upto=read_upto)
    except Exception:  # noqa: BLE001 - no receipt files: nothing is judged
        late = []
    for n in late:
        if "[NEEDS YOU]" not in (n.get("text") or "").upper():
            continue
        first = (n.get("text") or "").strip().splitlines()[0][:100] if (n.get("text") or "").strip() else ""
        out.append({"state": "UNREAD", "id": f"note-{n.get('n')}",
                    "line": f"UNREAD note #{n.get('n')} from {n.get('from_host')} ({n['age_minutes']} min, NEEDS YOU): "
                            f"{first}",
                    "next": "Zero: send the addressed session a short message with the app's send_message "
                            f"(Remote Control) saying note #{n.get('n')} waits in `fieldkit peers link inbox`"})
    return out


def _state_file():
    return tasks.state_dir() / "task-watch.json"


def slots_line_safe(now=None):
    """The SLOTS line (slotfill.slots_line); '' when it cannot be read: a hook informs, it never fails."""
    try:
        from . import slotfill
        return slotfill.slots_line(now=now) + machine_words()
    except Exception:  # noqa: BLE001
        return ""


def machine_words():
    """G19.518: every AI session is told what computer it stands on and how far to push it, beside the job places
    (owner 2026-12-28: "the AI should receive the profile of the target computer itself"). One small file read."""
    try:
        from ..core import machine
        from . import routing
        return " | " + machine.line(machine.profile(), routing.load()["parallel"])
    except Exception:  # noqa: BLE001 - a hook informs, it never fails
        return ""


def hook_lines(max_age_s=1800, now=None):
    """The findings of the last `--act` run, for Zero's prompt hook; nothing when they are old or there are none."""
    now = time.time() if now is None else now
    first = [slots_line_safe(now)]                    # G12.3: every turn, one line, even with no finding
    try:
        d = json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [x for x in first if x]
    if now - float(d.get("at") or 0) > max_age_s or not d.get("findings"):
        return [x for x in first if x]
    return [x for x in first if x] + ["TASK WATCH (a started task needs you, do not wait): " + f["line"] + f"  -> {f['next']}"
            for f in d["findings"][:5]]


def _named(found, unsaid):
    """G19.524: the findings the room line names: not the ids the keeper leaves out."""
    return [f for f in found if f["id"] not in unsaid]


def act(found, ping=None, inbox_add=None, led=None, now=None, room=None, unsaid=()):
    """Write the state file, the room line, the owner-inbox lines (UNHANDLED, DIED) and ping silent peers.
    unsaid: ids the room line leaves out (G19.524: a kind a job ends is not named to Zero).
    -> the list of what was done, one line each."""
    now = time.time() if now is None else now
    done = []
    if ping is None:
        def ping(dev, tid):
            from ..peers import link
            return link.call({"verb": "message", "text": f"fieldkit-task {tid}: status? reply with one line: "
                              "running, blocked or done"}, timeout=15, device=dev)
    if inbox_add is None:
        from ..autopilot.inbox import add as inbox_add
    room = room or tasks._room
    sf = _state_file()
    try:
        prev = json.loads(sf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prev = {}
    pinged = dict(prev.get("pinged") or {})
    filed = set(prev.get("key") or ())                   # G17.53: the keeper calls this every pass with every finding;
    for f in found:                                      # an item already filed is not added (and parsed) again
        t = (led or {}).get(f["id"]) or {}
        if f["state"] == "STALLED" and t.get("on") not in (None, "here") and now - pinged.get(f["id"], 0) > PING_EVERY_S:
            try:
                r = ping(t["on"], f["id"])
                done.append(f"pinged {t['on']} for {f['id']}: " + ("sent" if r.get("ok", True) else str(r)[:80]))
            except Exception as e:  # noqa: BLE001 - a dead cable is itself the finding
                done.append(f"ping of {t['on']} for {f['id']} failed: {str(e)[:80]}")
            pinged[f["id"]] = now
        if f["state"] in ("UNHANDLED", "DIED") and f["id"] + f["state"] not in filed:
            inbox_add(f"{f['state']} task {f['id']}", f["line"], command=f["next"], kind="task-watch")
            done.append(f"inbox: {f['state']} {f['id']}")
    tasks_key = sorted(f["id"] + f["state"] for f in found)
    named = _named(found, unsaid)
    if tasks_key != prev.get("key") and named:
        room("task-watch", "; ".join(f["line"] for f in named)[:400])
    sf.write_text(json.dumps({"at": now, "key": tasks_key, "pinged": pinged, "findings": found}, indent=1,
                             ensure_ascii=False), encoding="utf-8")
    return done


def schedule(a, plan=None, apply=None):
    """--schedule: print (or --apply, --remove) the 5-minute timer for `task watch --act --scheduled`."""
    from ..zero import schedule as S
    steps = (plan or (S.remove_plan if a.remove else S.plan))(job=S.WATCH)
    for s_ in steps:
        print(" ".join(map(str, s_[1:])) if s_[0] == "run" else f"{s_[0]} {s_[1]}")
    if a.apply or a.remove:
        return (apply or S.apply)(steps)
    print("NEXT: fieldkit task watch --schedule --apply")
    return 0


def main(a, ledger=None, notes=None, sleep=time.sleep):
    """a: the parsed `task watch` arguments. Without --once (and --scheduled) it keeps looking every `a.every` s and
    returns when a finding appears, so run as a background command it wakes the session that started it.
    -> exit code (0 nothing, 3 findings)."""
    if a.schedule or a.remove:
        return schedule(a)
    while True:
        code, over = _once(a, ledger, notes)
        if code or over or a.once or a.scheduled or ledger is not None:
            return code
        sleep(a.every)


def ended(led, ids):
    """-> [line] for each watched id that is no longer running (done, closed, blocked...; C1 2026-10-31: a watch on
    an id never woke when that task ended DONE), or None while any watched id still runs. An id the ledger does not
    know counts as ended (a typo must not keep a background watch alive forever)."""
    out = []
    for tid in sorted(ids or ()):
        t = led.get(tid)
        if t is None:
            out.append(f"UNKNOWN {tid}: no such task in the ledger")
        elif t.get("status") == "started":
            return None
        else:
            out.append(f"ENDED {tid} {t.get('status')} on {t.get('on')}: {(t.get('title') or '')[:50]}")
    return out


def _once(a, ledger, notes):
    new = tasks.ingest()
    tasks.collect_jobs(tasks.ledger())
    led = ledger if ledger is not None else tasks.ledger()
    if notes is None:
        try:
            from ..peers import link
            notes = link.inbox()
        except Exception:  # noqa: BLE001 - no cable: silence is judged from the files
            notes = []
    ids = {x.strip() for x in (getattr(a, "arg", None) or "").split(",") if x.strip()} or None
    found = findings(led, stalled_min=a.stalled, hours=a.hours, notes=notes, ids=ids)
    done = act(found, led=led) if a.act else []
    if a.act:                                   # the keeper's pass also reaps Fieldkit's own process trees (P37)
        from ..core import procs
        line = procs.pass_line(act=True)
        if not line.startswith("procs: OK") and not a.json:
            print(line)
    over = ended(led, ids) if ids else None
    if a.json:
        print(json.dumps({"findings": found, "done": done, "new_reports": len(new), "ended": over},
                         indent=1, ensure_ascii=False))
    elif over and not found:
        print("\n".join(over) + "\nNEXT: fieldkit task status   # read its report")
    elif found:
        if getattr(a, "once", False):
            print(slots_line_safe())
        print("\n".join(f["line"] + f"\n  NEXT: {f['next']}" for f in found))
        print("\n".join(done))
    elif not a.scheduled:
        if getattr(a, "once", False):
            print(slots_line_safe())
        print("task watch: nothing waits on you (no unhandled, stalled or dead task)\nNEXT: carry on")
    return (3 if found else 0), bool(over)


def run_marked(a):
    """`task watch` that leaves a marker while it waits (watchguard.py), so the end-of-turn check sees the watcher."""
    marker = None
    ids = {x.strip() for x in (getattr(a, "arg", None) or "").split(",") if x.strip()}
    try:
        if ids and not (a.once or a.scheduled or a.schedule or a.remove):
            from . import watchguard
            marker = watchguard.note_watch(ids)
        return main(a)
    finally:
        if marker:
            try:
                marker.unlink()
            except OSError:
                pass
