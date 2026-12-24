"""Console hosts nothing uses (owner, 2026-11-16: 265 empty conhost/OpenConsole processes left by session shells filled the
desktop heap, so no window opened any more; 2026-11-23: one Windows Terminal process held 802 windows). A host is EMPTY when no
living process uses it (empty_hosts); it is old enough that a console being created is never taken. Windows only. Never raises."""
from .probe import table_iter
import functools
import os
import sys

HOSTS = ("conhost.exe", "openconsole.exe")
TERMINALS = frozenset({"windowsterminal.exe", "openconsole.exe", "conhost.exe"})   # a set of names, never an argv
ORPHAN_SHELLS = frozenset({"powershell.exe", "pwsh.exe", "cmd.exe", "bash.exe"})   # bash: Git Bash shells of a dead agent session
FLOOD = 20      # visible windows: no person keeps 20 terminal windows open (owner, 2026-11-23: one WT held 802)
FLOOD_MIN_AGE_S = 60
HANDOVER_BEFORE_S = 30    # the program's conhost is made this long before its OpenConsole, at most (measured: 0.02 s)
HANDOVER_AFTER_S = 2
HANDOVER_KEEP = 3          # one living program keeps its 3 nearest OpenConsoles, so in a storm it cannot shield hundreds
FLOOD_HARD = 100           # from here the desktop itself is in danger: the terminal is stopped even with a program in it
ORPHAN_SHELL_MIN_AGE_S = 60


def _handed_over(r, by_pid):
    """True for what svchost starts when Windows hands a new console over to Windows Terminal (`-Embedding`)."""
    return ((by_pid.get(r["ppid"]) or {}).get("name") or "").lower() == "svchost.exe"


def hosts_in_use(rows):
    """rows: dicts {pid, name, ppid, created, host}; host = the console host that process reports (mark_hosts).
    -> pids of the console hosts a living process uses (pure). A host is IN USE when it has a child, its creator lives
    (a shell, or Windows Terminal for a tab), or a living process reports it. A handed-over window is different: its
    OpenConsole has no child and no process reports it; the program keeps a classic conhost made just before it. So that
    OpenConsole is in use while such a conhost is (2026-12-08: the sweep closed two terminals the owner was working in).
    The rule knows no program names, so it holds for every agent, editor and shell."""
    by_pid = {r["pid"]: r for r in rows}
    parents = {r["ppid"] for r in rows}
    reported = {r.get("host") for r in rows if r.get("host")}
    hosts = [r for r in rows if (r["name"] or "").lower() in HOSTS]
    over = [r for r in hosts if (r["name"] or "").lower() == "openconsole.exe" and _handed_over(r, by_pid)]
    moved = {r["pid"] for r in over}
    used = {r["pid"] for r in hosts if r["pid"] in parents or r["pid"] in reported
            or (r["pid"] not in moved and not _creator_gone(r, by_pid))}
    classic = [r["created"] for r in hosts if (r["name"] or "").lower() == "conhost.exe" and r["pid"] in used]
    for t in classic:
        near = [r for r in over if -HANDOVER_AFTER_S <= r["created"] - t <= HANDOVER_BEFORE_S]
        used.update(r["pid"] for r in sorted(near, key=lambda r: abs(r["created"] - t))[:HANDOVER_KEEP])
    return used


def empty_hosts(rows, now, min_age_s=600):
    """-> pids of the console hosts no living process uses, older than min_age_s (pure, unit-tested)."""
    used = hosts_in_use(rows)
    return [r["pid"] for r in rows if (r["name"] or "").lower() in HOSTS and r["pid"] not in used
            and now - r["created"] >= min_age_s]


def reported_hosts(pids):
    """-> {pid: PID of the console host it reports}, or None when Windows cannot be asked. Windows only (elsewhere {}).
    A program without a console reports its parent, so a value counts only when it is the PID of a console host."""
    if sys.platform != "win32":
        return {}
    try:
        import ctypes
        from ctypes import wintypes as w
        k, n = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
        k.OpenProcess.restype = w.HANDLE
        k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        k.CloseHandle.argtypes = [w.HANDLE]
        n.NtQueryInformationProcess.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.ULONG, ctypes.c_void_p]
        out = {}
        for pid in pids:
            h = k.OpenProcess(0x1000, False, pid)                  # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                continue
            v = ctypes.c_size_t()
            rc = n.NtQueryInformationProcess(h, 49, ctypes.byref(v), ctypes.sizeof(v), None)   # ProcessConsoleHostProcess
            k.CloseHandle(h)
            if rc == 0 and v.value:
                out[pid] = v.value & ~3                            # the low two bits are flags
        return out or None
    except Exception:  # noqa: BLE001
        return None


