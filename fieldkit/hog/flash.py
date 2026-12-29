"""Terminal windows that open and close by themselves: who opens them, why, and the repair.

    fieldkit hog consoles --flash [SECS]        watch the screen (default 20 s), name the program and the known cause

Born 2026-12-08: a test opened several Windows Terminal windows per second and the owner could not use the computer.
Counting processes did not show it: each window lived for less than a second and belonged to WindowsTerminal.exe, whose
parent is a Windows service. The program behind it is found through the console's own window (PseudoConsoleWindow, or
ConsoleWindowClass without Windows Terminal), which belongs to the program, so its parents can be read.

The causes and repairs are data: window_causes.yaml. This tool opens nothing and stops nothing. `Guard` lets a long test
watch its own windows and stop itself at the third one (fieldkit stranger). Windows only; elsewhere there is nothing to see.
"""
import collections
import contextlib
import ctypes
import functools
import json
import re
import sys
import threading
import time
from pathlib import Path
from fieldkit.core.settings import load_yaml
if sys.platform == "win32":                                         # bound once at import: see _user32
    from ctypes import wintypes

CAUSES = Path(__file__).with_name("window_causes.yaml")
OWNED = ("PseudoConsoleWindow", "ConsoleWindowClass")       # these belong to the program itself, so its parents are known
FLASHING = 3                                               # one or two windows can be a person opening a terminal


def causes(path=None):
    return load_yaml(Path(path or CAUSES).read_text(encoding="utf-8"))["causes"]


@functools.lru_cache(1)
def _user32():
    """-> (user32, the type of its window callback, ctypes, wintypes), made once: each new WinDLL leaves a class
    behind for the garbage collector, and a watch looks up to 60 times a second. ctypes itself is kept too: a test
    that puts a fake `ctypes` in sys.modules must never reach the watch thread (2026-12-27: the fake inside the
    window callback overflowed the stack, the test worker died and its shard waited 87 minutes).
    2026-12-29 (G19.218 second round): the old code imported ctypes inside this function, so the first call made under a
    test's fake ctypes kept the fake for the whole run and the watch thread overflowed the stack. ctypes and wintypes are
    now bound when this module is imported, so a later fake in sys.modules cannot reach them."""
    return ctypes.WinDLL("user32"), ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM), ctypes, wintypes


def visible():
    """-> {window handle: pid} of the visible console windows. Empty off Windows. Never raises."""
    if sys.platform != "win32":
        return {}
    try:
        u, cb_t, ctypes, w = _user32()
        out = {}

        def cb(h, _):
            if u.IsWindowVisible(h):
                name = ctypes.create_unicode_buffer(64)
                u.GetClassNameW(h, name, 64)
                if name.value in OWNED:
                    pid = w.DWORD()
                    u.GetWindowThreadProcessId(h, ctypes.byref(pid))
                    out[h] = pid.value
            return True
        u.EnumWindows(cb_t(cb), 0)
        return out
    except Exception:  # noqa: BLE001
        return {}


def handed_over(pid, within=15.0):
    """-> the pid of the program whose console Windows Terminal took over, or None. The window then belongs to an
    `OpenConsole.exe -Embedding` that a Windows service started, and no parent of it says who opened the window. The
    program's own conhost.exe goes on waiting below it: the youngest one that is a little older than the OpenConsole.
    2026-12-24: the test guard and the watch blamed Windows (svchost) for a window of a test."""
    import psutil
    born, best = psutil.Process(pid).create_time(), None
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() == "conhost.exe":
            try:
                at = p.create_time()
                if born - within <= at <= born and (best is None or at > best[0]):
                    best = (at, p.ppid())
            except psutil.Error:
                pass                       # it ended while we looked
    return best[1] if best else None


def chain(pid):
    """-> [{pid, name, cmd, cwd}], the program first, then its parents. A program that is gone gives []."""
    rows = _parents(pid)
    if rows and rows[0]["name"].lower() == "openconsole.exe" and "-embedding" in rows[0]["cmd"].lower():
        with contextlib.suppress(Exception):               # nothing found: the service stays the answer
            rows = _parents(handed_over(pid)) or rows
    return rows


def _parents(pid):
    out = []
    try:
        import psutil
        p = psutil.Process(pid)
        while p is not None and len(out) < 12:
            with p.oneshot():
                row = {"pid": p.pid, "name": "", "cmd": "", "cwd": ""}
                out.append(row)
                try:                       # a program just being born answers with a bare OSError: its parents still count
                    row["name"] = p.name()
                    row["cmd"], row["cwd"] = " ".join(p.cmdline()), p.cwd()
                except (psutil.Error, OSError):
                    pass
            p = p.parent()
    except Exception:  # noqa: BLE001 - it ended while we looked: what was read is kept
        pass
    return out


