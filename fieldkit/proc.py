"""The one place fieldkit starts a child process (rules/CORE.md, owner order 2026-11-22).

On Windows a console program started by a process that has no console gets a new one, and Windows Terminal shows it as
a window. A child started detached has none, so every tool IT starts opens one: 410 windows on 2026-12-07. So there is
one console for a process and everything below it: children get no creation flag and inherit it; a process that has
none (a hook, a watcher, a scheduled task) makes one hidden console once and shares it. On Linux and macOS every
function is the plain `subprocess` call.

The enforcing test is `tests/test_no_console_spawn.py`: a raw `subprocess.run/Popen/...` outside this module fails CI
unless `fieldkit/proc_allow.yaml` lists it with a reason. Audit the live machine with `fieldkit hog consoles`.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time

from fieldkit.core import nowindow

DETACHED_PROCESS = 0x00000008
CREATE_NEW_CONSOLE = 0x00000010
CREATE_NO_WINDOW = 0x08000000
# A program that outlives us and starts others: one hidden console of its own, which everything below it shares.
# Never DETACHED_PROCESS for it: with no console, the python.exe of a virtual environment opens a window (2026-12-08).
BACKGROUND = CREATE_NO_WINDOW | 0x00000200  # CREATE_NEW_PROCESS_GROUP
_holder = None
_holder_lock = threading.Lock()


def _shared_console() -> bool:
    """True when this process has a console that children inherit; makes one hidden console once when it has none."""
    global _holder
    try:
        import ctypes
        kernel = ctypes.windll.kernel32
        if not kernel.GetConsoleCP():
            with _holder_lock:
                if not kernel.GetConsoleCP():
                    if _holder is None or _holder.poll() is not None:
                        # ends by itself when this process does: its input closes
                        _holder = subprocess.Popen(["cmd.exe", "/d", "/q", "/c", "pause"], stdin=subprocess.PIPE,
                                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                                   creationflags=CREATE_NO_WINDOW)
                    for _ in range(400):
                        if kernel.AttachConsole(_holder.pid):
                            break
                        time.sleep(0.005)
        if not kernel.GetConsoleCP():
            return False
    except (AttributeError, OSError, ValueError):  # no Windows API here (a test that fakes win32)
        return False
    nowindow.shared = True
    return True


def windowless_flags(flags=0) -> int:
    """`flags` for a raw start on Windows that opens no window: the child inherits our console, or gets a hidden one
    when there is none to share. A start that asks for its own console, or for none, is left as asked."""
    if flags & (CREATE_NEW_CONSOLE | DETACHED_PROCESS) or _shared_console():
        return flags
    return flags | CREATE_NO_WINDOW


def _same(stream, ours) -> bool:
    """`stream` writes where our own one does."""
    if stream is None or ours is None:
        return False
    try:
        return stream is ours or stream.fileno() == ours.fileno()
    except (AttributeError, OSError, ValueError):
        return False


started = 0           # children this process started through this module: a loop's cost names them (hog/registry.py)


GH_ZONE = "UTC"       # what a `gh` child on Windows is told its time zone is; Fieldkit reads gh's JSON, whose times are UTC


def _zoned(kw: dict, args=(), platform=None) -> dict:
    """kw of a `gh` child on Windows with TZ set, unless the caller or the person set one. Without it every `gh` starts
    `tzutil /g` to learn the zone: measured 2026-12-25 with `fieldkit who storm`, 5 reads started 19 `tzutil` (44
    programs in all) and with TZ set none (10 programs); a keeper round of 16 reads paid 36 of its 135 programs for it.
    Other systems read a file for the zone and start nothing: unchanged there."""
    from fieldkit import ghpace
    if (platform or sys.platform) != "win32" or not args or not ghpace.is_gh(args[0]):
        return kw
    env = kw.get("env") if kw.get("env") is not None else os.environ
    return kw if env.get("TZ") else {**kw, "env": {**env, "TZ": GH_ZONE}}


BREAKAWAY = 0x01000000                # CREATE_BREAKAWAY_FROM_JOB


def _counted() -> bool:
    """True in a loop that counts what its children cost (fieldkit/hog/registry.py count_children, Windows), and
    in work under the processor ceiling (fieldkit/core/ceiling.py): a program that outlives either must leave its group."""
    reg, top = sys.modules.get("fieldkit.hog.registry"), sys.modules.get("fieldkit.core.ceiling")
    return bool(reg and reg._KIDS.get("job") or top and top.on())


def _leaves(kw: dict, low: bool, counted: bool) -> dict:
    """kw of a daemon or a person's window (Windows). It must outlive us, so it leaves our kill-on-close job
    (core/lowprio.py); and it is no cost of the loop that started it, so it leaves that loop's count too.
    2026-12-25: a keeper round paid for the merge queue run it started (557 of 562 CPU-seconds were its programs')
    and rested an hour after each such round (G19.157)."""
    if not (low or counted):
        return kw
    return {**kw, "creationflags": (kw.get("creationflags", 0) or 0) | BREAKAWAY}


started_what = {}     # the same starts by program and its first words ("git rev-parse"): the cost line names them
WHAT_KEYS = 200       # names kept; a start with a name beyond them counts under "other" (bounded memory)
_WORD = re.compile(r"[a-z][a-z-]*")


def what_of(args):
    """-> the name a start is counted under: the program and its first two plain words ("git rev-parse", "gh pr view",
    "python fieldkit ship"). Flags, paths, numbers and names with capitals are left out. Never raises."""
    try:
        cmd = args[0] if args else ()
        words = [str(x) for x in (cmd if isinstance(cmd, (list, tuple)) else str(cmd).split())]
        prog = re.sub(r"\.exe$", "", re.split(r"[\\/]", words[0])[-1].lower())
        return " ".join([prog] + [w for w in words[1:] if _WORD.fullmatch(w)][:2])
    except Exception:  # noqa: BLE001 - counting never stops a start
        return "?"


def _count(args):
    k = what_of(args)
    k = k if k in started_what or len(started_what) < WHAT_KEYS else "other"
    started_what[k] = started_what.get(k, 0) + 1


_REAL = {}            # Windows: the real program behind a starter, looked for once per name in this process
BEHIND_A_STARTER = ("git", "gh")
ON_WINDOWS = os.name == "nt"      # the real system: a test may set sys.platform and only pretend


def real_git(which=None):
    """Git for Windows puts a small starter on PATH (cmd\\git.exe) that starts the real git.exe: two programs for each
    call. -> the real one beside that starter, or None (another layout: `git` is started by its name, as before)."""
    import shutil
    starter = os.path.dirname((which or shutil.which)("git") or "")
    if os.path.basename(starter).lower() != "cmd":
        return None
    for arch in ("mingw64", "clangarm64", "mingw32"):
        real = os.path.join(os.path.dirname(starter), arch, "bin", "git.exe")
        if os.path.isfile(real):
            return real
    return None


def real_gh(which=None):
    """scoop puts a starter on PATH (shims\\gh.exe) whose gh.shim file names the program it starts. -> that program,
    or None: no shim file, one that adds arguments, or a program that is not there."""
    import shutil
    shim = os.path.splitext((which or shutil.which)("gh") or "")[0] + ".shim"
    try:
        with open(shim, encoding="utf-8") as f:
            lines = [ln.partition("=") for ln in f.read(2000).splitlines() if ln.strip()]
    except (OSError, UnicodeDecodeError):
        return None
    if len(lines) != 1 or lines[0][0].strip() != "path":
        return None
    real = lines[0][2].strip().strip('"')
    return real if os.path.isfile(real) else None


def _real(name):
    if name not in _REAL:
        find = real_git if name == "git" else real_gh
        _REAL[name] = find() if ON_WINDOWS else None
    return _REAL[name]


def _one_program(kw: dict, args=()) -> dict:
    """kw of a `git` or `gh` child that is started as ONE program: the name in the command stays, the program run is
    the real one. A shell line, a path to the program and a caller's own `executable` are left alone."""
    argv = args[0] if args else None
    if not isinstance(argv, (list, tuple)) or not argv or kw.get("shell") or kw.get("executable"):
        return kw
    name = re.sub(r"\.exe$", "", str(argv[0]).lower())
    if name not in BEHIND_A_STARTER:
        return kw
    real = _real(name)
    return {**kw, "executable": real} if real else kw


def _told(kw: dict, args=()) -> dict:
    """kw of a `gh` child that is told its repository, so it starts no git of its own (fieldkit/ghrepo.py)."""
    from fieldkit import ghpace, ghrepo
    argv = args[0] if args else None
    return ghrepo.told(kw, argv) if isinstance(argv, (list, tuple)) and ghpace.is_gh(argv) else kw


def _in_our_console(kw: dict, args, ours) -> dict:
    """kw of a `pythonw` child whose output we read, started as the python.exe beside it: it then shares our hidden
    console. pythonw never takes its parent's console, so each one made its own (`cmd /c pause` and conhost.exe):
    2026-12-30, 6 pairs in one shipment. A detached child keeps pythonw. `ours`: there is a console to share and we
    read what the child says."""
    argv = args[0] if ours and args else None
    if kw.get("executable") or kw.get("shell") or not isinstance(argv, (list, tuple)) or not argv:
        return kw
    quiet = str(argv[0])
    shown = nowindow.console_python(quiet)
    return kw if shown == quiet else {**kw, "executable": shown}


def _prepare(kw: dict, args=()) -> dict:
    """kw for a child that shares our console (Windows); unchanged elsewhere. Every start passes here and is counted."""
    global started
    started += 1
    _count(args)
    kw = _zoned(kw, args)
    kw = _told(kw, args)
    if sys.platform != "win32":
        return kw
    kw = _one_program(kw, args)
    flags = kw.get("creationflags", 0) or 0
    if flags & (CREATE_NEW_CONSOLE | DETACHED_PROCESS) or flags & BACKGROUND == BACKGROUND:
        from fieldkit.core import lowprio
        return _leaves(kw, lowprio.active(), _counted())
    shared = _shared_console()
    out, err = kw.get("stdout"), kw.get("stderr")
    captured = kw.get("capture_output") or (out is not None and err is not None)
    # Our own streams, handed on while a person's console is open (`fk inbox`, `fieldkit find`): leave them alone.
    own = _same(out, sys.__stdout__) and _same(err, sys.__stderr__) and _has_console()
    kw = dict(kw)
    if not shared:
        kw["creationflags"] = flags | CREATE_NO_WINDOW
    kw = _in_our_console(kw, args, ours=all((shared, captured)))
    if captured and not own and kw.get("stdin") is None and "input" not in kw:
        kw["stdin"] = subprocess.DEVNULL
    return kw


def _text(kw: dict) -> dict:
    """Text mode decodes as UTF-8 with replacement unless the caller chose an encoding. Without it Python uses the
    locale code page (cp1252 on Windows), which has no byte 0x81: a git diff or log holding one killed `ship push`
    in subprocess's reader thread with UnicodeDecodeError 'charmap' (2026-11-23). Children here speak UTF-8."""
    if (kw.get("text") or kw.get("universal_newlines")) and kw.get("encoding") is None:
        kw = {**kw, "encoding": "utf-8"}
        kw.setdefault("errors", "replace")
    return kw


def _paced(a, kw=None):
    """Every `gh` child waits on the one machine-wide GitHub pace first (fieldkit.ghpace, P59). -> ghpace for a `gh` child,
    else None. A hold is waited for the caller's own limit at most (a hook, a screen, a program with a wall clock): no
    caller hangs, and none gets an error it never had to expect."""
    try:
        from fieldkit import ghpace
        argv = a[0] if a else None
        if not ghpace.is_gh(argv):
            return None
        most = (kw or {}).get("timeout")
        ghpace.wait(ghpace.kind(argv[1:]), most=most)
    except Exception:
        return None
    return ghpace


def _public(a, kw):
    """(a, kw) of a `gh` child with nothing private left in the text it publishes (core/publictext.py)."""
    from fieldkit import ghpace
    if not a or not ghpace.is_gh(a[0]):
        return a, kw
    from fieldkit.core import publictext
    before = kw.get("input")
    argv, said = publictext.clean(a[0], before)
    if said is not before:
        kw = {**kw, "input": said if kw.get("text") or kw.get("encoding") or kw.get("universal_newlines")
              or isinstance(said, bytes) else said.encode("utf-8")}
        kw.pop("stdin", None)
    return (argv, *a[1:]), kw


def _heard(pace, r):
    """GitHub refused this `gh` child for its burst limit: every other caller hears it from the one hold."""
    if pace and r.returncode and r.stderr:
        pace.refused(r.stderr if isinstance(r.stderr, str) else r.stderr.decode("utf-8", "replace"))
    return r


GIT_WAITER = 30.0     # under this many seconds the caller only waits for an answer (a hook, a screen) and may give up


def _slow_git(a, kw) -> bool:
    """A git command whose limit must not cut off work that still moves. A shorter limit stays a wall."""
    argv = a[0] if len(a) == 1 else None
    if not isinstance(argv, (list, tuple)) or not argv or (kw.get("timeout") or 0) < GIT_WAITER:
        return False
    return os.path.basename(str(argv[0])).lower() in ("git", "git.exe")


def _run_while_moving(args, sample=None, look=30.0, **kw):
    """subprocess.run for a git command, or for a caller that says `moving=True`: its `timeout` is how long it may make
    NO progress, not how long it may take.
    2026-12-22: `git checkout` of the update was killed after 60 seconds on a busy disk, again at every round; an old
    laptop's disk needs longer than that every time, and 132 places gave git such a limit. Nothing is measured before
    the first limit has passed, so a quick command costs nothing more."""
    sample = sample or progress
    limit, said, check = kw.pop("timeout", None), kw.pop("input", None), kw.pop("check", False)
    if kw.pop("capture_output", False):
        kw["stdout"] = kw["stderr"] = subprocess.PIPE
    if said is not None:
        kw["stdin"] = subprocess.PIPE
    with subprocess.Popen(args, **kw) as proc:
        wait, seen = limit, None
        while True:
            try:
                out, err = proc.communicate(said, timeout=wait)      # waiter: progress decides below
                break
            except subprocess.TimeoutExpired as e:
                now = sample(proc.pid)
                if seen is not None and now == seen:
                    kill_tree(proc.pid)
                    proc.kill()
                    proc.wait()
                    raise subprocess.TimeoutExpired(args, limit, output=e.output, stderr=e.stderr) from None
                # the first look has nothing to compare with: look again soon, then once per limit
                wait, seen, said = (min(look, limit) if seen is None else limit), now, None
            except BaseException:
                proc.kill()
                raise
    if check and proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, args, output=out, stderr=err)
    return subprocess.CompletedProcess(args, proc.returncode, out, err)