def mark_hosts(rows, read=None):
    """Put the reported console host in each row. When Windows gives no answer, every host counts as used: unknown means
    leave it."""
    got = (read or reported_hosts)([r["pid"] for r in rows])
    for r in rows:
        if got is not None:
            r["host"] = got.get(r["pid"], 0)
        else:
            r["host"] = r["pid"] if (r["name"] or "").lower() in HOSTS else 0
    return rows


def sweep(dry=False, now=None, rows=None):
    """Stop the empty console hosts. -> (found, stopped). Windows only (elsewhere (0, 0)).
    rows: the process table the caller already read (marked with hosts); then none is read here."""
    if sys.platform != "win32":
        return 0, 0
    try:
        import time
        import psutil
        if rows is None:
            rows = []
            for p in table_iter(["pid", "name", "ppid", "create_time"]):
                i = p.info
                rows.append({"pid": i["pid"], "name": i["name"], "ppid": i["ppid"], "created": i["create_time"] or 0})
            mark_hosts(rows)
        pids = empty_hosts(rows, now or time.time())
        if dry:
            return len(pids), 0
        stopped = 0
        for pid in pids:
            try:
                psutil.Process(pid).kill()
                stopped += 1
            except Exception:  # noqa: BLE001 - one already gone is fine
                pass
        return len(pids), stopped
    except Exception:  # noqa: BLE001 - the hog's own pass never fails on it
        return 0, 0


@functools.lru_cache(maxsize=1)
def _agent_names():
    import re
    from ..capture.profiles import load_spec
    return re.compile("|".join(f"(?:{p['process_pattern']})" for p in load_spec()["profiles"].values()
                               if p.get("process_pattern")), re.I)


def is_agent(name, cmd=()):
    """True when the program, or the script a runtime such as node runs, is a coding agent. The names are data: the
    process_pattern of each app in fieldkit/capture/profiles.yaml."""
    return any(_agent_names().fullmatch((x or "").replace("\\", "/").split("/")[-1]) for x in (name, *list(cmd)[:3]))


def terminal_agent(p):
    """p: psutil.Process. -> True for a coding agent that runs in a terminal (Windows and Linux). When Windows does not
    say which console it uses, an agent counts as one in a terminal. Never raises."""
    try:
        try:
            cmd = p.cmdline()
        except Exception:  # noqa: BLE001 - not readable: the name decides
            cmd = []
        if not is_agent(p.name(), cmd):
            return False
        if sys.platform != "win32":
            return bool(p.terminal())
        got = reported_hosts([p.pid])
        if got is None:
            return True
        import psutil
        return psutil.Process(got[p.pid]).name().lower() in HOSTS
    except Exception:  # noqa: BLE001 - gone, or no console
        return False


def window_counts():
    """-> {pid: visible top-level windows} for every process. Windows only (elsewhere {}). Never raises.
    Counting conhost.exe misses Windows Terminal: there one process owns every window (2026-11-23: 802 in one)."""
    if sys.platform != "win32":
        return {}
    try:
        import ctypes
        from ctypes import wintypes as w
        u = ctypes.WinDLL("user32")
        per = {}
        cb_t = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

        def cb(h, _):
            if u.IsWindowVisible(h):
                pid = w.DWORD()
                u.GetWindowThreadProcessId(h, ctypes.byref(pid))
                per[pid.value] = per.get(pid.value, 0) + 1
            return True
        u.EnumWindows(cb_t(cb), 0)
        return per
    except Exception:  # noqa: BLE001
        return {}


def terminal_windows(rows, wins):
    """rows: dicts {pid, name}; wins: {pid: windows}. -> {pid: windows} of terminal processes showing any (pure)."""
    return {r["pid"]: wins[r["pid"]] for r in rows
            if (r["name"] or "").lower() in TERMINALS and wins.get(r["pid"], 0) > 0}


