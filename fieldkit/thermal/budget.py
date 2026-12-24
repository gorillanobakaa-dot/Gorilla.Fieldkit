"""The heat budget: a new job waits while the computer is hot (heat emergency, owner 2026-12-11).

Temperature alone decides whenever it can be read (owner, 2026-12-13: 80% CPU at 58 °C is normal work). The CPU
load decides only where no sensor answers.

    fieldkit thermal budget [--json]      GO or WAIT, with the reason (fk heat)

`task start` (so the keeper's queue, restarts and fix jobs too) asks `gate(label)` before it launches anything. A WAIT
says so in one plain line and drops nothing: `task start` saves the job in the waiting list (lifecycle/waiting.py)
and the keeper starts it when this says GO. Work already running asks `heat_gate`: a measured temperature only.
Skipped inside pytest and with FIELDKIT_HEAT_BUDGET=0 (a test run must not wait for the weather).

Numbers: budget.yaml. Reading: the governor's lease (fresh), else TPFanControl's status file (Windows), else the kernel's
package sensor (Linux). Load: the mean of the CPU samples of the last window_s, kept in state/thermal/heat-load.json so
that a short-lived command sees a minute of history, not one instant."""
import json
import os
import sys
import time
from pathlib import Path
from ..core import heldfile
from fieldkit.core.settings import load_yaml

CFG = Path(__file__).with_name("budget.yaml")
GO, WAIT = "GO", "WAIT"


_YAML = {}   # path -> (mtime_ns, size, parsed): budget.yaml is parsed once until the file changes (G19.43)


def _read_yaml(path):
    path = Path(path)
    st = path.stat()
    key = (st.st_mtime_ns, st.st_size)
    hit = _YAML.get(str(path))
    if hit and hit[0] == key:
        return hit[1]
    cfg = load_yaml(path.read_text(encoding="utf-8")) or {}
    _YAML[str(path)] = (key, cfg)
    return cfg


def config(path=None, local=None):
    cfg = _read_yaml(path or CFG)
    try:
        from ..core import settings
        extra = local if local is not None else (settings.local_settings() or {}).get("heat_budget") or {}
    except Exception:  # noqa: BLE001 - no local file is the normal case
        extra = local or {}
    return {**cfg, **{k: v for k, v in extra.items() if k in cfg}}


def _folder():
    from . import brake
    return Path(brake._dir())


def temperature(max_age_s=30, now=None, folder=None, tpfan=None, linux=None):
    """-> (celsius or None, source). The first source that answers. `tpfan` / `linux`: readers for tests."""
    now = time.time() if now is None else now
    try:
        lease = json.loads((Path(folder) if folder else _folder()).joinpath("machine-governor.json").read_text(encoding="utf-8"))
        if "temp_c" in lease and now - float(lease["t"]) <= max_age_s:
            return float(lease["temp_c"]), "the governor"
    except (OSError, ValueError, KeyError, TypeError):
        pass
    from . import sensors
    if tpfan is None and linux is None:
        if sys.platform == "win32":
            tpfan = lambda: sensors.tpfan_status(max_age_s=max_age_s)
        elif sys.platform.startswith("linux"):
            readers = (("coretemp", sensors.coretemp), ("x86_pkg_temp", sensors.x86_pkg_temp))
        else:
            return None, ""
    if tpfan is not None:
        v = tpfan()
        return (v, "TPFanControl") if v is not None else (None, "")
    for name, fn in ((("the kernel sensor", linux),) if linux is not None else readers):
        v = fn()
        if v is not None:
            return v, name
    return None, ""


def load_pct(window_s=60, now=None, folder=None, sample=None):
    """-> the mean CPU % over the last window_s. Each call adds one sample to a small file, so a one-shot command still
    averages a minute of history; with no history yet it is the one fresh sample."""
    now = time.time() if now is None else now
    if sample is None:
        import psutil
        pct = psutil.cpu_percent(interval=0.25)
    else:
        pct = sample()
    f = (Path(folder) if folder else _folder()) / "heat-load.json"
    try:
        rows = [r for r in json.loads(f.read_text(encoding="utf-8")) if now - r[0] <= window_s]
    except (OSError, ValueError, TypeError):
        rows = []
    rows.append([now, float(pct)])
    rows = rows[-120:]
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(rows), encoding="utf-8")
        heldfile.replace_quiet(tmp, f)
    except OSError:
        pass
    return sum(r[1] for r in rows) / len(rows)


