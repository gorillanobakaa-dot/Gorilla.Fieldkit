"""The PID registry: the only processes the hog may ever stop are the ones written here.

An entry is (pid, creation time) plus the session process that started it (pid, creation time) and a cap. The hog
stops an entry only while BOTH numbers still match the live process, so a PID reused by one of the owner's programs
is never touched (memory: stop-only-what-I-started). Never by name.

How entries get here, all deterministic:
  observe()   the tool-call hook (fieldkit.autopilot.room.pretool) calls it before every shell call: the
              session process is the nearest claude/opencode/gemini ancestor of the hook; its live descendants of an
              orphan class (thresholds.json orphan_classes: test runners, conhost/tui_shots, link listeners,
              browsers) are recorded, and so is any PID the call's output printed (pid=N, PID N, Id : N) that was
              created in the last 15 minutes and is of an orphan class (Start-Process detaches from the tree).
  register    `fieldkit hog register PID [--cap 3h] [--why TEXT]` for a tool that starts something long-lived.
Local file state/hog/pids.jsonl (git-ignored). Dead entries are pruned by every watch pass.
"""
import contextlib
import json
import os
import re
import sys
import time
from pathlib import Path

import psutil
from ..core import heldfile

SESSION_NAMES = ("claude", "claude.exe", "opencode", "opencode.exe", "gemini", "gemini.exe", "antigravity.exe")
PID_IN_TEXT = re.compile(r"(?:\bpid\s*[=:]?\s*|\bProcessId\s*[=:]?\s*|\bId\s*:\s*)(\d{2,7})\b", re.I)
RECENT_S = 900


def ct(x):
    """Creation times compared to 2 decimals everywhere (the registry, the live table): a float round trip through
    JSON must not make the same process look like a different one. Here, not in probe.py: the tool-call hook imports
    this module and probe.py pulls in urllib (C6, ~30 ms per call)."""
    return round(float(x), 2)


