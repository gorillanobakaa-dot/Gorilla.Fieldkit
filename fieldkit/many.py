# Version: 1.0.0 · updated 26-12-07
"""Run many commands in one console without overloading the computer.

    fieldkit many LIST.txt                              one command per line (- reads the list from stdin)
    fieldkit many --files LIST.txt -- PROG ARG {}       one command and many files: the files are grouped into as few
                                                        calls as the command line limit allows ({} = where they go; at
                                                        the end when it is left out)
    fieldkit many --files LIST.txt --one -- PROG {}     PROG takes one file only: one call per file
    ... --plan                                          show the calls, the workers and the ceilings; start nothing

WHY (2026-12-07): a background run started one process per file from a parent with no console. Windows gave each child
its own console: about 410 terminal windows, 1140 processes, 7 GB in the terminal program.

Everything here is fixed rules; no model is asked.
  console    one for the whole run, inherited by every command. Where there is none, one hidden console is made
             (fieldkit/proc.py). On Linux no terminal is opened.
  workers    plan_workers(): processor cores, free memory, heat, other heavy jobs (fieldkit/admission.py). Read again
             every few seconds, so a run slows down while it runs. --workers N is a maximum, --sequential is 1.
  ceilings   processes alive, consoles, free memory, visible windows. At a ceiling nothing new starts; past it the
             command that caused it is stopped, by its container (fieldkit/core/contain.py), never anything else. A
             visible window stops the command that opened it at once.
  guards     each command is judged by the same hard lines and tool router as a command typed by an agent, before
             anything starts. Heavy work still needs `fieldkit guard -- fieldkit many ...`.
  results    one output file per command, results.jsonl, and a short summary. A failure never hides the others.

A line is a program and its words, not a shell script: no pipe, no redirect, no wildcard. For those name the shell in
the line (bash -c "...", cmd /c "..."), or write the line as a JSON list of words.

Exit: 0 every command ended with 0; 2 bad usage or refused, nothing started; 3 at least one failed, was stopped or was
not started; 130 interrupted (nothing is left running).
"""
import argparse
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from .core import contain

MAX_PROCS = 64                    # processes alive that this run started
MAX_CONSOLES = 3                  # console hosts this run owns
MEM_PER_WORKER = 400 * 2 ** 20    # free memory one more worker is expected to need
MAX_WORKERS = 16
TIMEOUT_S = 600.0
TICK_S = 0.25                     # how often a free place is looked for
CENSUS_S = 0.5                    # how often the processes, consoles and windows are counted
ADAPT_S = 5.0                     # how often heat, memory and other jobs are read again
GRACE_S = 5.0                     # over a ceiling for this long: the command that caused it is stopped
PARENT_SLACK_S = 0.01             # start-time rounding: a child is never started before its parent
ROOM_WAIT_S = 600.0               # nothing of ours runs and there is still no room: give up after this
LINE_LIMIT = {"win32": 30000, "other": 120000}    # characters; Windows allows 32767 and one Linux word 131072
BATCH_LIMIT = 8000                # a .cmd or .bat goes through cmd.exe (8191)
NESTED = "FIELDKIT_MANY"          # set for every command: a run inside a run uses one worker
_SHELL_SYNTAX = re.compile(r"[|;<>`]|&&|(?:^|\s)&(?:\s|$)|\$\(")
_BATCH_UNSAFE = re.compile(r"[&|<>^%\"!\r\n]")


class Usage(ValueError):
    """The list or the arguments cannot be run as they are."""


# ---- the calls ---------------------------------------------------------------------------------------------------
def parse_line(line, platform=None):
    """One line of the list -> the words of the command. A JSON list is taken as it is. On Windows a backslash is a
    path separator, never an escape."""
    win = (platform or sys.platform) == "win32"
    if line.startswith("["):
        try:
            words = json.loads(line)
        except ValueError as e:
            raise Usage(f"not a JSON list: {e}") from e
        if not words or not all(isinstance(w, str) for w in words):
            raise Usage("a JSON line is a list of words")
        return words
    bare = re.sub(r"\"[^\"]*\"|'[^']*'", "", line if win else re.sub(r"\\.", "", line))
    if _SHELL_SYNTAX.search(bare):
        raise Usage('shell syntax (| > < ; && $( ) in a line: name the shell, for example bash -c "..."')
    lex = shlex.shlex(line, posix=True, punctuation_chars=False)
    lex.whitespace_split, lex.commenters = True, ""
    if win:
        lex.escape = ""
    try:
        return list(lex)
    except ValueError as e:
        raise Usage(f"{e}") from e