def run(*a, moving=False, **kw):
    """subprocess.run, windowless. `moving=True` is for work that may be slow (an install, a test, a conversion): it is
    stopped only after `timeout` seconds without any progress. A `gh` call keeps its limit: its pace is judged elsewhere.
    So a program that spins for ever is never stopped, and without psutil nothing is: progress cannot be measured."""
    a, kw = _public(a, kw)
    pace = _paced(a, kw)
    kw = _prepare(_text(kw), a)
    if _slow_git(a, kw) or moving and not pace:
        return _run_while_moving(a[0], **kw)
    try:
        return _heard(pace, subprocess.run(*a, **kw))
    except subprocess.CalledProcessError as e:         # check=True: the refusal is in the error, hear it there too
        _heard(pace, e)
        raise


def _screenless(kw: dict) -> dict:
    """A detached or null-output child has no screen: the pager is off for it by environment, whatever it detects."""
    nul = subprocess.DEVNULL
    detached = (kw.get("creationflags", 0) or 0) & (CREATE_NEW_CONSOLE | DETACHED_PROCESS) \
        or kw.get("start_new_session") or (kw.get("stdout") == nul and kw.get("stdin") in (None, nul))
    if not detached or (kw.get("creationflags", 0) or 0) & CREATE_NEW_CONSOLE:
        return kw
    return {**kw, "env": {**(kw.get("env") if kw.get("env") is not None else os.environ), "FIELDKIT_BUDGET": "off"}}


