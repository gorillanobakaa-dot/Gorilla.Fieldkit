"""The always-on machine-wide governor: `fieldkit thermal watch --forever --target 67`, started at logon.

Crash 2026-10-27 ~17:10: the only governors were per command (`fieldkit guard`), so a privacy scan, Codex or a git
hook outside the guard heated the laptop with nothing braking, and between commands the cap went back to 100%. The
fan window said it in words ("also run fieldkit thermal watch --target 67"); nothing started it.

2026-11-02: it brakes again, without the power plan: its cap decisions pause and resume the guarded jobs' processes
(keeper.Brake), and `fieldkit thermal ensure` with the keeper task keeps it running. 2026-10-28: it no longer writes
PROCTHROTTLEMAX (owner, after three cutoffs in 28 h); it logs
readings and events. Before: one per computer (the lease in state/thermal/machine-governor.json). It owned PROCTHROTTLEMAX: the cap comes down above
target + 3 on the proven sensor, and while a guarded job holds (brake.holds) the ceiling is buildrun.SURFACE_CAP when
that sensor is only a surface reading. It never exits on its own: past the kill line it holds the floor and keeps
watching. Events go to state/thermal/watch-YYYY-MM-DD.log (pythonw has no console).
"""
import json
import time

from .. import standing
from . import brake, governor as gv


def _logger(folder=None):
    def say(msg):
        d = brake._dir() if folder is None else folder
        try:
            d.mkdir(parents=True, exist_ok=True)
            with open(d / f"watch-{time.strftime('%Y-%m-%d')}.log", "a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%H:%M:%S')} {str(msg).strip()}\n")
        except OSError:
            pass
        try:
            print(msg, flush=True)
        except (OSError, ValueError, AttributeError):
            pass                                          # pythonw: no stdout
    return say


NO_SENSOR_S = 6 * 3600              # a machine with no readable sensor is proven again after this long, not every 5 minutes


def _no_sensor_file(folder=None):
    return (brake._dir() if folder is None else folder) / "no-sensor.json"


def no_sensor_recent(folder=None, now=None):
    try:
        at = float(json.loads(_no_sensor_file(folder).read_text(encoding="utf-8"))["t"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return 0 <= (now or time.time()) - at < NO_SENSOR_S


def mark_no_sensor(folder=None, now=None):
    try:
        f = _no_sensor_file(folder)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"t": now or time.time()}), encoding="utf-8")
    except OSError:
        pass


CODE_EVERY = 100                    # ticks of 3 s: every 5 minutes a look whether its own code was replaced
STATUS_EVERY = 10                   # ticks of 3 s: a status line with the temperature every 30 s


def forever(target=None, say=None, sensor=None, ticks=None, sleep=time.sleep, folder=None, outdated=None, renew=None):
    """-> exit code. When an update replaced its code it ends and starts again (fieldkit/standing.py).
    `sensor` = (fn, surface) for tests; `ticks` ends the loop after that many lease writes."""
    say = say or _logger(folder)
    from ..buildh import buildrun
    if brake.machine_alive(folder):
        say("thermal watch: a machine governor already runs; not starting a second one")
        return 0
    target = gv.build_target() if target is None else float(target)
    import threading
    beat, proving = threading.Event(), sensor is None
    def _beat():                    # the sensor proof takes 60 s+ on a cold boot: the lease says "running" meanwhile
        while not beat.is_set():
            brake.lease_write(folder)
            beat.wait(3)
    if proving:
        brake.lease_write(folder)
        threading.Thread(target=_beat, daemon=True).start()
    if sensor is None:
        if no_sensor_recent(folder):                      # the keeper starts this every 5 min: the proof runs once in 6 h
            beat.set()
            brake.lease_clear(folder)
            return 3
        try:
            name, fn, surface = buildrun.thermal_sensor(say, plan_cap=False)
        finally:
            beat.set()
        if fn is None:
            say("thermal watch: no CPU temperature source responds to load; nothing to govern with")
            mark_no_sensor(folder)
            brake.lease_clear(folder)
            return 3
    else:
        (fn, surface), name = sensor, "test"
    ceiling = (lambda: buildrun.SURFACE_CAP if brake.holds(folder) else 100) if surface else None
    from .keeper import Brake
    lever = Brake(folder, say=say)                       # 2026-11-02: the lever pauses guarded jobs; never powercfg
    gov = gv.Governor(fn, target_c=target, interval=3.0, kill=None, on_event=say, ceiling=ceiling,
                      persistent=True, dead_check=not surface,
                      set_cap=lever, read_cap=lambda: 100)
    brake.lease_write(folder)
    say(f"thermal watch: watching {name} (target {target:.0f} C); the power plan is never changed")
    gov.start()
    n, started, old = 0, time.time(), False
    outdated, renew = outdated or standing.outdated, renew or standing.renew
    try:
        while gov.is_alive() and (ticks is None or n < ticks) and not old:
            brake.lease_write(folder, temp=gov.last_temp)
            lever.tick(gov.last_temp, target)
            brake.restore_stale_boost(folder, say=say)
            if n % STATUS_EVERY == 0 and gov.last_temp is not None:
                say(f"thermal watch: {name} {gov.last_temp:.1f} C (peak {gov.peak:.1f}), cap {gov.cap}%, "
                    f"{len(brake.holds(folder))} guarded job(s) held")
            n += 1
            old = n % CODE_EVERY == 0 and outdated(started)
            sleep(3)
    finally:
        gov.stop()
        gov.join(timeout=15)
        lever.resume()                                    # never leave a guarded job paused
        brake.lease_clear(folder)
        say(f"thermal watch: stopped, peak {gov.peak} C")
    if old:                                               # after the lease is free, so the new one may take it
        say(f"thermal watch: Fieldkit was updated; started again on the new code (pid {renew()})")
    return 0