def floods(rows, wins, now, flood=FLOOD, min_age_s=FLOOD_MIN_AGE_S):
    """-> pids of terminal processes holding at least `flood` visible windows, no live child process, older than
    min_age_s (pure). Those windows are leftovers of programs that already exited ("process exited with code N"):
    stopping the terminal closes them; nothing running is lost because nothing runs under it. A program whose window was
    handed over is not a child of the terminal: while one older than min_age_s lives (a person's session, not the short
    programs of a storm), the terminal that got those windows is kept, up to FLOOD_HARD windows."""
    parents = {r["ppid"] for r in rows}
    by_pid = {r["pid"]: r for r in rows}
    used = hosts_in_use(rows)
    busy = any(_handed_over(r, by_pid) for r in rows
               if r["pid"] in used and (r["name"] or "").lower() == "openconsole.exe" and now - r["created"] >= min_age_s)
    return [r["pid"] for r in rows
            if (r["name"] or "").lower() in TERMINALS and wins.get(r["pid"], 0) >= flood
            and r["pid"] not in parents and now - r["created"] >= min_age_s
            and not (busy and wins[r["pid"]] < FLOOD_HARD and _handed_over(r, by_pid))]


def _rows_and_wins(rows, wins):
    """The marked table and the window counts: what the caller passed, else read now."""
    if rows is None:
        rows = [{"pid": p.info["pid"], "name": p.info["name"], "ppid": p.info["ppid"],
                 "created": p.info["create_time"] or 0}
                for p in table_iter(["pid", "name", "ppid", "create_time"])]
        mark_hosts(rows)
    return rows, window_counts() if wins is None else wins


def reap_floods(act=True, now=None, flood=FLOOD, rows=None, wins=None):
    """Live: find (with act, stop by PID) the terminal floods. -> {windows, floods, stopped}. Never raises.
    rows, wins: the table (marked with hosts) and window counts the caller already read."""
    out = {"windows": 0, "floods": [], "stopped": 0}
    if sys.platform != "win32":
        return out
    try:
        import time
        import psutil
        rows, wins = _rows_and_wins(rows, wins)
        out["windows"] = sum(terminal_windows(rows, wins).values())
        out["floods"] = floods(rows, wins, now or time.time(), flood)
        if act:
            for pid in out["floods"]:
                try:
                    psutil.Process(pid).kill()
                    out["stopped"] += 1
                except Exception:  # noqa: BLE001 - one already gone is fine
                    pass
    except Exception:  # noqa: BLE001 - the hog's own pass never fails on it
        pass
    return out


def flood_line(res):
    """One line for the 5-minute hog watch log."""
    return f'terminal windows: {res["windows"]}' + (f', flood stopped {res["stopped"]}' if res["stopped"] else "")


def ancestors(rows, pid):
    """-> {pid, ...} containing pid and every live ancestor in rows (pure, cycle-safe)."""
    by = {r["pid"]: r for r in rows}
    seen = set()
    cur = pid
    while cur and cur not in seen:
        seen.add(cur)
        r = by.get(cur)
        if not r:
            break
        cur = r.get("ppid", 0)
    return seen


def _creator_gone(row, by_pid):
    par = by_pid.get(row.get("ppid"))
    return par is None or par.get("created", 0) > row.get("created", 0) + 1


def _is_noninteractive_shell(row, wins=None):
    """True for a shell with no visible window, no stay-open flag, and non-interactive flags or session 0."""
    if row.get("interactive"):
        return False
    if (wins or {}).get(row["pid"], 0) > 0:
        return False
    tokens = [t.strip('"\'').lower() for t in (row.get("cmd") or "").split()]
    if any(t in ("-noexit", "/k") for t in tokens):
        return False
    if row.get("session_id") == 0:
        return True
    name = (row.get("name") or "").lower()
    if name == "cmd.exe":
        return any(t == "/c" or t.startswith("/c:") for t in tokens)
    return any(t in ("-noninteractive", "-noni", "-command", "-c", "-encodedcommand", "-enc", "-e", "-file", "-f")
               for t in tokens)