def Popen(*a, **kw):  # noqa: N802 - mirrors subprocess.Popen
    a, cleaned = _public(a, {})
    if "input" in cleaned:                                 # nobody here can hand the cleaned text to the child
        raise ValueError("a `gh` command that publishes a file with something private in it goes through proc.run")
    _paced(a)
    kw = _prepare(_text(_screenless(kw)), a)
    try:
        return subprocess.Popen(*a, **kw)
    except PermissionError:                                # a group that lets nobody leave: start it inside, never not at all
        if not (kw.get("creationflags", 0) or 0) & BREAKAWAY:
            raise
        return subprocess.Popen(*a, **{**kw, "creationflags": kw["creationflags"] & ~BREAKAWAY})


def check_output(*a, **kw):
    a, kw = _public(a, kw)
    _paced(a, kw)
    kw.pop("stdout", None)
    if sys.platform == "win32" and kw.get("stderr") is None and not _has_console():
        kw["stderr"] = subprocess.DEVNULL  # nobody can read an inherited stderr here anyway
    return subprocess.run(*a, **_prepare(_text({**kw, "stdout": subprocess.PIPE}), a), check=True).stdout


def _has_console() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.kernel32.GetConsoleWindow())
    except Exception:
        return True


def check_call(*a, **kw):
    a, kw = _public(a, kw)
    _paced(a, kw)
    if "input" in kw:                                      # the cleaned text of a file (core/publictext.py)
        return subprocess.run(*a, **_prepare(kw, a), check=True).returncode
    return subprocess.check_call(*a, **_prepare(kw, a))