def decide(temp_c, load, cfg, waiting=False):
    """-> (GO|WAIT, one plain line). `waiting`: it was WAIT a moment ago, so only the lower resume line lets it go."""
    hot = cfg["resume_below_c"] if waiting else cfg["defer_above_c"]
    busy = cfg["resume_below_load_pct"] if waiting else cfg["defer_above_load_pct"]
    if temp_c is not None:                                   # a reading decides alone; load is only the stand-in
        return (WAIT, f"the computer is hot ({temp_c:.0f} °C)") if temp_c > hot else (GO, "")
    if load is not None and load > busy:
        return WAIT, f"the computer is busy ({load:.0f}% of the CPU over the last minute; no temperature sensor)"
    return GO, ""


def check(cfg=None, now=None, folder=None, **readers):
    """-> {"verdict", "why", "temp_c", "load_pct", "source", "note", ...}. Never raises."""
    cfg = cfg or config()
    now = time.time() if now is None else now
    folder = folder or _folder()
    sf = Path(folder) / "heat-state.json"
    try:
        waiting = bool(json.loads(sf.read_text(encoding="utf-8")).get("waiting"))
    except (OSError, ValueError, AttributeError):
        waiting = False
    try:
        t, src = temperature(cfg["sensor_max_age_s"], now, folder, readers.get("tpfan"), readers.get("linux"))
    except Exception:  # noqa: BLE001
        t, src = None, ""
    try:
        ld = load_pct(cfg["window_s"], now, folder, readers.get("sample"))
    except Exception:  # noqa: BLE001
        ld = None
    verdict, why = decide(t, ld, cfg, waiting)
    note = "" if t is not None else "no temperature sensor is readable here: the CPU load alone decides"
    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
        sf.write_text(json.dumps({"waiting": verdict == WAIT, "at": now}), encoding="utf-8")
    except OSError:
        pass
    return {"verdict": verdict, "why": why, "temp_c": t, "load_pct": None if ld is None else round(ld, 1),
            "source": src, "note": note, "defer_above_c": cfg["defer_above_c"], "defer_above_load_pct": cfg["defer_above_load_pct"],
            "resume_below_c": cfg["resume_below_c"], "resume_below_load_pct": cfg["resume_below_load_pct"]}


def skipped():
    return os.environ.get("FIELDKIT_HEAT_BUDGET") == "0" or bool(os.environ.get("PYTEST_CURRENT_TEST"))


def gate(label, **kw):
    """The line to say when the job must wait ("" = go). Never raises: a broken reader means GO."""
    if skipped():
        return ""
    try:
        cfg = config()
        if not cfg.get("enabled", True):
            return ""
        r = check(cfg, **kw)
    except Exception:  # noqa: BLE001
        return ""
    if r["verdict"] == GO:
        return ""
    return f"Job {label} waits: {r['why']}. It starts when it cools."


def heat_gate(label, **kw):
    """The same line for work that is already running: it pauses for a measured temperature only. Without a sensor the
    load stands in for the heat of a START; a running scan that waited for it waited for the other programs to finish,
    without end (a commit's privacy scan on a busy CI machine, 2026-12-23)."""
    try:
        known = temperature(config()["sensor_max_age_s"], tpfan=kw.get("tpfan"), linux=kw.get("linux"))[0] is not None
    except Exception:  # noqa: BLE001 - a broken reader means GO
        known = False
    return gate(label, **kw) if known else ""


def report_lines(r):
    temp = f"{r['temp_c']:.0f} °C ({r['source']})" if r["temp_c"] is not None else "not readable"
    out = [f"{r['verdict']}: " + (r["why"] if r["verdict"] == WAIT else "cool enough to start jobs"),
           f"  temperature: {temp}; CPU load over the last minute: {r['load_pct']}%",
           f"  a job waits above {r['defer_above_c']} °C and starts again below {r['resume_below_c']} °C; "
           f"only with no sensor: above {r['defer_above_load_pct']}% load, again below {r['resume_below_load_pct']}%"]
    if r["note"]:
        out.append("  " + r["note"])
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    r = check(config())
    if "--json" in argv:
        print(json.dumps(r))
    else:
        print("\n".join(report_lines(r)))
        print("NEXT: " + ("fine to start jobs" if r["verdict"] == GO else
                          "wait: the keeper starts the queued jobs when it cools; the numbers are in fieldkit/thermal/budget.yaml"))
    return 0 if r["verdict"] == GO else 3


if __name__ == "__main__":
    sys.exit(main())
