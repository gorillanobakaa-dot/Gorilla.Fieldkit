"""One machine-wide gate for heavy jobs: at most N at once on this computer, the rest wait their turn.

    fieldkit admit [--kind K] [--label L] [--wait S] -- CMD ...   run CMD when a slot is free (queued jobs wait,
                                                                  they never ask anyone); exit = CMD's exit
    fieldkit admit suite [--wait S] [--report F] [PATH ...]       the pytest suite of the current folder under the
                                                                  gate (what a placed test job runs on a worker)
    fieldkit admit status [--json]                                the slots, who holds them, who waits

Heavy jobs are the full test suite (pre-commit), fieldkit mutate, build stages and go test ./... (stage O4 of the
household orchestrator, local/PROJECT-MANDATE-PLAN.md section 19, ordered 2026-10-26). Every worktree and every
session of one user share the gate: it lives in ~/.fieldkit/admission (FIELDKIT_ADMISSION_HOME overrides), not in a
checkout.

A slot is a file held with an OS lock (fcntl on Linux and macOS, msvcrt on Windows). The lock dies with the process,
so a crashed job never keeps its slot and there is nothing stale to clean. Beside each lock file a small JSON says who
holds it (pid, kind, label, since) for the load report; it is advice only, the lock is the truth.

N: fieldkit.local.json admission.slots when set (1 to 16), else min(2, physical cores / 2, RAM GB / 4), at least 1.
While the CPU is at or above the build governor's target + 3 (about 70 C), one slot fewer is offered (never fewer
than one), so a hot computer starts nothing new beside its running job. No model is asked anything: zero tokens.

A job that only WAITS (for GitHub CI, for a person) does no heavy work, so it gives its slot back: `with resting(WHY):`
around the wait. The next job in the queue runs meanwhile; after the wait the job queues for a slot again. The slot
belongs to the process that took it (often a parent, `fieldkit guard`), so the waiter asks it through one small file
whose name says how far they are: rest-PID.ask -> .free (given back) -> .back (wanted again) -> gone (held again).

One turn is one test or proof run. A script with many of them under one `fieldkit guard` gives the slot back the same way
before its second, third, ... run when another job waits, and queues again behind it (G18.121).
"""
import json
import os
import subprocess
from fieldkit import proc as fkproc
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

KINDS = ("test", "mutate", "build", "go-test", "other")
MAX_SLOTS = 16
POLL_S = 2.0
SILENT_S = 30 * POLL_S                        # a waiter that has not looked for this long is passed (it keeps its place)
NESTED = "FIELDKIT_ADMITTED"                  # set while a slot is held; children inherit it
UNIT = "FIELDKIT_ADMITTED_UNIT"               # set while one test or proof run goes in a slot: nothing inside it takes turns
TURN_KINDS = ("test", "mutate")               # runs that do not need each other; the stages of one build belong together
GIVE_LOOKS = 30                               # looks (about 60 s) for the holder to give the slot back; then the run goes on in it


def home():
    return Path(os.environ.get("FIELDKIT_ADMISSION_HOME") or (Path.home() / ".fieldkit" / "admission"))


def _local():
    try:
        from .core import settings
        return settings.local_settings() or {}
    except Exception:  # noqa: BLE001 - no local settings: the defaults
        return {}


def _say_too_many(n):
    if n > MAX_SLOTS:
        print(f"ADMISSION  slots {n} is above the limit {MAX_SLOTS} (a slot is a lock file; more starve a small "
              f"computer): the default is used. Set a number from 1 to {MAX_SLOTS} in local settings.", file=sys.stderr)