def call(*a, **kw):
    _paced(a, kw)
    return subprocess.call(*a, **_prepare(kw, a))


def tree(pid) -> list:
    """-> [psutil.Process]: this process and every program below it, a parent before its children; [] when it is gone.
    Each child is compared with its OWN parent and is never older. Windows gives the number of a parent that ended to a
    new program, so `taskkill /T` and psutil's children(recursive=True), which looks at the age of the first process
    only, can both take the desktop for a job's child (2026-12-24: Explorer and the owner's apps closed)."""
    import psutil
    try:
        found = [psutil.Process(int(pid))]
    except psutil.Error:
        return []
    for p in found:                                    # it grows while it is read: one level after the other
        try:
            found += [c for c in p.children() if c not in found]
        except psutil.Error:
            pass
    return found


def kill_tree(pid) -> int:
    """Stop exactly this process and the programs below it (see `tree`), by PID, never by name. -> 0, also when the
    process was already gone."""
    try:
        import psutil
    except ImportError:                                # no ages to compare: this one process, never a guess at its children
        if sys.platform == "win32":
            return run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, text=True).returncode
        raise
    for p in reversed(tree(pid)):
        try:
            p.kill()
        except psutil.Error:
            pass
    return 0


def stop_using(folder, program="firefox") -> int:
    """Stop the copies of `program` that were started with exactly `folder` among their arguments (a profile made for
    this run), and what runs below them. A person's own browser has another profile and stays open. -> how many."""
    import psutil
    want, n = os.path.normcase(os.path.abspath(folder)), 0
    for p in psutil.process_iter(["name"]):
        if not (p.info["name"] or "").lower().startswith(program):
            continue
        try:
            mine = any(os.path.normcase(a) == want for a in p.cmdline())
        except psutil.Error:                           # another user's program, or one that has just ended
            continue
        if mine:
            kill_tree(p.pid)
            n += 1
    return n