def orphan_shells(rows, now, min_age_s=ORPHAN_SHELL_MIN_AGE_S, wins=None, exclude_pids=()):
    """-> list of orphaned/idle powershell/pwsh/cmd dicts safe to reap (pure, unit-tested)."""
    by_pid = {r["pid"]: r for r in rows}
    parents = {r.get("ppid") for r in rows}
    excluded = set(exclude_pids)
    out = []
    for r in rows:
        if (r.get("name") or "").lower() not in ORPHAN_SHELLS:
            continue
        pid = r["pid"]
        if pid in excluded or pid in parents or now - r.get("created", 0) < min_age_s:
            continue
        if not _creator_gone(r, by_pid) or not _is_noninteractive_shell(r, wins):
            continue
        out.append({
            "pid": pid,
            "name": r["name"],
            "ppid": r.get("ppid", 0),
            "age_s": int(max(0, now - r.get("created", 0))),
            "created": r.get("created", 0),
            "cmd": (r.get("cmd") or "")[:160],
        })
    return out


def _win_session_id(pid):
    try:
        import ctypes
        from ctypes import wintypes as w
        sid = w.DWORD()
        if ctypes.windll.kernel32.ProcessIdToSessionId(w.DWORD(pid), ctypes.byref(sid)):
            return int(sid.value)
    except Exception:  # noqa: BLE001
        pass
    return None


def _shell_rows(rows=None):
    """The table with command line and session id: what the caller passed, else read now."""
    if rows is None:
        rows = [{"pid": p.info["pid"], "name": p.info["name"], "ppid": p.info["ppid"] or 0,
                 "created": p.info["create_time"] or 0, "cmd": " ".join(p.info["cmdline"] or [])}
                for p in table_iter(["pid", "name", "ppid", "cmdline", "create_time"])]
    for r in rows:
        r.setdefault("session_id", _win_session_id(r["pid"]))
    return rows


def reap_orphan_shells(act=True, now=None, min_age_s=ORPHAN_SHELL_MIN_AGE_S, rows=None, wins=None):
    """Live: detect (with act, stop by PID+create_time) orphaned/idle shells. -> {orphan_shells, stopped}.
    rows (with "cmd"), wins: the table and window counts the caller already read."""
    out = {"orphan_shells": [], "stopped": 0}
    if sys.platform != "win32":
        return out
    try:
        import time
        import psutil
        rows = _shell_rows(rows)
        if wins is None:
            wins = window_counts()
        found = orphan_shells(rows, now or time.time(), min_age_s=min_age_s, wins=wins,
                              exclude_pids=ancestors(rows, os.getpid()))
        out["orphan_shells"] = found
        if act:
            for item in found:
                try:
                    proc = psutil.Process(item["pid"])
                    if abs(proc.create_time() - item["created"]) <= 1:
                        proc.kill()
                        out["stopped"] += 1
                except Exception:  # noqa: BLE001 - already gone or access denied
                    pass
    except Exception:  # noqa: BLE001
        pass
    return out


def shell_line(res):
    """One line for the 5-minute hog watch log."""
    n, stopped = len(res["orphan_shells"]), res["stopped"]
    return f"orphan shells: {n}" + (f", stopped {stopped}" if stopped else "")


def _is_fieldkit(proc):
    """A python or fieldkit program running the package (not any program whose path merely contains the word)."""
    n, cmd = (proc["name"] or "").lower(), (proc.get("cmd") or "").lower()
    if n.startswith("fieldkit"):
        return True
    return n.startswith(("python", "pythonw")) and ("-m fieldkit" in cmd or "fieldkit\\" in cmd or "fieldkit/" in cmd)


def owners(rows):
    """rows: dicts {pid, name, ppid, cmd}. -> {parent label: [host pids]} and the hosts a fieldkit parent owns (pure).
    A host's owner is its parent when that is alive, else 'dead parent'. A fieldkit owner is a process whose command
    line names the fieldkit package (python -m fieldkit..., fieldkit.exe); it should start no console at all."""
    by = {r["pid"]: r for r in rows}
    groups, mine = {}, []
    for r in rows:
        if (r["name"] or "").lower() not in HOSTS:
            continue
        par = by.get(r["ppid"])
        label = f'{par["name"]}' if par else "dead parent"
        groups.setdefault(label, []).append(r["pid"])
        if par and _is_fieldkit(par):
            mine.append(r["pid"])
    return groups, mine


