"""Every compile job on this laptop runs guarded: the fan control must be cooling, and the thermal governor keeps the
CPU near thermal.build_target (67 -> about 70 C at most). Owner, 2026-10-13: "every time we start a compiling job,
coupled with the fan, that should keep this ultrathin Lenovo from cooking itself."

    fieldkit guard -- CMD ...        any build command (cargo build, go build, make, ...) under the guard
    guard(say, label)                the same for Fieldkit's own build stages (a context manager)

Owner, 2026-11-15: TPFanControl is NOT required (it shut the L15 down). Default thermal.fan_control "none": no fan check,
the governor still holds the temperature. Only with thermal.fan_control "tpfancontrol":
The fan check FAILS CLOSED on Windows: a build does not start while Gorilla TPFanControl (gorilla.4 or later) is not
running, its status file is not updating, or it is in a mode that does not cool for builds (BIOS, Smart, Manual).
The message says the one click that fixes it. On Linux the kernel's thermald does the governor's job; the fan check
is skipped there (no TPFanControl).
"""
import os
import subprocess
from fieldkit import proc as fkproc
from fieldkit.core import heldfile
import sys
import threading
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path

STATUS = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "TPFanControl" / "status.txt"
FRESH_S = 20.0                       # the engine writes every 5 s
COOLING_MODES = {4: "Gorilla", 5: "Compile"}
MODE_NAMES = {1: "BIOS", 2: "Smart", 3: "Manual", 4: "Gorilla", 5: "Compile"}


class BuildRefused(RuntimeError):
    pass


HOLD_SAY = "held: starts when the heat governor is up"


def _hold_dir(home=None):
    """G19.276: where a refused build is written down (state/build-holds, one small JSON file per build)."""
    from ..core import settings
    d = (Path(home) if home else settings.state_root(settings.ROOT) / "state") / "build-holds"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_hold(label, why, argv=None, cwd=None, home=None, now=None):
    """A refused build keeps its command, folder and reason, so a later pass can start it. -> the record's path."""
    import json
    rec = {"label": label, "why": why, "argv": list(argv if argv is not None else sys.argv), "cwd": str(cwd or os.getcwd()),
           "at": now or time.time(), "pid": os.getpid()}
    p = _hold_dir(home) / f"{''.join(c if c.isalnum() or c in '-_' else '-' for c in label)}.json"
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(rec), encoding="utf-8")
    heldfile.replace(tmp, p)
    return p


def held(home=None):
    """-> the written-down builds, oldest first; a record that cannot be read is skipped."""
    import json
    out = []
    for p in sorted(_hold_dir(home).glob("*.json")):
        try:
            out.append(dict(json.loads(p.read_text(encoding="utf-8")), path=str(p)))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda r: r.get("at", 0))


def ready(home=None, refusal_fn=None):
    """-> the held builds whose cause has passed (the governor is up and the fan status fresh). Each keeper pass asks
    this and starts them the normal way (`fieldkit emerge`). Reads only; nothing is started or deleted here."""
    from . import keeper
    if (refusal_fn or keeper.refusal)():
        return []
    ok, _msg = fan_check()
    return held(home) if ok and not (fan_lost() if sys.platform == "win32" else None) else []


def _refuse(label, why):
    """Write the hold, then raise the refusal with the one line that says it will start by itself."""
    try:
        write_hold(label, why)
    except OSError:
        pass
    raise BuildRefused(f"{why} ({HOLD_SAY})")


def read_status(path=STATUS):
    try:
        text = Path(path).read_text(encoding="ascii", errors="replace")
    except OSError:
        return None
    out = {}
    for kv in text.strip().split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            try:
                out[k] = int(v, 16) if v.lower().startswith("0x") else int(v)
            except ValueError:
                out[k] = v
    return out or None