IDLE_WINDOW = 120.0   # seconds with NO progress at all (no CPU, no bytes moved); never a wall on the whole run


def progress(pid) -> float:
    """CPU seconds plus megabytes read and written by a process and its children: any change is progress (a 5400 rpm
    disk or a slow download uses little CPU but moves bytes)."""
    try:
        import psutil
    except ImportError:
        return time.monotonic()   # cannot measure: every look counts as progress, so nothing is ever stopped
    total = 0.0
    try:
        root = psutil.Process(pid)
        for p in [root, *root.children(recursive=True)]:
            try:
                total += sum(p.cpu_times()[:2])
                io = p.io_counters()
                total += (getattr(io, "read_bytes", 0) + getattr(io, "write_bytes", 0)
                          + getattr(io, "other_bytes", 0)) / 1e6
            except (psutil.Error, AttributeError, NotImplementedError):
                continue
    except psutil.Error:
        pass
    return total


STAYS_OPEN = None     # the return code of a program that showed its screen and did not end: a server, a watch, a menu
WAITS = 0.05          # CPU seconds plus megabytes per second, over a whole idle window: below this it waits, it does not work
SCREEN_BYTES = 65536  # more text than a person reads: a program that prints on and on has shown what it has


def _lines(paths):
    """How many lines a program has shown. A clock or a counter that rewrites its own line (\\r) shows nothing new.
    Each file is opened again: a read, or a map on Windows, through the child's own handle moves the place where the
    child writes next."""
    n = 0
    for p in paths:
        with open(p, "rb") as f:
            text = f.read(SCREEN_BYTES)
        n += text.count(b"\n") + 1 if text else 0
    return n