def base_slots(local=None, cores=None, ram_gb=None):
    """-> N for this computer, before the temperature rule."""
    local = _local() if local is None else local
    try:
        n = int((local.get("admission") or {}).get("slots"))
        if 1 <= n <= MAX_SLOTS:
            return n
        _say_too_many(n)
    except (TypeError, ValueError):
        pass
    if cores is None or ram_gb is None:
        import psutil
        if cores is None:
            cores = psutil.cpu_count(logical=False) or psutil.cpu_count() or 1
        if ram_gb is None:
            ram_gb = psutil.virtual_memory().total / 2 ** 30
    return max(1, min(2, int(cores) // 2, int(ram_gb) // 4))


def hot_line(local=None):
    from .thermal import governor
    return governor.build_target(local) + 3.0


def temperature():
    """-> degrees C or None; the hog's own reading (fieldkit/hog/probe.py), never a guess."""
    try:
        from .hog import probe
        return probe.temp().get("c")
    except Exception:  # noqa: BLE001
        return None


def offered(base, temp_c, hot):
    """-> slots offered to a NEW job now: one fewer while hot, never fewer than one."""
    return max(1, base - 1) if temp_c is not None and temp_c >= hot else base


class _Slot:
    """One slot file, locked without blocking. `take` -> True when this process now holds it."""

    def __init__(self, i, root=None):
        self.i = i
        self.root = Path(root or home())
        self.path = self.root / f"slot-{i}.lock"
        self.info = self.root / f"slot-{i}.json"
        self.f = None

    def take(self):
        self.root.mkdir(parents=True, exist_ok=True)
        f = open(self.path, "a+b")
        try:
            if sys.platform == "win32":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        self.f = f
        return True

    def release(self):
        if self.f is None:
            return
        try:
            self.info.unlink(missing_ok=True)
        except OSError:
            pass
        try:
            if sys.platform == "win32":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_UN)
        finally:
            self.f.close()
            self.f = None


def try_take(n, kind="other", label="", root=None):
    """-> the slot this process now holds, or None when all `n` are taken."""
    for i in range(n):
        s = _Slot(i, root)
        if s.take():
            s.info.write_text(json.dumps({"pid": os.getpid(), "kind": kind, "label": label[:120],
                                          "since": time.strftime("%Y-%m-%d %H:%M:%S")}), encoding="utf-8")
            return s
    return None


def holders(root=None):
    """-> [{slot, pid, kind, label, since}] for every slot whose lock is held now (read without changing anything
    held: a free slot is taken for an instant and given back)."""
    root = Path(root or home())
    out = []
    for p in sorted(root.glob("slot-*.lock")) if root.is_dir() else []:
        try:
            i = int(p.stem.split("-", 1)[1])
        except ValueError:
            continue
        s = _Slot(i, root)
        if s.take():
            s.f.close()                       # free: close without unlinking anything, the lock goes with it
            s.f = None
            continue
        try:
            info = json.loads(s.info.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = {}
        out.append(dict(info, slot=i))
    return out


def _me():
    import psutil
    return f"{os.getpid()} {psutil.Process().create_time():.3f}"


def _lives(who):
    """Is the process that wrote `who` ("pid start-time") still the one running? A reused pid is not."""
    import psutil
    try:
        pid, born = who.split()
        return abs(psutil.Process(int(pid)).create_time() - float(born)) < 1
    except psutil.AccessDenied:
        return True
    except (ValueError, psutil.Error):
        return False


def _step(src, dst):
    """Rename one rest file; -> False when `src` is not there (the other side moved it first)."""
    for left in range(20, -1, -1):
        try:
            os.replace(src, dst)
            return True
        except FileNotFoundError:
            return False
        except PermissionError:               # Windows: the other side is reading it this instant
            if not left:
                raise
            time.sleep(0.05)


class _Keeper(threading.Thread):
    """Beside a held slot: gives it back while a job inside only waits, and queues for one again afterwards."""

    def __init__(self, slot, take, queue, root=None):
        super().__init__(daemon=True, name="admission-keeper")
        base = Path(root or home()) / f"rest-{os.getpid()}"
        self.ask, self.free, self.back = (base.with_suffix(x) for x in (".ask", ".free", ".back"))
        self.slot, self.take, self.queue, self.over = slot, take, queue, threading.Event()
        self.marker, self.fault = None, ""
        for p in (self.ask, self.free, self.back):    # left by a process that had this number and died hard: nobody
            try:                                      # inside this job can rest yet, so they are not its own
                p.unlink(missing_ok=True)
            except OSError:
                pass

    def _look(self):
        if self.slot:
            if self.ask.exists() and _step(self.ask, self.free):
                slot, self.slot = self.slot, None
                slot.release()
            elif self.back.exists():          # asked back while it is held: say so, the waiter never waits for nothing
                self.back.unlink(missing_ok=True)
            return
        if self.free.exists():
            try:
                if _lives(self.free.read_text(encoding="utf-8")):
                    return
            except OSError:
                return                        # moved to .back this instant: seen on the next look
        self.slot = self.take(self.marker)    # wanted again, or the waiter died: this job works on, so it queues
                                              # in its turn like any other job (take_in_turn)
        if self.slot:
            self._unmark()
            self.free.unlink(missing_ok=True)
            self.back.unlink(missing_ok=True)
        elif self.marker is None:
            self.marker = self.queue()        # the load report shows it queued

    def _unmark(self):
        if self.marker is not None:
            self.marker.unlink(missing_ok=True)
            self.marker = None

    def run(self):
        while not self.over.wait(POLL_S):
            try:
                self._look()
            except OSError:                   # a file busy for an instant: the next look settles it
                continue
            except Exception as e:            # anything else (a sensor read, a bad file): said once, the looks go on.
                if not self.fault:            # A keeper that ends here leaves the resting job waiting for ever
                    self.fault = f"{type(e).__name__}: {e}"
                    print(f"ADMISSION  the slot keeper met an error and goes on: {self.fault}", file=sys.stderr, flush=True)

    def end(self):
        self.over.set()
        self.join()
        self._unmark()
        for p in (self.ask, self.free, self.back):
            p.unlink(missing_ok=True)
        if self.slot:
            self.slot.release()


@contextmanager
def resting(why="", root=None, say=lambda s: print(s, flush=True), sleep=time.sleep):
    """Around a pure wait inside a heavy job: its slot goes to the next job, and is queued for again at the end.
    Outside a slot, or when another part of the same job rests already, it does nothing."""
    import psutil
    holder = os.environ.get(NESTED, "").split(":")[0]
    base = Path(root or home()) / f"rest-{holder}"
    ask, free, back = (base.with_suffix(x) for x in (".ask", ".free", ".back"))
    if not holder.isdigit() or any(p.exists() for p in (ask, free, back)):
        yield False
        return
    new = base.with_suffix(f".{os.getpid()}.new")
    new.write_text(_me(), encoding="utf-8")   # whole before it is seen: the holder never reads half a file
    _step(new, ask)
    say(f"ADMISSION  resting: only waiting{' for ' + why if why else ''}; the next heavy job may run meanwhile")
    try:
        yield True
    finally:
        try:
            ask.unlink()                      # never given back (a short wait, an older holder): it is still held
        except FileNotFoundError:
            if _step(free, back):
                while back.exists() and psutil.pid_exists(int(holder)):
                    sleep(POLL_S)
                say("ADMISSION  working again: the slot is held")


def _turn_files(holder, root=None):
    d = Path(root or home())
    return list(d.glob(f"turn-{holder}.*")) if d.is_dir() else []


def _clear_turns(root=None):
    """This process's own turn files: left by a dead process of the same number, or done with at the end of the slot."""
    for p in _turn_files(os.getpid(), root):
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass


def _begin_turns(kind, root):
    _clear_turns(root)
    if kind in TURN_KINDS:
        os.environ[UNIT] = "1"            # the holder is itself one run: what it starts inside is part of it


def _end_turns(kind, root):
    if kind in TURN_KINDS:
        os.environ.pop(UNIT, None)
    _clear_turns(root)


def _let_waiters_go(holder, root, say, sleep):
    """Give the slot of `holder` back and queue for it again at once: the jobs that wait now go first."""
    free = Path(root or home()) / f"rest-{holder}.free"
    with resting("its next turn, one test or proof run per turn", root, say, sleep) as asked:
        for _ in range(GIVE_LOOKS if asked else 0):
            if free.exists() or not waiting(root):   # the slot came back, or nobody waits any more: the waiter's own look ends it
                break
            sleep(POLL_S)


def _unit(kind, root, say, sleep):
    """One test or proof run inside a slot another process (or this one) holds.

    G18.121 (2026-12-23): a job put 77 proof plans in one script under one guard. It held the only slot for hours, at
    plan 4 after 38 minutes, while four jobs with one short proof each waited behind it. First come, first served is fair
    only when a turn is one run. The first run of a slot never gives way (the slot was just taken for it), and neither
    does one beside another run of the same slot (that one would go on without a slot)."""
    holder = os.environ.get(NESTED, "").split(":")[0]
    if kind not in TURN_KINDS or os.environ.get(UNIT) or not holder.isdigit():
        yield
        return
    base = Path(root or home())
    base.mkdir(parents=True, exist_ok=True)
    mine, done = base / f"turn-{holder}.{os.getpid()}.run", base / f"turn-{holder}.done"
    mine.write_text(_me(), encoding="utf-8")
    try:
        if done.exists() and waiting(root) and not _beside(mine, holder, root):
            _let_waiters_go(holder, root, say, sleep)
        os.environ[UNIT] = "1"
        yield
    finally:
        os.environ.pop(UNIT, None)
        done.touch()
        mine.unlink(missing_ok=True)


def _beside(mine, holder, root=None):
    """-> True when another run of the same slot is going now (its process lives)."""
    for p in _turn_files(holder, root):
        if p.suffix == ".run" and p.name != mine.name:
            try:
                if _lives(p.read_text(encoding="utf-8")):
                    return True
            except OSError:
                continue
    return False


def _waiting_path(root=None):
    return Path(root or home()) / "waiting"


def _mark_waiting(kind, label, root=None):
    d = _waiting_path(root)
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{os.getpid()}.json"
    p.write_text(json.dumps({"pid": os.getpid(), "kind": kind, "label": label[:120], "who": _me(), "t": time.time(),
                             "since": time.strftime("%Y-%m-%d %H:%M:%S")}), encoding="utf-8")
    return p


def ahead(mine=None, root=None, now=time.time, lives=_lives):
    """-> the queued jobs whose turn comes before this process's: first come, first served (G17.88, 2026-12-23: every
    waiter looked every 2 s and whoever looked first after a job ended took the slot, so a job that had just arrived went
    before one queued for 35 minutes, and with jobs arriving all day the first could wait without end). `mine`: this
    process's own marker; None when it has not queued yet, and then every waiter is ahead of it.
    Not waited for: a waiter whose process is gone (its start time is in the marker: a reused number is not it), one that
    has not looked for SILENT_S (stopped or hung: it is passed and keeps its place for when it looks again), and a marker
    with no start time, written by an older Fieldkit that takes whatever slot it finds."""
    d = _waiting_path(root)
    me, rows = None, []
    for p in d.glob("*.json") if d.is_dir() else []:
        try:
            w = json.loads(p.read_text(encoding="utf-8"))
            seen = p.stat().st_mtime
            key = (float(w["t"]), int(w["pid"]))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if mine is not None and p.name == Path(mine).name:
            me = key
        elif now() - seen <= SILENT_S and lives(str(w.get("who") or "")):
            rows.append((key, w))
    return [w for key, w in sorted(rows, key=lambda r: r[0]) if me is None or key < me]


def take_in_turn(marker, n, kind="other", label="", root=None):
    """try_take, never past a job that queued earlier. Each look also shows this waiter is still there (its marker's time)."""
    if marker is not None:
        try:
            os.utime(marker)
        except OSError:
            pass
    if ahead(marker, root):
        return None
    return try_take(n, kind, label, root)


def _number_reused(w, born):
    """G19.499 step 5: the marker's number now belongs to a program born AFTER the marker was written. Unread: False."""
    try:
        b = born(int(w.get("pid")))
        return b is not None and b > float(w["t"]) + 5
    except (OSError, ValueError, TypeError, KeyError):
        return False


def waiting(root=None, alive=None):
    """-> the jobs queued now; a marker whose process is gone is not counted (and is removed)."""
    import psutil
    from .core import proc as coreproc
    born = coreproc.create_time if alive is None else (lambda pid: None)   # a caller's own `alive` brings no real table
    alive = alive or psutil.pid_exists
    out = []
    d = _waiting_path(root)
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            w = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if alive(int(w.get("pid") or 0)) and not _number_reused(w, born):
            out.append(w)
        else:
            p.unlink(missing_ok=True)
    return out


def state(root=None, local=None, temp_c=None, base=None):
    """-> {slots, offered, held, free, holders, waiting, temp_c, hot}: what the load report says about the gate."""
    local = _local() if local is None else local
    base = base_slots(local) if base is None else base
    hot = hot_line(local)
    h = holders(root)
    off = offered(base, temp_c, hot)
    return {"slots": base, "offered": off, "held": len(h), "free": max(0, off - len(h)), "holders": h,
            "waiting": waiting(root), "temp_c": temp_c, "hot": hot}


@contextmanager
def admitted(kind="other", label="", wait=None, root=None, say=lambda s: print(s, flush=True), sleep=time.sleep, now=time.monotonic,
             temp_fn=temperature, local=None):
    """Hold one slot for the body. Queues (one line said, then silence) until a slot is offered; `wait` seconds
    at most (None: no limit), then TimeoutError. Never asks anyone. Inside a job that already holds a slot (NESTED in
    its environment: `fieldkit guard` around `admit suite`, a build stage inside a guarded build) nothing more is
    taken, so a job never waits on itself."""
    if os.environ.get(NESTED):
        yield from _unit(kind, root, say, sleep)
        return
    local = _local() if local is None else local
    base, hot = base_slots(local), hot_line(local)
    t0, marker, slot, keeper = now(), None, None, None
    try:
        while True:
            slot = take_in_turn(marker, offered(base, temp_fn(), hot), kind, label, root)
            if slot:
                break
            if marker is None:
                marker = _mark_waiting(kind, label, root)
                busy = ", ".join(f"{h.get('kind')} {h.get('label') or ''}".strip() for h in holders(root))
                first = len(ahead(marker, root))
                say(f"ADMISSION  queued: {kind} {label}".rstrip() + f" waits for a slot (held: {busy or 'hot CPU'})"
                    + (f"; {first} job(s) that came earlier go first" if first else ""))
            if wait is not None and now() - t0 >= wait:
                raise TimeoutError(f"no slot within {wait:g} s")
            sleep(POLL_S)
        if marker is not None:
            marker.unlink(missing_ok=True)
            marker = None
            say(f"ADMISSION  admitted after {now() - t0:.0f} s in the queue")
        os.environ[NESTED] = f"{os.getpid()}:{slot.i}"
        _begin_turns(kind, root)
        keeper = _Keeper(slot, lambda m: take_in_turn(m, offered(base, temp_fn(), hot), kind, label, root),
                         lambda: _mark_waiting(kind, label, root), root)
        keeper.start()
        yield slot
    finally:
        if marker is not None:
            marker.unlink(missing_ok=True)
        if slot:
            os.environ.pop(NESTED, None)
            _end_turns(kind, root)
            keeper.end() if keeper else slot.release()


def run(cmd, kind="other", label="", wait=None, root=None, call=fkproc.call, cwd=None):
    """-> CMD's exit code, run inside one slot; 75 (EX_TEMPFAIL) when `wait` ran out with no slot. CMD gets this
    process's standard handles explicitly (core/proc.std_handles: under pythonw it would get none and die silent)."""
    from .core.proc import std_handles
    try:
        with admitted(kind, label or " ".join(cmd)[:80], wait, root):
            return call(cmd, cwd=cwd, **std_handles()) if cwd else call(cmd, **std_handles())
    except TimeoutError as e:
        print(f"ADMISSION  NOT RUN: {e}; nothing was started\n"
              "NEXT: run the same command again without --wait (it then queues until a slot is free); "
              "`fieldkit admit status` shows who holds the slots and who waits")
        return 75


def suite_cmd(paths=(), basetemp=None, report=None):
    """The pytest suite of the current folder (a placed job's tree copy). Paths are relative and inside it. report: a
    JUnit XML file pytest writes (relative, inside the tree), the evidence an offloaded suite sends back."""
    for p in [*paths, *([report] if report else [])]:
        if os.path.isabs(p) or ".." in Path(p).parts or p.startswith("-"):
            raise ValueError(f"{p!r}: a suite path is relative, inside the tree, and not an option")
    bt = basetemp or tempfile.mkdtemp(prefix="fk-admit-suite-")
    return [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--basetemp", bt, "-rf",
            *(["--junitxml", report] if report else []), *paths]


def lines(st):
    out = [f"ADMISSION  {st['held']} of {st['offered']} slot(s) held ({st['slots']} on this computer"
           + (f"; {st['temp_c']:.0f} C >= {st['hot']:.0f} C, one fewer offered" if st["offered"] < st["slots"] else "")
           + f"), {len(st['waiting'])} waiting"]
    if st["held"] > st["offered"]:      # not a bug (2026-11-09): both slots were taken while cool, then it got hot
        out.append(f"  note: {st['held']} held but {st['offered']} offered - they started before the heat; "
                   "nothing new is admitted until the count is below the offer")
    out += [f"  slot {h['slot']}: {h.get('kind', '?')} {h.get('label', '')} (pid {h.get('pid')}, since {h.get('since')})"
            for h in st["holders"]]
    out += [f"  waiting: {w.get('kind')} {w.get('label', '')} (pid {w.get('pid')}, since {w.get('since')})"
            for w in st["waiting"]]
    return out


def main(argv=None):
    import argparse
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = []
    if "--" in argv:
        i = argv.index("--")
        argv, cmd = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(prog="fieldkit admit", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", nargs="?", choices=["status", "suite"])
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--kind", choices=KINDS, default="other")
    ap.add_argument("--label", default="")
    ap.add_argument("--wait", type=float, help="seconds to wait for a slot at most (default: as long as it takes)")
    ap.add_argument("--report", help="suite: a JUnit XML report pytest writes (relative, inside the folder)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.action == "status":
        st = state(temp_c=temperature())
        print(json.dumps(st, indent=1) if a.json else "\n".join(lines(st)))
        return 0
    if a.action == "suite":
        try:
            cmd = suite_cmd(a.paths, report=a.report)
        except ValueError as e:
            print(f"ADMISSION  NOT RUN: {e}")
            return 2
        return run(cmd, "test", a.label or f"suite {os.path.basename(os.getcwd())}", a.wait)
    if not cmd:
        print("usage: fieldkit admit [--kind K] [--label L] -- CMD ...   |   fieldkit admit suite|status")
        return 2
    return run(cmd, a.kind, a.label, a.wait)


if __name__ == "__main__":
    sys.exit(main())
