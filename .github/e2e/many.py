"""fieldkit many end to end: the real entry point, started from a process with no console (the 2026-12-07 fault), with
600 short commands and with 300 files. An observer outside the tool counts processes, consoles and windows. A control
run without the tool proves that the observer can see the fault."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import psutil

from fieldkit.hog import consoles

WIN = sys.platform == "win32"
PY = sys.executable
TMP = Path(tempfile.mkdtemp(prefix="fk-e2e-many-"))


class Observer(threading.Thread):
    """Everything below one process, every 50 ms: the most processes, console hosts and visible windows at once."""

    def __init__(self, pid):
        super().__init__(daemon=True)
        self.pid, self.end = pid, threading.Event()
        self.procs = self.hosts = self.windows = self.samples = 0

    def run(self):
        while not self.end.is_set():
            try:
                kids = psutil.Process(self.pid).children(recursive=True)
            except psutil.Error:
                break
            names = {}
            for k in kids:
                try:
                    names[k.pid] = k.name().lower()
                except psutil.Error:
                    pass
            hosts = [p for p, n in names.items() if n in consoles.HOSTS]
            wins = consoles.window_counts()
            self.procs = max(self.procs, len(names) - len(hosts))
            self.hosts = max(self.hosts, len(hosts))
            self.windows = max(self.windows, sum(wins.get(p, 0) for p in names))
            self.samples += 1
            time.sleep(0.05)


def start(args):
    """Start from a process with no console, as a hook or a background program does. -> (process, its output file)"""
    path = TMP / f"out-{time.time_ns()}.txt"
    flags = {"creationflags": 0x8} if WIN else {"start_new_session": True}       # DETACHED_PROCESS
    with open(path, "wb") as out:
        return subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, **flags), path


def watched(args, timeout=900):
    p, path = start(args)
    seen = Observer(p.pid)
    seen.start()
    rc = p.wait(timeout=timeout)
    seen.end.set()
    seen.join()
    print(f"exit {rc}; seen {seen.procs} processes, {seen.hosts} consoles, {seen.windows} windows in "
          f"{seen.samples} samples", flush=True)
    return rc, path.read_text(encoding="utf-8"), seen


def many(*args):
    print("many", " ".join(args)[:100], flush=True)
    return watched([PY, "-m", "fieldkit", "many", *args])


def report(text):
    try:
        return json.loads(text)
    except ValueError:
        raise AssertionError(f"not a report: {text[-2000:]}") from None


def lines(name, rows):
    f = TMP / name
    f.write_text("".join((json.dumps(r) if isinstance(r, list) else r) + "\n" for r in rows), encoding="utf-8")
    return str(f)


def script(name, text):
    f = TMP / name
    f.write_text(text, encoding="utf-8")
    return str(f)


def quiet(seen):
    assert seen.samples > 3, "the observer saw nothing"
    assert seen.windows == 0, f"{seen.windows} visible windows"
    assert seen.hosts <= 3, f"{seen.hosts} consoles"
    assert seen.procs <= 70, f"{seen.procs} processes"


def marked(mark):
    return [p.pid for p in psutil.process_iter(["cmdline"])
            if mark in " ".join(p.info["cmdline"] or []) and p.pid != os.getpid()]


SLEEP = script("sleep.py", "import sys, time\ntime.sleep(float(sys.argv[1]))\n")
SPAWN = script("spawn.py", "import subprocess, sys\n"
                           "n, secs, mark = sys.argv[1:]\n"
                           f"kids = [subprocess.Popen([sys.executable, {SLEEP!r}, secs, mark]) for _ in range(int(n))]\n"
                           "[k.wait() for k in kids]\n")
ADD = script("add.py", "import pathlib, sys\n"
                       "print(len(sys.argv) - 1, sum(int(pathlib.Path(a).read_text()) for a in sys.argv[1:]))\n")


def control():
    """The same starts without the tool. The observer must see the fault, or the tests below could not fail."""
    _, _, seen = watched([PY, SPAWN, "6", "4", "fk-control"])
    if WIN:
        assert seen.hosts > 3, "the control opened no consoles: this test could not fail"
    assert seen.procs >= 6


def six_hundred_commands():
    rows = [[PY, "-S", "-c", f"print({i}); raise SystemExit({7 if i in (5, 400) else 0})"] for i in range(600)]
    rc, text, seen = many(lines("600.txt", rows), "--json", "--out", str(TMP / "o600"))
    rep = report(text)
    quiet(seen)
    assert rc == 3 and rep["commands"] == 600 and rep["ok"] == 598, rep
    assert [(r["n"], r["rc"]) for r in rep["failed"]] == [(6, 7), (401, 7)], rep["failed"]
    got = [json.loads(x) for x in Path(rep["results"]).read_text(encoding="utf-8").splitlines()]
    assert [int(Path(r["output"]).read_text()) for r in got] == list(range(600))
    assert all(r["seconds"] > 0 for r in got)


def three_hundred_files():
    d = TMP / "some files"
    d.mkdir()
    for i in range(300):
        (d / f"file {i}.txt").write_text(str(i))
    names = lines("files.txt", [str(d / f"file {i}.txt") for i in range(300)])
    rc, text, seen = many("--files", names, "--json", "--out", str(TMP / "o300"), "--", PY, ADD, "{}")
    rep = report(text)
    quiet(seen)
    sums = [tuple(map(int, f.read_text().split())) for f in sorted((TMP / "o300").glob("0*.txt"))]
    assert rc == 0 and rep["commands"] <= 3 and [sum(x) for x in zip(*sums)] == [300, 44850], (rc, rep, sums)
    few = lines("files20.txt", [str(d / f"file {i}.txt") for i in range(20)])   # G19.58: --one starts one program per file: 20, not 300
    rc, text, seen = many("--files", few, "--one", "--json", "--", PY, ADD, "{}")
    quiet(seen)
    assert rc == 0 and report(text)["ok"] == 20, text


def process_ceiling():
    """The command that breaks the limit is stopped with its children; the others finish."""
    rows = [[PY, SPAWN, "40", "120", "fk-storm"], *[[PY, "-c", "print(1)"]] * 5]
    rc, text, _ = many(lines("storm.txt", rows), "--json", "--max-procs", "10")
    rep = report(text)
    assert rc == 3 and rep["ok"] == 5 and len(rep["failed"]) == 1, rep
    assert rep["failed"][0]["status"] == "stopped" and rep["failed"][0]["seconds"] < 60, rep
    assert not marked("fk-storm"), "the stopped command left children"


def timeout_per_command():
    rows = [[PY, SLEEP, "90"], [PY, "-c", "print(1)"]]
    rc, text, _ = many(lines("slow.txt", rows), "--json", "--timeout", "5")
    rep = report(text)
    assert rc == 3 and rep["ok"] == 1 and rep["failed"][0]["status"] == "timeout", rep


def a_visible_window_is_stopped():
    if not WIN:
        return
    opener = script("window.py", "import subprocess, sys\n"
                                 f"subprocess.Popen([sys.executable, {SLEEP!r}, '60'], creationflags=0x10).wait()\n")
    rc, text, seen = many(lines("window.txt", [[PY, opener], [PY, "-c", "print(1)"]]), "--json")
    rep = report(text)
    assert rc == 3 and rep["ok"] == 1 and "window" in rep["failed"][0]["why"], rep
    assert rep["failed"][0]["seconds"] < 30


def stopped_from_outside():
    """Ctrl+C on Linux, the end of the starting process on Windows: no child is left, grandchildren included."""
    p, path = start([PY, "-m", "fieldkit", "many", lines("long.txt", [[PY, SPAWN, "1", "300", "fk-left"]] * 8),
                     "--workers", "4"])
    end = time.time() + 60
    while not marked("fk-left") and time.time() < end:
        time.sleep(0.2)
    assert marked("fk-left"), path.read_text(encoding="utf-8")
    p.terminate() if WIN else p.send_signal(signal.SIGINT)
    rc = p.wait(timeout=60)
    end = time.time() + 20
    while (left := marked("fk-left")) and time.time() < end:
        time.sleep(0.2)
    assert not left, f"left running: {left}"
    assert WIN or rc == 130, rc


def hard_lines_hold():
    rc, text, _ = many(lines("push.txt", ["git push origin main"]))
    assert rc == 2 and "nothing was started" in text, text


for part in (control, six_hundred_commands, three_hundred_files, process_ceiling, timeout_per_command,
             a_visible_window_is_stopped, stopped_from_outside, hard_lines_hold):
    print(f"== {part.__name__}", flush=True)
    part()
print("many e2e: pass")