def run_idle(args, idle=None, clock=time.monotonic, sample=progress, tick=1.0, screen=False, quiet=None, **kw):
    """Run a child until it ends; stop it ONLY after `idle` seconds with no progress at all (owner 2026-12-21: a 2010
    laptop with 4 GB and a slow network is slow, not dead). -> CompletedProcess with text output.
    Raises subprocess.TimeoutExpired(output="no progress") when it stopped moving.

    screen=True is for a reader of what a program SHOWS: a live program (a server, a watch) uses some CPU for ever, so it
    never counts as stuck and held a CI shard for 88 minutes (2026-12-22). Once it has shown text and no new line came for
    `idle` seconds, or it has shown SCREEN_BYTES, or it did next to nothing (WAITS) for a whole idle window, it is closed
    and comes back with returncode STAYS_OPEN: a loop that looks again every few seconds moves a little for ever. One that works and has shown nothing is left alone; quiet(args) is called once per
    idle window so a log can name it."""
    import tempfile
    idle = IDLE_WINDOW if idle is None else idle
    for k in ("stdout", "stderr", "capture_output", "text", "timeout"):
        kw.pop(k, None)
    enc, errs = kw.pop("encoding", "utf-8"), kw.pop("errors", "replace")
    with tempfile.TemporaryDirectory(prefix="fk-idle-", ignore_cleanup_errors=True) as box, \
            open(os.path.join(box, "out"), "w+b") as out, open(os.path.join(box, "err"), "w+b") as err:
        proc = Popen(args, stdout=out, stderr=err, **kw)
        seen, since = sample(proc.pid), clock()
        shown, lines, shown_at, said_at, moved = 0, 0, since, since, 0.0
        while proc.poll() is None:
            try:
                proc.wait(timeout=tick)          # waiter: one poll tick; progress decides
            except subprocess.TimeoutExpired:
                now, used = clock(), sample(proc.pid)
                size = os.fstat(out.fileno()).st_size + os.fstat(err.fileno()).st_size if screen else 0
                if size != shown:
                    shown, before, lines = size, lines, _lines((out.name, err.name))
                    shown_at = now if lines != before else shown_at
                moved += abs(used - seen)        # a child that ended takes its count away: that was work too
                window = screen and now - said_at >= idle
                waits = window and moved < WAITS * (now - said_at)
                if waits or shown and (now - shown_at >= idle or shown >= SCREEN_BYTES):
                    kill_tree(proc.pid)
                    proc.wait()
                    proc.returncode = STAYS_OPEN
                    break
                if window:
                    said_at, moved = now, 0.0
                    if quiet and not shown:
                        quiet(args)
                if used != seen:
                    seen, since = used, now
                elif now - since >= idle:
                    proc.kill()
                    proc.wait()
                    raise subprocess.TimeoutExpired(args, idle, output="no progress")
        out.seek(0)
        err.seek(0)
        return subprocess.CompletedProcess(args, proc.returncode, out.read().decode(enc or "utf-8", errs),
                                           err.read().decode(enc or "utf-8", errs))