def state_dir():
    from ..core import settings
    d = Path(os.environ.get("FIELDKIT_HOG_DIR") or (settings.state_root() / "state" / "hog"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def path():
    return state_dir() / "pids.jsonl"


def load():
    p = path()
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def save(entries):
    tmp = path().with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")
    heldfile.replace_quiet(tmp, path())


def add(entries):
    """Append the entries not already registered (same pid and creation time). -> the ones added."""
    have = {(e["pid"], e["ctime"]) for e in load()}
    new = [e for e in entries if (e["pid"], e["ctime"]) not in have]
    if new:
        with open(path(), "a", encoding="utf-8") as f:
            for e in new:
                f.write(json.dumps(e) + "\n")
    return new


def prune(alive):
    alive = {(a[0], a[1]) for a in alive}
    keep = [e for e in load() if (e["pid"], e["ctime"]) in alive]
    save(keep)
    return keep


def entry(proc, cls, session=None, owner=None, cap_s=None, source="", why="", now=None):
    try:
        cmd = " ".join(proc.cmdline())[:200]
    except psutil.Error:
        cmd = ""
    return {"pid": proc.pid, "ctime": ct(proc.create_time()), "name": proc.name(), "cls": cls, "cmd": cmd,
            "session": session, "owner_pid": owner[0] if owner else None, "owner_ctime": owner[1] if owner else None,
            "cap_s": cap_s, "source": source, "why": why, "t": now or time.time()}


def session_process(me=None):
    """-> psutil.Process of the agent session that runs this hook, or None."""
    try:
        a = (me or psutil.Process()).parent()
        while a is not None:                      # step by step: the parents above the session are never asked for
            if a.name().lower() in SESSION_NAMES:
                return a
            a = a.parent()
    except psutil.Error:
        pass
    return None


#: a shell's command line holds the whole command it was given ("... | grep pytest"): the runner it starts is its child,
#: and that child is what gets registered (measured 2026-10-26: the Bash tool's bash.exe matched "pytest")
SHELLS = {"bash", "bash.exe", "sh", "sh.exe", "zsh", "cmd.exe", "powershell.exe", "pwsh", "pwsh.exe"}


def _cls(proc, classes):
    from .rules import orphan_class
    try:
        if proc.name().lower() in SHELLS:
            return None
        return orphan_class(proc.name(), " ".join(proc.cmdline()), classes)
    except psutil.Error:
        return None


def _ppid(pid):
    try:
        return psutil.Process(pid).ppid()
    except psutil.Error:
        return None


@contextlib.contextmanager
def one_ppid_map():
    """F3.4: psutil rebuilds the whole machine's parent map for every parents()/children() step (12 times, ~70 ms per
    shell call on Windows). Inside this block it is built once. A psutil without these names is left as it is."""
    cache, saved = {}, []
    for mod, name in ((psutil, "_ppid_map"), (getattr(psutil, "_psplatform", None), "ppid_map")):
        real = getattr(mod, name, None)
        if real is None:
            continue
        saved.append((mod, name, real))
        setattr(mod, name, lambda real=real: cache[real] if real in cache else cache.setdefault(real, real()))
    try:
        yield
    finally:
        for mod, name, real in saved:
            setattr(mod, name, real)

WALK_EVERY_S = 60
WALK_FILE = "observe.json"


def _walk_due(sid, now, out):
    """G19.42: the child tree of the session is walked when the tool output names a PID, or at most once a minute
    per session (the last walk is kept in observe.json; a day-old session is dropped from it). -> True to walk."""
    if PID_IN_TEXT.search(out):
        return True
    f = state_dir() / WALK_FILE
    try:
        seen = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seen = {}
    key = str(sid)
    if now - float(seen.get(key) or 0) < WALK_EVERY_S:
        return False
    seen = {k: t for k, t in seen.items() if now - float(t) < 86400}
    seen[key] = now
    try:
        f.write_text(json.dumps(seen), encoding="utf-8")
    except OSError:
        pass
    return True


def observe(call, classes, now=None):
    """The room hook's half: register this session's orphan-class processes. Never raises."""
    with one_ppid_map():
        return _observe(call, classes, now)

def _tree_found(sess, sid, owner, me, classes, now, out):
    """The orphan-class processes in the session's child tree (when a walk is due, see _walk_due)."""
    if not _walk_due(sid, now, out):
        return []
    from .. import proc
    direct = {c.pid for c in sess.children()}               # the agent's own shells and MCP servers
    found = []
    for p in proc.tree(sess.pid)[1:]:                       # what is written down here is stopped later: only its own
        if p.pid == me or p.pid in direct:
            continue
        c = _cls(p, classes)
        if c:
            found.append(entry(p, c, sid, owner, source="tree", now=now))
    return found


def _observe(call, classes, now):
    try:
        now = now or time.time()
        sess = session_process()
        if not sess:
            return []
        owner = (sess.pid, ct(sess.create_time()))
        sid = call.get("session_id")
        me = os.getpid()
        found = []
        out = json.dumps(call.get("tool_response") or "")[:20000]
        found += _tree_found(sess, sid, owner, me, classes, now, out)
        for m in PID_IN_TEXT.finditer(out):
            try:
                p = psutil.Process(int(m.group(1)))
                if now - p.create_time() > RECENT_S:
                    continue
                c = _cls(p, classes)
                if c:
                    found.append(entry(p, c, sid, owner, source="printed", now=now))
            except (psutil.Error, ValueError):
                continue
        # the console host of a registered process (a windowless start gets one) dies with it: not its own entry.
        # Its parent may be registered by tree or printed pid; a conhost whose parent is not registered stays
        pids = {e["pid"] for e in found}
        found = [e for e in found if not (e["cls"] == "conhost" and _ppid(e["pid"]) in pids)]
        return add(found)
    except Exception:
        return []


LOOP_KEEP = 200
_PARTS = {}
_PART_KIDS = {}
_PART_STARTS = {}
_PART_MB = {}


def mark(part, value=None):
    """The CPU seconds this process used since the last mark belong to PART: a costly look then names its own costly part
    in loops.jsonl. -> VALUE, so a call can be marked where it stands."""
    import time
    now = time.process_time()
    _PARTS[part] = round(_PARTS.get(part, 0) + now - _PARTS.pop("", 0), 2)
    _PARTS[""] = now
    kids = children_cost(now)["kids_cpu_s"]         # what the programs this part started cost (G19.157)
    _PART_KIDS[part] = round(_PART_KIDS.get(part, 0) + kids - _PART_KIDS.pop("", 0), 2)
    _PART_KIDS[""] = kids
    from .. import proc
    begun = int(proc.started)                       # how many programs this part started (G19.132)
    _PART_STARTS[part] = _PART_STARTS.get(part, 0) + begun - _PART_STARTS.pop("", 0)
    _PART_STARTS[""] = begun
    _what_to(part, proc.started_what)
    top = _peak_mb()                                # how far this part raised the peak memory (2026-12-30)
    _PART_MB[part] = round(_PART_MB.get(part, 0) + max(0, top - _PART_MB.get("", 0)), 1)
    _PART_MB[""] = max(top, _PART_MB.get("", 0))
    return value


def _peak_mb():
    """-> the most memory this process ever held, in MB (0 when the system does not say). Never raises."""
    try:
        import psutil
        mi = psutil.Process().memory_info()
        return round(getattr(mi, "peak_wset", mi.rss) / 2**20, 1)
    except Exception:  # noqa: BLE001 - a count is a report
        return 0


_PART_WHAT = {}
PART_WHAT_TOP = 4


def _what_to(part, now):
    """The programs started since the last mark belong to PART, by name (G19.508: the line named the rule, look_between
    333 starts, and the programs of the whole round, but not which rule started which program)."""
    seen = _PART_WHAT.setdefault("", {})
    mine = _PART_WHAT.setdefault(part, {})
    for k, v in now.items():
        if v > seen.get(k, 0):
            mine[k] = mine.get(k, 0) + v - seen.get(k, 0)
    _PART_WHAT[""] = dict(now)


def what_parts():
    """{"what_parts": {part: {name: n}}}: per part the PART_WHAT_TOP programs it started most ({} when none)."""
    out = {p: dict(sorted(w.items(), key=lambda kv: (-kv[1], kv[0]))[:PART_WHAT_TOP]) for p, w in _PART_WHAT.items() if p and w}
    return {"what_parts": out} if out else {}


#: "job" is set in a loop whose children are counted. A daemon it starts (the merge queue run, a watcher) is no cost
#: of the loop: fieldkit.proc reads this and lets it leave the count. 2026-12-25: a keeper round recorded 562
#: CPU-seconds, 557 of them by programs it started, rested the full hour, and so did the next one (G19.157).
_KIDS = {"job": None}


def count_children():
    """Call once, before a loop starts its first child: from then on what its children cost is known exactly.
    2026-12-25: one keeper round started 2,400 git processes in five minutes and recorded "6 CPU-s", because a loop
    counted only its own process; the rest rule (rest_left) rests a loop by its recorded cost, so it never rested.
    Windows: this process joins a job object of its own, which only counts (no limit, nothing is killed when it
    closes); the system adds up every process below it, the ones that already ended too. Linux and macOS: the system
    keeps that sum for a process by itself (os.times). -> True when the count is exact. Never raises."""
    from ..core import ceiling
    ceiling.hold_loop()                             # a loop is background work; BEFORE its own group, which goes inside this one
    if sys.platform != "win32" or _KIDS["job"]:
        return True
    try:
        import ctypes
        from ctypes import wintypes as w
        from ..core import lowprio
        k = ctypes.windll.kernel32
        k.CreateJobObjectW.restype = k.GetCurrentProcess.restype = w.HANDLE
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
        k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        job = k.CreateJobObjectW(None, None)
        if not job:
            return False
        _, extended = lowprio._limit_structs()      # it only counts: a daemon may always leave it (fieldkit.proc does that)
        info = extended()
        info.Basic.LimitFlags = lowprio.BREAKAWAY_OK
        # Class 9, the extended one: Windows refuses this flag in the basic class (error 87), and the first copy of this
        # code asked for the basic class and never read the answer, so no daemon could leave the count (G19.157).
        if not k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            return False                            # a group nobody can leave would bill a started daemon to the loop
        if not k.AssignProcessToJobObject(job, k.GetCurrentProcess()):
            return False
        _KIDS["job"] = job
        return True
    except Exception:  # noqa: BLE001 - a count is a report: the loop runs without it
        return False


def children_cost(own_cpu_s):
    """-> {"kids_cpu_s": CPU seconds of every process this one started and that ended or still runs below it,
    "starts": children started through fieldkit.proc, "procs": (Windows, counted) every process below this one, the
    children of children too}. `own_cpu_s` is this process's own CPU time: a Windows job counts it in. Never raises."""
    out = {"kids_cpu_s": 0.0, "starts": 0}
    try:
        from .. import proc
        out["starts"] = int(proc.started)
        if sys.platform != "win32":
            t = os.times()
            out["kids_cpu_s"] = round(t.children_user + t.children_system, 2)
        elif _KIDS["job"]:
            import ctypes
            from ctypes import wintypes as w

            class Counted(ctypes.Structure):       # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
                _fields_ = [(n, ctypes.c_longlong) for n in ("user", "kernel", "period_user", "period_kernel")] + \
                           [(n, w.DWORD) for n in ("faults", "procs", "active", "ended")]
            k, c = ctypes.windll.kernel32, Counted()
            k.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
            if k.QueryInformationJobObject(_KIDS["job"], 1, ctypes.byref(c), ctypes.sizeof(c), None):
                out["kids_cpu_s"] = round(max(0.0, (c.user + c.kernel) / 1e7 - float(own_cpu_s)), 2)
                out["procs"] = max(0, int(c.procs) - 1)
    except Exception:  # noqa: BLE001
        pass
    return out


def spent_s():
    """CPU seconds this process and everything it started have used so far (0.0 when unreadable). Never raises."""
    try:
        import psutil
        t = psutil.Process().cpu_times()
        own = round(t.user + t.system, 2)
        return round(own + children_cost(own)["kids_cpu_s"], 2)
    except Exception:  # noqa: BLE001 - a count is a report
        return 0.0


def _grown_parts():
    grown = {k: v for k, v in _PART_MB.items() if k and v >= 1}
    return {"mb_parts": grown} if grown else {}


def _named_parts():
    """The parts of this run worth a line: `parts` = the loop's own CPU seconds per part, `kids_parts` = what the
    programs each part started cost (2026-12-25: 557 CPU-seconds of started programs and no part named), `starts_parts`
    = how many each part started (2026-12-26: 47 to 116 per keeper round and no part named), `mb_parts` = by how many
    MB each part raised the peak memory (2026-12-30: 94 MB a round and no part named; the first one holds the start)."""
    own = {k: v for k, v in _PARTS.items() if k and v >= 0.1}
    kids = {k: v for k, v in _PART_KIDS.items() if k and v >= 1}
    begun = {k: v for k, v in _PART_STARTS.items() if k and v}
    return {**({"parts": own} if _PARTS else {}), **({"kids_parts": kids} if kids else {}),
            **({"starts_parts": begun} if begun else {}), **_grown_parts(), **starts_what(), **what_parts()}


_WHAT_SEEN = {}
WHAT_TOP = 12


def starts_what():
    """{"starts_what": {name: n}}: the programs this process started since its last line, most first ({} when none).
    2026-12-28: a keeper round started 1,340 programs and rested the full hour with job places free; the line named the
    rule (look_between 333) but not the program, so nobody could say which call to take out."""
    from .. import proc
    now = dict(proc.started_what)
    new = {k: v - _WHAT_SEEN.get(k, 0) for k, v in now.items() if v > _WHAT_SEEN.get(k, 0)}
    _WHAT_SEEN.clear()
    _WHAT_SEEN.update(now)
    top = dict(sorted(new.items(), key=lambda kv: (-kv[1], kv[0]))[:WHAT_TOP])
    return {"starts_what": top} if top else {}


def most_started(row, top=3):
    """-> ", most often NAME N, NAME N" for the cost line of a round, '' when the round's line names no program."""
    what = sorted((row.get("starts_what") or {}).items(), key=lambda kv: (-kv[1], kv[0]))[:top]
    return ", most often " + ", ".join(f"{k} {v}" for k, v in what) if what else ""


def most_memory(row, top=3):
    """-> ". Memory raised most by NAME N MB, ..." for the line of a resting loop, '' when its round names no part."""
    what = sorted((row.get("mb_parts") or {}).items(), key=lambda kv: (-kv[1], kv[0]))[:top]
    return ". Memory raised most by " + ", ".join(f"{k} {v:.0f} MB" for k, v in what) if what else ""


_BILLED = {}


def _only_new(row):
    """Leave in `row` only what this process cost since its last part was written down. 2026-12-28: a resting keeper
    runs five looks in one process and each was billed the whole process so far: the look for free places paid the 51
    CPU-seconds of the look before it and rested 7 minutes instead of 1, the look for red pull requests 34."""
    for k in ("own_cpu_s", "kids_cpu_s", "starts", "procs"):
        if k in row:
            was, _BILLED[k] = _BILLED.get(k, 0), row[k]
            row[k] = round(max(0, row[k] - was), 2)
    row["cpu_s"] = round(row["own_cpu_s"] + row["kids_cpu_s"], 2)


def starts_a_second(row, age_s):
    """Programs a round started per second of its own life (the larger of counted starts and Windows `procs`)."""
    return round(max(int(row.get("starts") or 0), int(row.get("procs") or 0)) / max(1.0, float(age_s)), 2)


def note_loop(name, started=None, part=False):
    """A Fieldkit loop (hog watch, keeper tick, job folders) records what ONE run cost: CPU seconds of this process AND
    of every process it started (cpu_s is the sum; own_cpu_s and kids_cpu_s say which), how many it started, and the
    peak MB of this process. `hog check` reads them (rules.loop_cost) and rest_left rests the loop by them, so a loop
    that hands its work to 2,000 children pays for them. `part`: one of several looks of the same process, billed
    only what the process cost since its last part. Never raises."""
    try:
        import time
        import psutil
        p = psutil.Process()
        t = p.cpu_times()
        own = round(t.user + t.system, 2)
        kids = children_cost(own)
        row = {"t": time.time(), "name": name, "cpu_s": round(own + kids["kids_cpu_s"], 2), "own_cpu_s": own, **kids,
               "mb": _peak_mb(), **_named_parts()}
        row["starts_per_s"] = starts_a_second(row, time.time() - p.create_time())   # G19.518 step 4: the round's own rate
        if part:
            _only_new(row)
        f = state_dir() / "loops.jsonl"
        lines = f.read_text(encoding="utf-8").splitlines()[-LOOP_KEEP + 1:] if f.is_file() else []
        f.write_text("\n".join(lines + [json.dumps(row)]) + "\n", encoding="utf-8")
    except Exception:  # noqa: BLE001 - the watcher never fails on its own bookkeeping
        pass


LOOP_SHARE = 0.01        # of all cores together: what one background loop may use, on average
LOOP_REST_MAX_S = 3600   # a round still comes every hour, so an unattended run never stands still


def look_allowance_s(cores=None):
    """CPU seconds one look may spend on starting jobs: what a loop may use in its longest rest (the hourly share)."""
    return LOOP_SHARE * (cores or os.cpu_count() or 1) * LOOP_REST_MAX_S


def rest_left(name, now=None, cores=None):
    """-> seconds this loop still rests after its last run; 0 = run now. A run that cost C CPU-seconds is paid back
    before the next one starts: C / (LOOP_SHARE * cores). Work is limited, not temperature: a 2010 laptop whose BIOS
    keeps the fan quiet until 80-90 C is too hot by the time a sensor says so (owner, 2026-12-24). The same code rests
    16 minutes after 113 CPU-seconds on 12 threads and a full hour on 2 slow cores."""
    last = next((r for r in reversed(loops()) if r.get("name") == name), None)
    if not last:
        return 0
    rest = min(LOOP_REST_MAX_S, float(last.get("cpu_s") or 0) / (LOOP_SHARE * (cores or os.cpu_count() or 1)))
    gone = (time.time() if now is None else now) - float(last.get("t") or 0)
    return max(0, round(rest - gone)) if gone >= 0 else 0      # a clock set back never holds a loop


def rest_line(name, now=None, cores=None):
    """One plain line while a loop rests ('' when it does not): how long still, and what the last round cost. A resting
    loop was silent and nothing said why (2026-12-25: "timer ACTIVE but silent" for 62 minutes, G19.157)."""
    left = rest_left(name, now, cores)
    last = next((r for r in reversed(loops()) if r.get("name") == name), None)
    if not left or not last:
        return ""
    return (f"{name}: resting {left // 60} min {left % 60} s more: the last round cost {float(last.get('cpu_s') or 0):.0f} "
            f"CPU-seconds ({float(last.get('kids_cpu_s') or 0):.0f} of them by {int(last.get('procs') or last.get('starts') or 0)} "
            f"programs it started{most_started(last)}); a round costs its share, never more than {LOOP_REST_MAX_S // 60} min of rest{most_memory(last)}")


def loops():
    try:
        return [json.loads(x) for x in (state_dir() / "loops.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []
