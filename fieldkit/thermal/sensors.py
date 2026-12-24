"""CPU temperature sources on Windows, ranked by PROOF, never by readability.

2026-10-02 05:28: the laptop reset mid-compile. The build governor read `\\_TZ.THM0`, a chassis ACPI zone with
1-kelvin steps, which sat at 41.85 C for 386 samples under a 12-thread load and then reported 401 K. Readable,
plausible, useless. Linux reads the die through coretemp/hwmon; Windows has no such API, so every source here must
be made to move under load before it is believed (prove_live), every build.

Sources, best first:
  tpfan_window  - TPFanControl (the owner's fork) reads the EC `cpu` sensor through PawnIO and shows it in its window;
                  the Status edit control is read with WM_GETTEXT, no elevation, live every call.
  tpfan_csv     - TPFanControl_csv.txt when Log2csv=1 in its ini (admin to enable).
  hwinfo        - HWiNFO's "reporting to Gadget" values in the registry (CPU Package), on any laptop running it.
  thermalzone   - the 'Thermal Zone Information' performance counter (chassis zones), via pdh.dll.
  msacpi        - MSAcpi_ThermalZoneTemperature (static on this ThinkPad).

Linux (2026-10-20): the die sensor the kernel already exposes, no PowerShell anywhere. `providers()` gives each
system only the sources that exist on it, so a Linux run never reaches a Windows reader:
  coretemp      - /sys/class/hwmon, driver coretemp (Intel) "Package id 0", or k10temp/zenpower (AMD) "Tctl"/"Tdie".
  x86_pkg_temp  - /sys/class/thermal zone of type x86_pkg_temp (Intel), when hwmon has no package label.
"""
import csv
import re
import subprocess
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path

from . import pdh

STATUS = re.compile(r"Switch:\s*(-?\d+)\s*.?\s*C\s*\(([^)]*)\)")
DUMMY_SENSOR = 140.0          # the EC publishes 148 on an unpopulated register; TPFanControl ignores it, so do we
TPFAN_DIR = Path(r"C:\Program Files\Gorilla TPFanControl")


def parse_status(text):
    """'Fan: 0x04 / Switch: 25° C (25; 0; 25; 0; 0; 25; 0; 148; 0; 1; 0; 0;)' -> (25.0, [25, 0, 25, ...]).
    The first number is the max TPFanControl itself acts on; the vector is every EC sensor."""
    m = STATUS.search(text or "")
    if not m:
        return None, []
    vec = [float(x) for x in re.findall(r"-?\d+", m.group(2))]
    return float(m.group(1)), vec


def _tpfan_window_text():
    """Every Edit control's text in the TPFanControl window, or [] when it is not running (user session only)."""
    if sys.platform != "win32":
        return []
    import ctypes
    import ctypes.wintypes as w
    u = ctypes.windll.user32
    hwnd = None
    cb = ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)

    def top(h, _):
        nonlocal hwnd
        n = u.GetWindowTextLengthW(h)
        b = ctypes.create_unicode_buffer(n + 1)
        u.GetWindowTextW(h, b, n + 1)
        if b.value.startswith("TPFanControl"):
            hwnd = h
            return False
        return True
    u.EnumWindows(cb(top), 0)
    if not hwnd:
        return []
    texts = []

    def child(c, _):
        n = u.SendMessageW(c, 0x000E, 0, 0)                 # WM_GETTEXTLENGTH
        b = ctypes.create_unicode_buffer(n + 1)
        u.SendMessageW(c, 0x000D, n + 1, b)                 # WM_GETTEXT
        if b.value:
            texts.append(b.value)
        return True
    u.EnumChildWindows(hwnd, cb(child), 0)
    return texts


def tpfan_window():
    """-> the EC cpu temperature TPFanControl acts on, or None."""
    for t in _tpfan_window_text():
        if t.startswith("Fan:") and "Switch:" in t:         # the Status edit, not the Log edit (which quotes old lines)
            temp, vec = parse_status(t)
            if temp is not None:
                # the Switch value is TPFanControl's own maximum over the sensors it does NOT ignore; the raw vector
                # carries constant placeholders (148 on an unpopulated register, a steady 66 on another) that must
                # not win. vec[0] is the EC `cpu` sensor: take the hotter of the two, never the placeholders.
                # ONLY the EC `cpu` sensor (vec[0]). TPFanControl's own Switch value is the max over sensors it does
                # not ignore, and sensor 11 (`pwr`) publishes a constant 66 whenever it reads at all - at 07:38 the
                # Switch said 66 with the cpu at 40, and the stage was fed 66 flat until it stopped the build.
                cpu = vec[0] if vec and 0 < vec[0] < DUMMY_SENSOR else None
                return cpu
    return None


STATUS_FILE = Path(r"C:\ProgramData\TPFanControl\status.txt")


def tpfan_status(path=None, max_age_s=30):
    """TPFanControl 2.5.1-gorilla.4's status file (engine side, every sample, atomic): `cpu=` from
    ts=..;mode=..;cpu=..;max=..;load=..;fan=0x..;rpm=.. - no window needed. None when absent, stale or unreadable."""
    import time as _t
    p = Path(path) if path else STATUS_FILE
    try:
        if _t.time() - p.stat().st_mtime > max_age_s:
            return None
        fields = dict(kv.split("=", 1) for kv in p.read_text(encoding="utf-8", errors="replace").strip().split(";") if "=" in kv)
        cpu = float(fields.get("cpu", -1))
        return cpu if 0 < cpu < DUMMY_SENSOR else None
    except (OSError, ValueError):
        return None


def fan_speed(path=None, hwmon="/sys/class/hwmon"):
    """The fan speed in RPM: TPFanControl's status file (`rpm=`), else the first non-zero Linux hwmon `fan*_input`.
    None when this computer does not report it (never a made-up number)."""
    import time as _t
    p = Path(path) if path else STATUS_FILE
    try:
        if _t.time() - p.stat().st_mtime <= 30:
            fields = dict(kv.split("=", 1) for kv in p.read_text(encoding="utf-8", errors="replace").strip().split(";") if "=" in kv)
            rpm = int(float(fields.get("rpm", 0)))
            if rpm > 0:
                return rpm
    except (OSError, ValueError):
        pass
    try:
        for f in sorted(Path(hwmon).glob("hwmon*/fan*_input")):
            rpm = int(f.read_text().strip())
            if rpm > 0:
                return rpm
    except (OSError, ValueError):
        pass
    return None


def tpfan_csv(path=None):
    """Last row of TPFanControl_csv.txt (Log2csv=1): the max of the sensor columns below DUMMY_SENSOR, or None."""
    p = Path(path) if path else TPFAN_DIR / "TPFanControl_csv.txt"
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    rows = [l for l in lines if l.strip()]
    if len(rows) < 2:
        return None
    vals = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", rows[-1].split(",", 1)[-1])]
    real = [v for v in vals if 0 < v < DUMMY_SENSOR]
    return max(real) if real else None


def _ps(cmd, timeout=60):
    """-> PowerShell's output, or "" when it gave none in time. 2026-11-02 13:2x: a Get-Counter call hung 60 s under
    load, TimeoutExpired killed the governor's thread and the guarded job ran with no governor; a reading that does
    not come is a missing reading (the governor's STALE_S rule handles it), never a dead governor."""
    if sys.platform != "win32":                  # PowerShell is a Windows reader; elsewhere there is no reading
        return ""
    try:
        r = _run_ps(cmd, timeout)
    except (subprocess.TimeoutExpired, OSError):
        return ""
    return (r.stdout or "").strip()


def _run_ps(cmd, timeout):
    return fkproc.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)


def thermalzone(read=None):
    """In-process through pdh.dll (2026-11-22): the PowerShell Get-Counter it replaced started ~600 console hosts an
    hour from `thermal watch --forever`. No PowerShell fallback: a failed read is a missing reading."""
    vals = (read or pdh.values)("\\Thermal Zone Information(*)\\Temperature")
    return round(max(vals) - 273.15, 2) if vals else None


def msacpi():
    try:
        return float(_ps("$z = Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction Stop | "
                         "ForEach-Object { ($_.CurrentTemperature/10)-273.15 } | Measure-Object -Maximum; [math]::Round($z.Maximum,1)"))
    except ValueError:
        return None


def _num(text):
    try:
        return float(str(text).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None


def parse_vsb(values):
    """HWiNFO's "reporting to Gadget" registry values (Sensor0, Label0, ValueRaw0 ...) -> the CPU Package
    temperature, the DTS reading when both are there; None without one."""
    cpu, dts, i = None, False, 0
    while f"Label{i}" in values:
        raw = _num(values.get(f"ValueRaw{i}"))
        if raw is not None and str(values.get(f"Label{i}", "")).strip() == "CPU Package":
            is_dts = str(values.get(f"Sensor{i}", "")).endswith(": DTS")
            if cpu is None or (is_dts and not dts):
                cpu, dts = raw, is_dts
        i += 1
    return cpu


def hwinfo():
    """HKCU\\Software\\HWiNFO64\\VSB, written by HWiNFO with "reporting to Gadget" on (no 12-hour limit, unlike its
    shared memory). From the academic harness's laptop (a Dell whose fans Windows cannot read, 2026-10-05). A process
    started by Task Scheduler does not see these values (2026-10-09): start the reader from the desktop session."""
    if sys.platform != "win32":
        return None
    try:
        import winreg
        values = {}
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\HWiNFO64\VSB") as key:
            i = 0
            while True:
                try:
                    name, data, _ = winreg.EnumValue(key, i)
                except OSError:
                    break
                values[name] = data
                i += 1
        return parse_vsb(values)
    except OSError:
        return None


PROVIDERS = (("tpfan_status", tpfan_status), ("tpfan_window", tpfan_window), ("tpfan_csv", tpfan_csv),
             ("hwinfo", hwinfo), ("thermalzone", thermalzone), ("msacpi", msacpi))

HWMON = Path("/sys/class/hwmon")
THERMAL = Path("/sys/class/thermal")
PACKAGE_LABELS = {"coretemp": ("Package id 0",), "k10temp": ("Tctl", "Tdie"), "zenpower": ("Tdie", "Tctl")}


def _milli(path):
    try:
        return int(Path(path).read_text().strip()) / 1000.0
    except (OSError, ValueError):
        return None


def coretemp(root=None):
    """The CPU package temperature from hwmon (Linux): coretemp "Package id 0" (Intel), k10temp/zenpower (AMD)."""
    root = Path(root or HWMON)
    try:
        chips = sorted(root.iterdir())
    except OSError:
        return None
    for chip in chips:
        try:
            name = (chip / "name").read_text().strip()
        except OSError:
            continue
        for want in PACKAGE_LABELS.get(name, ()):
            for label in sorted(chip.glob("temp*_label")):
                try:
                    if label.read_text().strip() == want:
                        return _milli(label.with_name(label.name.replace("_label", "_input")))
                except OSError:
                    continue
    return None


def x86_pkg_temp(root=None):
    """The thermal zone of type x86_pkg_temp (Intel, Linux), for kernels whose hwmon carries no package label."""
    root = Path(root or THERMAL)
    for zone in sorted(root.glob("thermal_zone*")):
        try:
            if (zone / "type").read_text().strip() == "x86_pkg_temp":
                return _milli(zone / "temp")
        except OSError:
            continue
    return None


LINUX_PROVIDERS = (("coretemp", coretemp), ("x86_pkg_temp", x86_pkg_temp))


def providers(platform=None):
    """The sources that exist on this system: Windows readers on Windows, the kernel's on Linux, none elsewhere."""
    platform = platform or sys.platform
    if platform == "win32":
        return PROVIDERS
    if platform.startswith("linux"):
        return LINUX_PROVIDERS
    return ()


def perf_percent(read=None):
    """In-process through pdh.dll, two samples 1 s apart as Get-Counter takes them; no PowerShell, no console host."""
    vals = (read or pdh.values)("\\Processor Information(_Total)\\% Processor Performance", rate=True)
    return float(vals[0]) if vals else None


def _load(n):
    return [fkproc.Popen([sys.executable, "-m", "fieldkit.thermal.burn"]) for _ in range(n)]


def _stop_load(procs):
    """Kill AND collect: a killed child nobody wait()s for stays a zombie for as long as this process lives.
    (2026-11-13: `thermal watch --forever` held four defunct python children for 83 hours.)"""
    for p in procs:
        try:
            p.kill()
        except OSError:
            pass
    for p in procs:
        try:
            p.wait(timeout=5)
        except Exception:
            pass


DIE_RISE = 10.0       # a package sensor climbs this much within a minute of twelve busy threads; a skin sensor does not


def grade(idle, hi):
    """'die' when the load test rose >= DIE_RISE, else 'surface' (moves, but not the silicon: this L15 Gen 3's EC
    `cpu` value is replicated on three sensors and read 27 C during a compile)."""
    return "die" if hi - idle >= DIE_RISE else "surface"


PROOF_CEILING = 80.0  # the proof stops loading at this reading (2026-10-03 14:24: an unguarded proof reset the laptop)


def prove_live(fn, settle=8, samples=6, interval=2.0, rise=2.0, threads=None, load=_load, ceiling=PROOF_CEILING):
    """Saturate the cores and require the reading to RISE by `rise` degrees or move by that much. -> (ok, detail).
    A source that does not move while twelve threads spin is not watching the silicon. `detail` ends with the grade."""
    import os
    idle = fn()
    if idle is None:
        return False, "no reading"
    procs = load(threads or max(1, (os.cpu_count() or 4) // 2))      # half the threads: enough to move a live sensor
    seen = []
    try:
        waited = 0.0
        while waited < settle:                                     # watch the ceiling while settling too
            time.sleep(1.0)
            waited += 1.0
            t = fn()
            if t is not None and t >= ceiling:
                seen.append(t)
                break
        for _ in range(samples):
            if seen and seen[-1] >= ceiling:
                break                                              # hot enough: stop loading NOW
            t = fn()
            if t is not None:
                seen.append(t)
            time.sleep(interval)
    finally:
        _stop_load(procs)
    if not seen:
        return False, "no reading under load"
    hi, lo = max(seen), min(seen)
    detail = f"idle {idle:.1f} C, under load {lo:.1f}-{hi:.1f} C [{grade(idle, hi)} sensor]"
    if hi - idle >= rise or hi - lo >= rise:
        return True, detail
    return False, detail + f" - moved less than {rise:.0f} C: not a live CPU sensor"


def _proof_file():
    from . import brake
    return Path(brake._dir()) / "sensor.json"


def _boot():
    try:
        import psutil
        return float(psutil.boot_time())
    except Exception:  # noqa: BLE001 - no boot time: nothing is kept
        return None


def _proven_this_boot(name, path=None, boot=None):
    """The detail kept when this sensor was proven since the machine started, else None. A proof is about 20 s of full load
    (60 s more for a surface sensor): it is done once per boot, not once per build, watch and monitor."""
    import json
    now_boot = _boot() if boot is None else boot
    try:
        m = json.loads(Path(path or _proof_file()).read_text(encoding="utf-8"))
        if now_boot is not None and m["name"] == name and abs(float(m["boot"]) - now_boot) < 5:
            return str(m["detail"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _keep_proof(name, detail, path=None, boot=None):
    import json
    b = _boot() if boot is None else boot
    if b is None:
        return
    f = Path(path or _proof_file())
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"name": name, "detail": detail, "boot": b}), encoding="utf-8")
    except OSError:
        pass


def _prove(fn, kw):
    """One proof; a surface-looking sensor gets the longer second one. -> (ok, detail)."""
    ok, detail = prove_live(fn, **kw)
    if ok and "[surface sensor]" in detail:
        # a SLOW die-tracking sensor looks like skin in a 20-second test: the EC cpu value climbed only
        # 32 -> 38 C in that test yet reached 82 C in a real compile (2026-10-02 07:50). Give it a minute.
        ok2, detail2 = prove_live(fn, settle=45 if kw.get("settle", 8) else 0, samples=8, interval=kw.get("interval", 2.0),
                                  rise=kw.get("rise", 2.0), threads=kw.get("threads"), load=kw.get("load", _load))
        if ok2:
            detail = detail2 + " (after a 60 s load)"
    return ok, detail


def best(prove=True, **kw):
    """The first provider that reads and (when `prove`) moves under load. -> (name, fn, detail) or (None, None, why).
    A sensor proven since boot is not proven again (state/thermal/sensor.json); a caller that injects its own `load`
    always proves."""
    tried = []
    keep = "load" not in kw
    for name, fn in providers():
        if fn() is None:
            tried.append(f"{name}: no reading")
            continue
        if not prove:
            return name, fn, "not proven"
        kept = _proven_this_boot(name) if keep else None
        if kept:
            return name, fn, kept + " (proven earlier since boot)"
        ok, detail = _prove(fn, kw)
        tried.append(f"{name}: {detail}")
        if ok:
            if keep:
                _keep_proof(name, detail)
            return name, fn, detail
    return None, None, "; ".join(tried) or f"no CPU temperature source is known on this system ({sys.platform})"