def fan_program(local=None):
    """-> "none" or "tpfancontrol": fieldkit.local.json thermal.fan_control. Default "none" (owner, 2026-11-15: Gorilla
    TPFanControl shut the L15 down twice right after it started; the harness must not block builds on a program the
    owner does not use). With "none" the BIOS drives the fans and the thermal governor still holds the CPU near
    thermal.build_target; with "tpfancontrol" the old fail-closed check below applies."""
    from ..core import settings
    try:
        local = settings.local_settings() if local is None else local
        v = str((local.get("thermal") or {}).get("fan_control") or "none").strip().lower()
    except Exception:  # noqa: BLE001 - unreadable settings: the default
        v = "none"
    return v if v in ("none", "tpfancontrol") else "none"


def fan_check(path=STATUS, now=None, platform=sys.platform, local=None):
    """-> (ok, message). Pure apart from reading the settings and the status file."""
    if platform != "win32":
        return True, "fan check: not Windows (the kernel's thermald cools Linux builds)"
    if fan_program(local) == "none":
        return True, ("fan check: no fan-control program in use (thermal.fan_control none, owner 2026-11-15); the BIOS "
                      "drives the fans and the thermal governor holds the CPU near the build target")
    p = Path(path)
    if not p.is_file():
        return False, ("fan check: Gorilla TPFanControl is not running, or is older than gorilla.4 (no status file "
                       f"at {p}). Start it (Start menu: Gorilla TPFanControl), then build again.")
    age = (now or time.time()) - p.stat().st_mtime
    if age > FRESH_S:
        return False, (f"fan check: the fan control's status has not changed for {age:.0f} s: it is not running. "
                       "Start Gorilla TPFanControl, then build again.")
    s = read_status(p) or {}
    mode = s.get("mode")
    if mode not in COOLING_MODES:
        return False, (f"fan check: the fan control is in {MODE_NAMES.get(mode, mode)} mode, which does not cool for "
                       "builds. In its window pick Compile (Firefox & kernel), then build again.")
    return True, (f"fan check: {COOLING_MODES[mode]} mode, fan 0x{s.get('fan', 0):02x}, CPU {s.get('cpu')} C")


def fan_lost(path=STATUS, now=None):
    """-> why nobody is driving the fan, or None. Only a FRESH status that says so counts (a cooling fault whose
    firmware handback the EC has not confirmed); a missing, stale or older-format status never stops anything, so
    thermal.fan_control "none" is unaffected."""
    try:
        age = (now or time.time()) - Path(path).stat().st_mtime
    except OSError:
        return None
    s = (read_status(path) or {}) if age <= FRESH_S else {}
    if s.get("fault") == 1 and s.get("bios_verified") == 0:
        return f"fan ownership unknown: the fan control could not hand back to the BIOS ({s.get('fault_reason')})"
    return None


class FanWatch(threading.Thread):
    """Stops the guarded job, and anything it starts afterwards, while fan_lost() holds."""

    def __init__(self, gov, kill, say, lost=fan_lost, interval=3.0):
        super().__init__(daemon=True)
        self.gov, self.kill, self.say, self.lost, self.interval = gov, kill, say, lost, interval
        self.halt = threading.Event()

    def check(self):
        why = self.lost()
        if why:
            if self.gov.verdict != why:
                self.say(f"  thermal: KILL: {why}")
            self.gov.verdict = why
            self.kill()

    def run(self):
        while not self.halt.wait(self.interval):
            self.check()


def kill_children(pid=None):
    """Stop every process this one started (the build), never this process or anything else."""
    pid = pid or os.getpid()
    if sys.platform == "win32":
        ps = (f"function k($p) {{ Get-CimInstance Win32_Process -Filter \"ParentProcessId=$p\" | ForEach-Object "
              f"{{ k $_.ProcessId; Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }} }}; k {pid}")
        fkproc.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        fkproc.run(["pkill", "-TERM", "-P", str(pid)], capture_output=True)