def parse_commands(text, platform=None):
    """The list -> [words, ...]. Empty lines and lines that start with # are skipped."""
    out, bad = [], []
    for n, line in enumerate(text.lstrip("﻿").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            out.append(parse_line(line, platform))
        except Usage as e:
            bad.append(f"line {n}: {e}")
    if bad:
        raise Usage("; ".join(bad[:5]) + (f"; and {len(bad) - 5} more" if len(bad) > 5 else ""))
    return out


def parse_files(text):
    """One path per line, or separated by NUL. A path that starts with - gets ./ so no program reads it as an option."""
    text = text.lstrip("﻿")
    parts = text.split("\0") if "\0" in text else text.splitlines()
    files = [p.strip("\r\n") for p in parts if p.strip()]
    return ["./" + f if f.startswith("-") else f for f in files]


def line_limit(prog, platform=None):
    if (platform or sys.platform) != "win32":
        return LINE_LIMIT["other"]
    return BATCH_LIMIT if prog.lower().endswith((".cmd", ".bat")) else LINE_LIMIT["win32"]


def group_files(template, files, one=False, group=None, limit=None, platform=None):
    """One command and its files -> the fewest calls that fit the command line limit (and --group N). one=True: one
    file per call, and {} may stand inside a word."""
    if not template:
        raise Usage("no command after --")
    if one:
        if not any("{}" in w for w in template):
            template = [*template, "{}"]
        return [[w.replace("{}", f) for w in template] for f in files]
    if any("{}" in w and w != "{}" for w in template):
        raise Usage("{} inside a word is for one file per call: add --one")
    if template.count("{}") > 1:
        raise Usage("{} stands once in a grouped command")
    at = template.index("{}") if "{}" in template else len(template)
    head, tail = template[:at], template[at + 1:]
    limit = limit or line_limit(template[0], platform)
    base = len(subprocess.list2cmdline(head + tail)) + 2
    calls, now, size = [], [], base
    for f in files:
        need = len(subprocess.list2cmdline([f])) + 1 if (platform or sys.platform) == "win32" \
            else len(f.encode("utf-8", "surrogateescape")) + 1
        if now and (size + need > limit or (group and len(now) >= group)):
            calls.append(head + now + tail)
            now, size = [], base
        now.append(f)
        size += need
    if now:
        calls.append(head + now + tail)
    return calls


def resolve(words, which=shutil.which):
    """The program's full name where the system needs it (npm is npm.cmd on Windows). A word with a character cmd.exe
    would act on is refused for a .cmd or .bat program."""
    if sys.platform != "win32":
        return words
    exe = which(words[0]) or words[0]
    if exe.lower().endswith((".cmd", ".bat")) and (bad := [w for w in words[1:] if _BATCH_UNSAFE.search(w)]):
        raise Usage(f"{words[0]} is a batch file and cmd.exe would act on characters in {bad[0][:60]!r}")
    return [exe, *words[1:]]


def show(words):
    return subprocess.list2cmdline(words) if sys.platform == "win32" else shlex.join(words)


def refusal(words, cwd):
    """-> why the hard lines or the tool router refuse this command, or "". This door is not a way around them."""
    from .autopilot import hardlines, toolrouter
    from . import admission
    name = re.sub(r"(?i)\.exe$", "", re.split(r"[\\/]", words[0])[-1])
    for text in dict.fromkeys((show([name, *words[1:]]), show(words))):    # the bare name: a quoted path hides it
        decision, why = hardlines.decide("Bash", {"command": text}, cwd=cwd)
        if decision in ("deny", "ask"):
            return str(why or decision)
        r = toolrouter.route(text, cwd)
        if r is toolrouter.HEAVY_GUARD:
            if os.environ.get(admission.NESTED):
                continue                          # inside `fieldkit guard -- fieldkit many ...`: it holds the slot
            return "heavy work: run the whole list as fieldkit guard -- fieldkit many ..."
        if r:
            return toolrouter.message(r, text)
    return ""


# ---- how many at once --------------------------------------------------------------------------------------------
def plan_workers(cores, free, floor, temp_c=None, hot=None, heavy=0, asked=None):
    """-> how many commands may run now (pure). Cores give the start; each 400 MB above the memory floor carries one;
    another heavy job on the computer halves it; a hot processor leaves one."""
    n = min(MAX_WORKERS, max(1, int(cores)))
    n = min(n, max(1, int((free - floor) // MEM_PER_WORKER)))
    if heavy:
        n = max(1, n // 2)
    if temp_c is not None and hot is not None and temp_c >= hot:
        n = 1
    return min(n, asked) if asked else n


def memory():
    import psutil
    v = psutil.virtual_memory()
    return v.available, v.total


def floor_pct():
    """The free memory floor of the hog's own preflight (fieldkit/hog/thresholds.json), one number for both."""
    try:
        from . import hog
        return float(hog.config()["preflight_min_free_pct"])
    except Exception:  # noqa: BLE001 - unreadable thresholds: the packaged number
        return 10.0


def load_now():
    """-> {cores, temp_c, hot, heavy}: what else this computer is doing. A slot our own guard holds is not counted."""
    import psutil
    from . import admission
    mine = os.environ.get(admission.NESTED, "").split(":")[0]
    try:
        heavy = [h for h in admission.holders() if str(h.get("pid")) != mine]
        hot = admission.hot_line()
    except Exception:  # noqa: BLE001 - no gate here: nothing known to run
        heavy, hot = [], None
    return {"cores": psutil.cpu_count(logical=False) or psutil.cpu_count() or 1, "temp_c": admission.temperature(),
            "hot": hot, "heavy": len(heavy)}


# ---- what is alive -----------------------------------------------------------------------------------------------
def census(rows, seeds, mine, wins=None):
    """rows: {pid, ppid, name}; seeds: {command: pids known to be its own}; wins: {pid: visible windows}.
    -> {procs, consoles, windows, by: {command: {pids, hosts, windows}}} (pure). A console host is not a process of
    the command: it is counted as a console. mine: this process and the one that holds the shared console.
    A row's `created` (start time) decides parenthood: a process older than its "parent" is not its child. Windows
    keeps a dead parent's pid as ppid and reuses pids, so a new command with a recycled pid adopted old orphans and
    their windows: e2e-many on PR 1009 (2026-12-10) stopped an innocent `print(541)` for "a visible window" and saw
    131 processes under 2 workers."""
    from .hog.consoles import HOSTS
    wins = wins or {}
    kids, hosts = {}, set()
    born = {r["pid"]: r.get("created") for r in rows}
    for r in rows:
        mine_t, parent_t = r.get("created"), born.get(r["ppid"])
        if mine_t is not None and parent_t is not None and mine_t < parent_t - PARENT_SLACK_S:
            continue                                  # older than the pid it names: an orphan, not a child
        kids.setdefault(r["ppid"], []).append(r["pid"])
        if (r["name"] or "").lower() in HOSTS:
            hosts.add(r["pid"])
    alive = {r["pid"] for r in rows}
    by = {}
    for cmd, pids in seeds.items():
        seen, stack = set(), [p for p in pids if p in alive]
        while stack:
            p = stack.pop()
            if p not in seen:
                seen.add(p)
                stack += kids.get(p, ())
        by[cmd] = {"pids": seen - hosts, "hosts": seen & hosts, "windows": sum(wins.get(p, 0) for p in seen)}
    own = sum(1 for m in mine for p in kids.get(m, ()) if p in hosts)
    return {"procs": sum(len(b["pids"]) for b in by.values()), "by": by,
            "consoles": own + sum(len(b["hosts"]) for b in by.values()),
            "windows": sum(b["windows"] for b in by.values())}


def process_rows():
    return [{"pid": i["pid"], "ppid": i["ppid"], "name": i["name"], "created": i["create_time"]}
            for i in contain.process_table(["pid", "ppid", "name", "create_time"])]


class _Box(contain.Container):
    """A container whose members on Windows are read from the job object alone: the walk over every process of the
    computer would cost more than a short command does."""

    def _walk(self):
        if self.job and self.contained:
            return {p: c for p in self.job.pids() if (c := contain.ctime(p)) is not None}
        return super()._walk()


# ---- the run -----------------------------------------------------------------------------------------------------
class Run:
    def __init__(self, calls, out, cwd=None, workers=None, timeout=TIMEOUT_S, max_procs=MAX_PROCS,
                 max_consoles=MAX_CONSOLES, min_free_pct=None, say=None, load=load_now, mem=memory, rows=process_rows,
                 windows=None, clock=time.monotonic):
        from .hog import consoles
        self.calls, self.out, self.cwd = calls, Path(out), cwd or os.getcwd()
        self.asked, self.timeout = workers, timeout
        self.max_procs, self.max_consoles = min(max_procs, MAX_PROCS), min(max_consoles, MAX_CONSOLES)
        self.pct = max(floor_pct(), min_free_pct or 0)
        self.say = say or (lambda s: print(s, flush=True))
        self.load, self.mem, self.rows, self.clock = load, mem, rows, clock
        self.wins = windows or consoles.window_counts
        self.lock, self.wake = threading.Lock(), threading.Event()
        self.active, self.results, self.why = {}, {}, {}
        self.halt = False
        self.allowed = self.most = self.fewest = self.held = 0
        self.peak = {"running": 0, "procs": 0, "consoles": 0, "windows": 0}
        self.notes = []
        self._brake, self._over, self._term, self._hosts = None, {}, None, set()

    # -- room
    def floor(self, total):
        return total * self.pct / 100

    def adapt(self):
        free, total = self.mem()
        n = plan_workers(free=free, floor=self.floor(total), asked=self.asked, **self.load())
        if self._brake is not None:
            self._brake = None if self._brake >= n else self._brake + 1      # one more place per quiet interval
        n = n if self._brake is None else min(n, self._brake)
        self.allowed = n
        self.most, self.fewest = max(self.most, n), min(self.fewest or n, n)

    def brake(self, why):
        n = max(1, len(self.active) - 1)
        if self._brake is None or n < self._brake:
            self._brake = n
            self.allowed = min(self.allowed, n)
            self.fewest = min(self.fewest or n, n)
            self.note(f"ceiling: {why}; at most {n} at once now")

    def note(self, text):
        if len(self.notes) < 20:
            self.notes.append(text)
            self.say("MANY  " + text)

    def stop(self, i, why):
        """Stop one command of ours, with everything it started. Nothing else is ever touched."""
        with self.lock:
            box = self.active.get(i)
            if box is None or i in self.why:
                return
            self.why[i] = why
        box.kill(why)
        self.note(f"stopped command {i + 1} (pid {box.root}): {why}")

    def mine(self):
        from . import proc as fkproc
        holder = getattr(fkproc, "_holder", None)
        return {os.getpid()} | ({holder.pid} if holder else set())

    def look(self):
        """Count what is alive and act on it. -> True when a new command may start."""
        with self.lock:
            boxes = dict(self.active)
        seeds = {i: set(b.tracked) | set(b.job.pids() if b.job else ()) for i, b in boxes.items()}
        rows, wins = self.rows(), self.wins()
        c = census(rows, seeds, self.mine(), wins)
        for k in ("procs", "consoles", "windows"):
            self.peak[k] = max(self.peak[k], c[k])
        self._windows(rows, wins, c)
        free, total = self.mem()
        room = True
        for name, now, top, unit in (("processes", c["procs"], self.max_procs, "pids"),
                                     ("consoles", c["consoles"], self.max_consoles, "hosts")):
            if now < top or (name == "consoles" and now == top):
                self._over.pop(name, None)
                continue
            room = False
            if now == top:
                continue
            self.brake(f"{now} {name}, the limit is {top}")
            since = self._over.setdefault(name, self.clock())
            if (now > 2 * top or self.clock() - since >= GRACE_S) and c["by"]:
                worst = max(c["by"], key=lambda i: len(c["by"][i][unit]))
                self.stop(worst, f"{now} {name} alive, the limit is {top}")
                self._over.pop(name, None)
        if free < self.floor(total):
            room = False
            self.brake(f"{free / 2 ** 30:.1f} GB memory free, the floor is {self.floor(total) / 2 ** 30:.1f} GB")
            if free < self.floor(total) / 2 and boxes:
                self.stop(max(boxes), "memory almost gone")
        return room

    def _windows(self, rows, wins, c):
        """A visible window stops the command that opened it. Windows Terminal owns the windows of all programs, so
        there the sign is: one more terminal window together with a new console of one of our commands."""
        from .hog import consoles
        term = sum(consoles.terminal_windows(rows, wins).values())
        hosts = {h for b in c["by"].values() for h in b["hosts"]}
        grew = self._term is not None and term > self._term
        for i, b in c["by"].items():
            if b["windows"] or (grew and b["hosts"] - self._hosts):
                self.peak["windows"] = max(self.peak["windows"], 1)
                self.stop(i, "it opened a visible window")
        self._term, self._hosts = term, hosts

    # -- one command
    def _one(self, i, box):
        words = self.calls[i]
        path = self.out / f"{i + 1:05d}.txt"
        path.touch()
        env = dict(os.environ, **{NESTED: str(os.getpid())})
        try:
            o = box.run(words, cwd=self.cwd, env=env, stdout_path=str(path), merge=True, deadline_s=self.timeout, moving=True,
                        keep_tail=2000, on_tick=lambda: box.kill("stop") if self.halt else None)
            status, rc, secs, why = o.status, o.rc, o.seconds, o.why
            if status == "error":
                path.write_text(o.err + "\n", encoding="utf-8")
        except Exception as e:  # noqa: BLE001 - one command's trouble is its own result, never the end of the run
            status, rc, secs, why = "error", 127, 0.0, f"{type(e).__name__}: {e}"
        box.close()
        with self.lock:
            if i in self.why:
                status, why = "stopped", self.why[i]
            elif self.halt:
                status, why = "stopped", "interrupted"
            self.results[i] = {"n": i + 1, "status": status, "rc": rc, "seconds": round(secs, 3), "why": why,
                               "output": str(path), "command": show(words)}
            self.active.pop(i, None)
        self.wake.set()

    def start(self, i):
        box = _Box(f"many {i + 1}", self.timeout)
        with self.lock:
            self.active[i] = box
            self.peak["running"] = max(self.peak["running"], len(self.active))
        threading.Thread(target=self._one, args=(i, box), daemon=True).start()

    def stop_all(self):
        self.halt = True
        end = time.monotonic() + 30
        while time.monotonic() < end:
            with self.lock:
                boxes = list(self.active.values())
            if not boxes:
                return True
            for b in boxes:
                b.kill("interrupted")
            self.wake.clear()
            self.wake.wait(0.2)
        return False

    # -- all of them
    def go(self):
        """-> the report. Ctrl+C or a stop signal: every command is stopped first, then KeyboardInterrupt."""
        contain.enable_subreaper()
        self.out.mkdir(parents=True, exist_ok=True)
        t0 = self.clock()
        self.adapt()
        n, room, seen, read, dry = 0, self.look(), self.clock(), self.clock(), None
        interrupted = False
        try:
            while n < len(self.calls) or self.active:
                now = self.clock()
                if now - read >= ADAPT_S:
                    self.adapt()
                    read = now
                if now - seen >= CENSUS_S:
                    room, seen = self.look(), self.clock()
                while room and n < len(self.calls) and len(self.active) < self.allowed:
                    self.start(n)
                    n += 1
                if n < len(self.calls) and not self.active:
                    dry = dry or now
                    if now - dry >= ROOM_WAIT_S:
                        self.note(f"no room for {ROOM_WAIT_S:.0f} s; {len(self.calls) - n} commands were not started")
                        break
                else:
                    dry = None
                self.wake.wait(TICK_S)
                self.wake.clear()
        except KeyboardInterrupt:
            interrupted = True
            self.say("MANY  stopping what this run started")
        finally:
            clean = self.stop_all()
        for i in range(len(self.calls)):
            self.results.setdefault(i, {"n": i + 1, "status": "not-started", "rc": None, "seconds": 0.0, "why": "",
                                        "output": None, "command": show(self.calls[i])})
        rows = [self.results[i] for i in range(len(self.calls))]
        (self.out / "results.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                                encoding="utf-8")
        return {"commands": len(rows), "ok": sum(r["status"] == "ok" for r in rows), "interrupted": interrupted,
                "failed": [r for r in rows if r["status"] != "ok"], "seconds": round(self.clock() - t0, 1),
                "workers": {"most": self.most, "fewest": self.fewest}, "peak": self.peak, "notes": self.notes,
                "clean": clean, "results": str(self.out / "results.jsonl")}


def code(rep):
    return 130 if rep["interrupted"] else 0 if rep["ok"] == rep["commands"] else 3


def summary(rep, top=10):
    p, w = rep["peak"], rep["workers"]
    out = [f"MANY  {rep['commands']} commands: {rep['ok']} ok, {len(rep['failed'])} not ok, {rep['seconds']} s",
           f"  at once: {p['running']} at most (allowed {w['fewest']} to {w['most']}); alive at most {p['procs']} "
           f"processes, {p['consoles']} consoles, {p['windows']} visible windows"]
    for r in rep["failed"][:top]:
        what = f"exit {r['rc']}" if r["status"] == "fail" else r["status"]
        out.append(f"  {r['n']}: {what}, {r['seconds']} s: {r['command'][:100]}"
                   + (f" ({r['why'][:120]})" if r["why"] else "") + (f"  {r['output']}" if r["output"] else ""))
    if len(rep["failed"]) > top:
        out.append(f"  and {len(rep['failed']) - top} more in the results file")
    if not rep["clean"]:
        out.append("  WARNING: something this run started did not end within 30 s: fieldkit hog check")
    return out + [f"  results: {rep['results']}"]


def plan(run):
    """What a run would do, as data. Nothing is started."""
    run.adapt()
    free, total = run.mem()
    return {"calls": [show(c) for c in run.calls], "commands": len(run.calls), "workers": run.allowed,
            "timeout_s": run.timeout, "ceilings": {"processes": run.max_procs, "consoles": run.max_consoles,
                                                   "visible_windows": 0, "min_free_mb": int(run.floor(total) / 2 ** 20)},
            "free_mb": int(free / 2 ** 20)}


def plan_lines(p, top=10):
    c = p["ceilings"]
    out = [f"PLAN  {p['commands']} calls, {p['workers']} at once, stopped only after {p['timeout_s']:g} s without progress; nothing was started",
           f"  ceilings: {c['processes']} processes, {c['consoles']} consoles, {c['visible_windows']} visible windows, "
           f"{c['min_free_mb']} MB memory stays free ({p['free_mb']} MB free now)"]
    out += [f"  {i}: {x[:160]}{' ...' if len(x) > 160 else ''}" for i, x in enumerate(p["calls"][:top], 1)]
    return out + ([f"  and {len(p['calls']) - top} more"] if len(p["calls"]) > top else [])


# ---- the one hidden console --------------------------------------------------------------------------------------
def console():
    """One console for this process and everything it starts. Without one every command would get its own: refused."""
    if sys.platform == "win32":
        from . import proc as fkproc
        if not fkproc._shared_console():
            raise Usage("Windows gave no hidden console to share; nothing was started")


def run(calls, cwd=None, workers=None, timeout=TIMEOUT_S, out=None):
    """For Fieldkit's own code: run these commands (lists of words) under the same limits. -> the report. Quiet."""
    calls = [resolve([str(w) for w in c]) for c in calls]
    console()
    rep = Run(calls, out or new_out(), cwd, workers, timeout, say=lambda s: None).go()
    if rep["interrupted"]:
        raise KeyboardInterrupt
    return rep


def new_out():
    import secrets
    from . import scratch
    # pid + second alone collided: two runs in one process within a second (CI main red, 2026-12-19, test_who)
    return scratch.new(f"many-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}-{secrets.token_hex(2)}",
                       purpose="fieldkit many: output files")[0]


def read_out(rep, folder=None):
    """The caller has read every answer of `rep`: the folder goes (`folder`: the one new_out gave the caller, else the
    report's own). 2026-12-30: two checks of every push left one each, 7,509 folders in a week. Never raises."""
    from . import scratch
    try:
        scratch.clean([folder or Path(rep["results"]).parent], claim=True)
    except (OSError, ValueError) as e:                 # a held file stays for `fieldkit scratch clean --mine`
        print(f"many: {rep['results']} stays: {e}", file=sys.stderr)


# ---- the command -------------------------------------------------------------------------------------------------
def _read(name):
    if name == "-":
        return sys.stdin.buffer.read().decode("utf-8", "surrogateescape")
    try:
        return Path(name).read_text(encoding="utf-8", errors="surrogateescape")
    except OSError as e:
        raise Usage(f"cannot read {name}: {e.strerror}") from e


def parser():
    ap = argparse.ArgumentParser(prog="fieldkit many", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("list", nargs="?", help="the list of commands, one per line (- for stdin)")
    ap.add_argument("--files", metavar="LIST", help="a list of files, one per line (- for stdin), for the command after --")
    ap.add_argument("--one", action="store_true", help="the program takes one file only: one call per file")
    ap.add_argument("--group", type=int, metavar="N", help="at most N files per call")
    ap.add_argument("--sequential", action="store_true", help="one command after the other")
    ap.add_argument("--workers", type=int, metavar="N", help="at most N at once (fewer when the computer is busy)")
    ap.add_argument("--timeout", type=float, default=TIMEOUT_S, metavar="S", help="stop a command that makes no progress for this many seconds (600)")
    ap.add_argument("--max-procs", type=int, default=MAX_PROCS, metavar="N", help=f"lower the limit of {MAX_PROCS} processes")
    ap.add_argument("--min-free-pct", type=float, metavar="P", help="raise the share of memory that stays free")
    ap.add_argument("--out", metavar="DIR", help="where the output files go (default: a scratch folder)")
    ap.add_argument("--cwd", metavar="DIR", help="the folder the commands run in (default: this one)")
    ap.add_argument("--plan", action="store_true", help="show the calls, the workers and the ceilings; start nothing")
    ap.add_argument("--json", action="store_true", help="the report as JSON")
    return ap


def calls_of(a, cmd):
    if a.files:
        if a.list:
            raise Usage("give a list of commands, or --files with a command after --, not both")
        calls = group_files(resolve(cmd) if cmd else cmd, parse_files(_read(a.files)), a.one, a.group)
    elif a.list:
        if cmd:
            raise Usage("a command after -- needs --files LIST")
        calls = parse_commands(_read(a.list))
    else:
        raise Usage("give a list of commands (fieldkit many LIST.txt), or --files LIST.txt -- PROG {}")
    if not calls:
        raise Usage("the list is empty")
    return [resolve(c) for c in calls]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    i = argv.index("--") if "--" in argv else len(argv)
    ap = parser()
    a = ap.parse_args(argv[:i])
    for name, low in (("workers", 1), ("group", 1), ("timeout", 1), ("max_procs", 1)):
        if getattr(a, name) is not None and getattr(a, name) < low:
            ap.error(f"--{name.replace('_', '-')} is at least {low}")
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    cwd = os.path.abspath(a.cwd or os.getcwd())
    try:
        calls = calls_of(a, argv[i + 1:])
        bad = [f"command {n}: {why}" for n, c in enumerate(calls, 1) if (why := refusal(c, cwd))]
        if bad:
            raise Usage("\n  ".join([f"{len(bad)} of {len(calls)} commands are refused; nothing was started", *bad[:3]]))
        if not a.plan:
            console()
    except Usage as e:
        print(json.dumps({"error": str(e), "exit": 2}) if a.json else f"REFUSED: {e}")
        return 2
    workers = 1 if a.sequential or os.environ.get(NESTED) else a.workers
    quiet = (lambda s: None) if a.json else None
    r = Run(calls, a.out or "", cwd, workers, a.timeout, a.max_procs, min_free_pct=a.min_free_pct, say=quiet)
    if a.plan:
        p = plan(r)
        print(json.dumps(p, ensure_ascii=False) if a.json else "\n".join(plan_lines(p)))
        return 0
    r.out = Path(a.out or new_out())
    for name in ("SIGTERM", "SIGHUP", "SIGBREAK"):
        if hasattr(signal, name) and threading.current_thread() is threading.main_thread():
            signal.signal(getattr(signal, name), signal.default_int_handler)
    rep = r.go()
    print(json.dumps(rep, ensure_ascii=False) if a.json else "\n".join(summary(rep)))
    return code(rep)


if __name__ == "__main__":
    sys.exit(main())