def watch(secs, stop=None, see=visible, behind=chain, every=0.015, on_window=None, clock=time.monotonic, sleep=time.sleep):
    """Every console window that becomes visible in `secs` seconds. -> [{at, pid, chain}]. `stop` ends it early."""
    start, known, events = clock(), set(see()), []
    while clock() - start < secs and not (stop is not None and stop.is_set()):
        now = see()
        for h, pid in now.items():
            if h not in known:
                ev = {"at": round(clock() - start, 2), "pid": pid, "chain": behind(pid)}
                events.append(ev)
                if on_window:
                    on_window(ev)
        known = set(now)
        sleep(every)
    return events


def tree_of(row, file):
    """-> the folder of the copy of Fieldkit this program runs, when its own folder shows it, else None."""
    return Path(row["cwd"]) if row.get("cwd") and (Path(row["cwd"]) / file).is_file() else None


def _hit(rule, rows, n):
    """-> {"program", "tree"} when `rule` explains this chain, else None. The program is the highest one that matches."""
    rx = re.compile(rule["match"])
    same = [r for r in rows if rx.search(r["cmd"] or r["name"] or "")]
    if not same or n < rule.get("min_windows", 0):
        return None
    tree = next((t for t in (tree_of(r, rule.get("file", "fieldkit/proc.py")) for r in same) if t), None)
    if rule.get("lacks"):
        if tree is None:
            return None                                    # its copy was not found: never claim that it is old
        if rule["lacks"] in (tree / rule["file"]).read_text(encoding="utf-8", errors="replace"):
            return None
    return {"program": same[-1], "tree": str(tree) if tree else ""}


def diagnose(events, rules=None):
    """-> [{id, windows, pid, program, tree, cause, now, fix, command}], the cause of most windows first."""
    rules = causes() if rules is None else rules
    found = {}
    for ev in events:
        rows = ev["chain"]
        for rule in rules:
            hit = _hit(rule, rows, len(events))
            if hit:
                break
        else:
            rule, hit = None, {"program": rows[0] if rows else {"pid": ev["pid"], "name": "?", "cmd": ""}, "tree": ""}
        prog = hit["program"]
        key = (rule["id"], prog["pid"]) if rule else ("unknown", prog["name"])
        row = found.setdefault(key, {
            "id": key[0], "windows": 0, "pid": prog["pid"], "program": prog["cmd"] or prog["name"], "tree": hit["tree"],
            "cause": (rule or {}).get("cause", "No known cause matches."), "now": (rule or {}).get("now", ""),
            "fix": (rule or {}).get("fix", "Find the cause, then add it to fieldkit/hog/window_causes.yaml with a test."),
            "command": (rule or {}).get("command", "fieldkit hog churn trace --secs 30").replace("{tree}", hit["tree"] or ".")})
        row["windows"] += 1
    return sorted(found.values(), key=lambda r: -r["windows"])


class Guard:
    """Watch the windows opened below one process while it works; at the `limit`-th one call `halt(pid)` once.

        with Guard(pid, halt) as g: ...
        g.events, g.halted; g.others = the last windows that were not traced to `pid`, to say in a failure
    """

    def __init__(self, pid, halt, limit=FLASHING, watcher=watch):
        self.pid, self.halt, self.limit, self.watcher = pid, halt, limit, watcher
        self.events, self.halted, self._stop, self._thread = [], False, threading.Event(), None
        self.others = collections.deque(maxlen=5)

    def _window(self, ev):
        if not any(r["pid"] == self.pid for r in ev["chain"]):
            self.others.append(ev)                         # somebody else's window
            return
        self.events.append(ev)
        if len(self.events) >= self.limit and not self.halted:
            self.halted = True
            self.halt(self.pid)

    def __enter__(self):
        self._thread = threading.Thread(target=self.watcher, args=(float("inf"),), daemon=True,
                                        name="fieldkit-window-guard",       # method/cistall.py leaves its CPU out
                                        kwargs={"stop": self._stop, "on_window": self._window})
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(2)
        return False


def main(secs, as_json=False, watcher=watch):
    if sys.platform != "win32":
        print(json.dumps({"windows": 0, "causes": []}) if as_json else "windows: 0 (only Windows opens them)")
        return 0
    if not as_json:
        print(f"watching the screen for {secs:g} s; keep the problem going", flush=True)
    events = watcher(secs)
    found = diagnose(events)
    bad = len(events) >= FLASHING
    if as_json:
        print(json.dumps({"windows": len(events), "causes": found}, ensure_ascii=False))
        return 1 if bad else 0
    print(f"windows that opened by themselves: {len(events)}" + ("" if bad else f" (a problem from {FLASHING} on)"))
    for f in found if bad else []:
        print(f"{f['windows']}x  {f['id']}  PID {f['pid']}  {f['program'][:160]}")
        print(f"  cause: {f['cause']}")
        if f["now"]:
            print(f"  now:   {f['now']}  taskkill /PID {f['pid']} /T /F")
        print(f"  fix:   {f['fix']}")
    print("NEXT: " + (found[0]["command"] if bad else "nothing to repair; run it again while the windows flash"))
    return 1 if bad else 0