@contextmanager
def guard(say=print, label="build", csv_dir=None, check_fan=True, sensor=None, slot=True):
    """Fan check (fail closed), then the governor around the block. Yields the governor (verdict, peak). `slot` False:
    no admission slot (a git commit: its hook guards its own tests and would queue behind the slot its parent holds)."""
    from ..core import preflight
    from .. import admission
    # 2026-10-26: the ONE run guard around every guarded build: the preflight first (idle models unloaded, orphans
    # stopped, the free-RAM floor), the RAM/temperature sampler during it, one end line after it. Stage O4: a slot of
    # the machine-wide gate first (fieldkit/admission.py), so a build waits its turn beside a suite or a mutate
    try:
        with (admission.admitted("build", label, say=say) if slot else nullcontext()), preflight.guard(label, "build", say) as rg:
            with _fan_and_governor(say, label, csv_dir, check_fan, sensor, rg) as gov:
                yield gov
    except preflight.Refused as e:
        raise BuildRefused(f"preflight: {e}") from e


@contextmanager
def _fan_and_governor(say, label, csv_dir, check_fan, sensor, rg):
    """The fan first (Compile mode for the job, put back by the last one out), the governor second."""
    from . import fanmode
    with fanmode.job(label, say):
        with _governor(say, label, csv_dir, check_fan, sensor, rg) as gov:
            yield gov

@contextmanager
def _governor(say, label, csv_dir, check_fan, sensor, rg):
    from . import governor as gv
    if check_fan:
        ok, msg = fan_check()
        say("  " + msg)
        if not ok:
            _refuse(label, msg)
    why = fan_lost() if sys.platform == "win32" else None
    if why:
        _refuse(label, why)
    from . import keeper
    why = keeper.refusal()                                # 2026-11-02: no heavy job while the machine governor is down
    if why:
        _refuse(label, why)
    from . import brake
    if sys.platform != "win32":
        # R11 (VAIO, 2026-11-03): the machine governor's brake pauses the children of every registered hold; without
        # one here a guarded job on Linux was never paused. The Linux governor is the keeper's, not this block's.
        with brake.hold(label, say=say):
            yield None
        return
    from ..buildh import buildrun
    if sensor is None:
        name, fn, surface = buildrun.thermal_sensor(say, plan_cap=False)
        if fn is None:
            raise BuildRefused("no CPU temperature source responds to load (fieldkit thermal prove): not building blind")
    else:
        fn, surface = sensor, False
    csv_path = Path(csv_dir) / f"thermal-{label}-{time.strftime('%Y%m%d-%H%M%S')}.csv" if csv_dir else None
    target = gv.build_target()
    # 2026-10-28 (three cutoffs in 28 h, 439/408 powercfg resets a day): this governor watches only. It never
    # writes PROCTHROTTLEMAX; past the kill line it stops the job's children. Heavy work goes to the VAIO.
    with brake.hold(label, say=say):
        say(f"  governor: watch only (target {target:.0f} C); past the kill line the job is stopped; the power plan is "
            "never changed")
        gov = gv.Governor(fn, target_c=target, interval=3.0, kill=lambda why: kill_children(),
                          on_event=lambda m: None if "thermal: cap" in m else say(m), csv_path=csv_path,
                          set_cap=lambda pct: True, read_cap=lambda: 100, dead_check=not surface)
        gov.start()
        watch = FanWatch(gov, kill_children, say)
        watch.start()
        if rg is not None:
            rg.governor = gov                             # the end line counts the seconds the cap was under 100%
        try:
            yield gov
        finally:
            watch.halt.set()
            watch.join(timeout=15)
            gov.stop()
            gov.join(timeout=15)
            say(f"  governor stopped: peak {gov.peak} C" + (f"; {gov.verdict}" if gov.verdict else ""))


#: a file the guard writes its own lines to instead of stderr (the link worker sets it for a run job, so the job's
#: log holds the command's output alone and its evidence keeps the pytest summary ahead of the guard's report)
GUARD_LOG = "FIELDKIT_GUARD_LOG"


def _err(line):
    print(line, file=sys.stderr, flush=True)


