"""Console hosts nothing uses (owner, 2026-11-16: 265 empty conhost/OpenConsole processes left by session shells filled the
desktop heap, so no window opened any more; 2026-11-23: one Windows Terminal process held 802 windows). A host is EMPTY when no process has it as its parent and, for a classic
conhost, its creator is gone; it is old enough that a console being created is never taken. Windows only. Never raises."""
import os
import sys

HOSTS = ("conhost.exe", "openconsole.exe")
TERMINALS = frozenset({"windowsterminal.exe", "openconsole.exe", "conhost.exe"})   # a set of names, never an argv
ORPHAN_SHELLS = frozenset({"powershell.exe", "pwsh.exe", "cmd.exe"})
FLOOD = 20      # visible windows: no person keeps 20 terminal windows open (owner, 2026-11-23: one WT held 802)
FLOOD_MIN_AGE_S = 60
ORPHAN_SHELL_MIN_AGE_S = 60


def empty_hosts(rows, now, min_age_s=600):
    """rows: dicts {pid, name, ppid, created}. -> pids of the empty hosts (pure, unit-tested)."""
    alive = {r["pid"] for r in rows}
    parents = {r["ppid"] for r in rows}
    out = []
    for r in rows:
        n = (r["name"] or "").lower()
        if n not in HOSTS or r["pid"] in parents or now - r["created"] < min_age_s:
            continue
        if n == "conhost.exe" and r["ppid"] in alive:
            continue                      # a live creator: a live shell's console
        out.append(r["pid"])
    return out


def sweep(dry=False, now=None):
    """Stop the empty console hosts. -> (found, stopped). Windows only (elsewhere (0, 0))."""
    if sys.platform != "win32":
        return 0, 0
    try:
        import time
        import psutil
        rows = []
        for p in psutil.process_iter(["pid", "name", "ppid", "create_time"]):
            i = p.info
            rows.append({"pid": i["pid"], "name": i["name"], "ppid": i["ppid"], "created": i["create_time"] or 0})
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
    stopping the terminal closes them; nothing running is lost because nothing runs under it."""
    parents = {r["ppid"] for r in rows}
    return [r["pid"] for r in rows
            if (r["name"] or "").lower() in TERMINALS and wins.get(r["pid"], 0) >= flood
            and r["pid"] not in parents and now - r["created"] >= min_age_s]


def reap_floods(act=True, now=None, flood=FLOOD):
    """Live: find (with act, stop by PID) the terminal floods. -> {windows, floods, stopped}. Never raises."""
    out = {"windows": 0, "floods": [], "stopped": 0}
    if sys.platform != "win32":
        return out
    try:
        import time
        import psutil
        rows = [{"pid": p.info["pid"], "name": p.info["name"], "ppid": p.info["ppid"],
                 "created": p.info["create_time"] or 0}
                for p in psutil.process_iter(["pid", "name", "ppid", "create_time"])]
        wins = window_counts()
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


def reap_orphan_shells(act=True, now=None, min_age_s=ORPHAN_SHELL_MIN_AGE_S):
    """Live: detect (with act, stop by PID+create_time) orphaned/idle shells. -> {orphan_shells, stopped}."""
    out = {"orphan_shells": [], "stopped": 0}
    if sys.platform != "win32":
        return out
    try:
        import time
        import psutil
        rows = []
        for p in psutil.process_iter(["pid", "name", "ppid", "cmdline", "create_time"]):
            i = p.info
            rows.append({
                "pid": i["pid"],
                "name": i["name"],
                "ppid": i["ppid"] or 0,
                "created": i["create_time"] or 0,
                "cmd": " ".join(i["cmdline"] or []),
                "session_id": _win_session_id(i["pid"]),
            })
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
        rows = []
        for p in psutil.process_iter(["pid", "name", "ppid", "cmdline", "create_time"]):
            i = p.info
            rows.append({"pid": i["pid"], "name": i["name"], "ppid": i["ppid"], "created": i["create_time"] or 0,
                         "cmd": " ".join(i["cmdline"] or [])})
        groups, mine = owners(rows)
        out.update(hosts=sum(len(v) for v in groups.values()), groups=groups, fieldkit_owned=mine)
        out["empty"], out["stopped"] = sweep(dry=not reap)
        fl = reap_floods(act=reap)
        out.update(terminal_windows=fl["windows"], floods=fl["floods"], floods_stopped=fl["stopped"])
        sh = reap_orphan_shells(act=reap)
        out.update(
            orphan_shells=[x["pid"] for x in sh["orphan_shells"]],
            orphan_shells_detail=[{k: x[k] for k in ("pid", "name", "ppid", "age_s", "cmd")} for x in sh["orphan_shells"]],
            orphan_shells_stopped=sh["stopped"],
        )
    except Exception:  # noqa: BLE001 - an audit never raises
        pass
    return out


def failures(res, flood=FLOOD):
    """-> reasons the consoles check fails (pure)."""
    bad = []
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