def audit(reap=False):
    """Live audit: -> {hosts, groups, fieldkit_owned, empty, stopped, terminal_windows, floods, floods_stopped, orphan_shells, orphan_shells_detail, orphan_shells_stopped}."""
    out = {"hosts": 0, "groups": {}, "fieldkit_owned": [], "empty": 0, "stopped": 0,
           "terminal_windows": 0, "floods": [], "floods_stopped": 0,
           "orphan_shells": [], "orphan_shells_detail": [], "orphan_shells_stopped": 0}
    if sys.platform != "win32":
        return out
    try:
        import psutil
        rows = [{"pid": p.info["pid"], "name": p.info["name"], "ppid": p.info["ppid"],
                 "created": p.info["create_time"] or 0, "cmd": " ".join(p.info["cmdline"] or [])}
                for p in table_iter(["pid", "name", "ppid", "cmdline", "create_time"])]
        groups, mine = owners(rows)
        out.update(hosts=sum(len(v) for v in groups.values()), groups=groups, fieldkit_owned=mine)
        mark_hosts(rows)
        wins = window_counts()
        out["empty"], out["stopped"] = sweep(dry=not reap, rows=rows)
        fl = reap_floods(act=reap, rows=rows, wins=wins)
        out.update(terminal_windows=fl["windows"], floods=fl["floods"], floods_stopped=fl["stopped"])
        sh = reap_orphan_shells(act=reap, rows=rows, wins=wins)
        out.update(
            orphan_shells=[x["pid"] for x in sh["orphan_shells"]],
            orphan_shells_detail=[{k: x[k] for k in ("pid", "name", "ppid", "age_s", "cmd")} for x in sh["orphan_shells"]],
            orphan_shells_stopped=sh["stopped"],
        )
    except Exception as why:  # noqa: BLE001 - an audit never raises; it says that it did not finish
        out["error"] = f"{type(why).__name__}: {why}"
    return out


def failures(res, flood=FLOOD):
    """-> reasons the consoles check fails (pure)."""
    bad = [f'the audit did not finish ({res["error"]})'] if res.get("error") else []
    if res["fieldkit_owned"]:
        bad.append(f'{len(res["fieldkit_owned"])} owned by a fieldkit process')
    if res["terminal_windows"] >= flood:
        bad.append(f'{res["terminal_windows"]} terminal windows open (limit {flood - 1})')
    return bad


def main(ns):
    import json
    scan_repo = getattr(ns, "scan_repo", None)
    if scan_repo:
        from .. import no_console
        argv = [scan_repo]
        if getattr(ns, "json", False):
            argv.append("--json")
        if getattr(ns, "changed", None):
            argv += ["--changed", ns.changed]
        return no_console.main(argv)
    res = audit(reap=bool(getattr(ns, "reap", False)))
    if res["floods_stopped"]:
        res["terminal_windows"] = reap_floods(act=False)["windows"]
    bad = failures(res)
    if getattr(ns, "json", False):
        print(json.dumps(dict(res, failures=bad)))
        return 1 if bad else 0
    print(f'console hosts: {res["hosts"]}  empty: {res["empty"]}  stopped: {res["stopped"]}')
    print(f'terminal windows: {res["terminal_windows"]}  floods: {len(res["floods"])}  '
          f'stopped: {res["floods_stopped"]}')
    print(f'orphan shells: {len(res["orphan_shells"])}  stopped: {res["orphan_shells_stopped"]}')
    for x in res["orphan_shells_detail"]:
        print(f'  orphan shell  pid={x["pid"]}  {x["name"]}  ppid={x["ppid"]}  age={x["age_s"]}s')
    for k, v in sorted(res["groups"].items(), key=lambda x: -len(x[1])):
        print(f"  {len(v):5d}  {k}")
    print("consoles check: " + ("FAIL - " + "; ".join(bad) if bad else "PASS"))
    if res["fieldkit_owned"]:
        print("NEXT: fieldkit hog churn scan; move the starter onto fieldkit.proc (tests/test_no_console_spawn.py)")
    elif bad or (res["orphan_shells"] and not getattr(ns, "reap", False)):
        print(f"NEXT: fieldkit hog consoles --reap (stops orphan shells, empty hosts, and terminals holding >= {FLOOD} windows)")
    return 1 if bad else 0