def _sayer(env=None):
    path = (os.environ if env is None else env).get(GUARD_LOG)
    if not path:
        return _err

    def say(line):
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            _err(line)
    return say


def rerun_if_paused(fn, ok, say, gov=None, folder=None, clock=time.time):
    """Paused is not failed (owner, 2026-12-12; idea I-85): a step with a wall-clock timeout that fails while the
    governor had its jobs paused is run once more, reason "paused by the governor". -> fn()'s last result. The
    first failure is not counted as a red; the second result stands. A job the governor stopped is not re-run."""
    from . import brake
    t0 = clock()
    res = fn()
    if ok(res) or (gov is not None and gov.verdict):
        return res
    p = brake.paused_seconds(t0, folder)
    if p <= 0:
        return res
    say(f"  failed while paused by the governor for {p:.0f} s: run once more (reason: paused by the governor, not counted as a failure)")
    return fn()

def is_commit(cmd):
    """True for `git [-C DIR|-c K=V|--opt]... commit ...`: the hook it starts runs the tests under the guard itself
    (2026-11-03 and 2026-11-08, I-18: the slot held here starved the hook's own, 2 held 1.5 h, 14 waiting)."""
    c = [Path(x).stem.lower() if i == 0 else x for i, x in enumerate(cmd)]
    if not c or c[0] != "git":
        return False
    i = 1
    while i < len(c) and c[i].startswith("-"):
        i += 2 if c[i] in ("-C", "-c") else 1
    return c[i:i + 1] == ["commit"]


def hook_step(pid=None):
    """-> the newest child process name of this process (the pre-commit hook step a commit is in), or ''."""
    try:
        import psutil
        kids = psutil.Process(pid or os.getpid()).children(recursive=True)
        return " > ".join(k.name() for k in sorted(kids, key=lambda k: k.create_time())[-3:])
    except Exception:  # noqa: BLE001 - a heartbeat never fails a command
        return ""


def start_heartbeat(say, cmd, every=60, step=None):
    """G15.4: while CMD runs, say every EVERY seconds that it still runs and which child step it is in, so a stuck
    pre-commit shows in the output file and is not silent. Never kills anything. -> the Event that stops it."""
    import threading
    import time
    stop = threading.Event()
    t0 = time.time()

    def beat():
        while not stop.wait(every):
            where = (step or hook_step)()
            say(f"  still running after {int(time.time() - t0)} s: {' '.join(cmd[:3])}"
                + (f" (in: {where})" if where else "") + " - nothing is killed")
    threading.Thread(target=beat, daemon=True).start()
    return stop


def run(cmd, cwd=None, say=None, check_fan=True):
    """fieldkit guard -- CMD: run CMD under the guard. -> exit code (2 when refused). The guard's own lines go to
    stderr: stdout is CMD's alone (2026-10-28, R4: `guard -- token-audit --json` gave invalid JSON); to the file
    FIELDKIT_GUARD_LOG names when it is set (not passed on to CMD). CMD gets the guard's standard handles explicitly
    (core/proc.std_handles: under pythonw.exe it got none, and its output was lost)."""
    from ..core.proc import std_handles
    say = say or _sayer()
    try:
        with guard(say, label=Path(cmd[0]).stem, check_fan=check_fan, slot=not is_commit(cmd)) as gov:
            env = {k: v for k, v in os.environ.items() if k != GUARD_LOG}
            beat = start_heartbeat(say, cmd)
            try:
                rc = rerun_if_paused(lambda: fkproc.run(cmd, cwd=cwd, env=env, **std_handles()).returncode,
                                     lambda r: r == 0, say, gov)
            finally:
                beat.set()
            if gov is not None and gov.verdict:
                say(f"  STOPPED by the governor: {gov.verdict}")
                return rc or 3
            return rc
    except BuildRefused as e:
        say(f"REFUSED: {e}")
        from .. import refusals                  # a refusal repeated becomes a defect row (plan R14)
        refusals.record("guard", str(e))
        return 2
