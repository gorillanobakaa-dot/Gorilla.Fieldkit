"""Environment scan + setup for a fresh computer.

`doctor` lists what the tool needs and what this computer has; `setup` installs the
missing Python packages, writes a default config, installs the background agent and
the Desktop button.
"""

from fieldkit import proc as fkproc
from fieldkit.core import nowindow
import importlib
import os
import platform
import shutil
import subprocess
import sys

from . import CONFIG_PATH, ROOT

# import name -> pip requirement (see requirements.txt)
PACKAGES = [
    ("requests", "requests>=2.31", True),
    ("psutil", "psutil>=5.9", True),
    ("win32gui", "pywin32>=306", True),
    ("samsungtvws", "samsungtvws>=2.6", False),
    ("websocket", "websocket-client>=1.6", False),
    ("winrt.windows.devices.enumeration", "winrt-Windows.Devices.Enumeration>=2.0", False),
    ("winrt.windows.devices.wifidirect", "winrt-Windows.Devices.WiFiDirect>=2.0", False),
    ("winrt.windows.foundation", "winrt-Windows.Foundation>=2.0", False),
    ("winrt.windows.foundation.collections", "winrt-Windows.Foundation.Collections>=2.0", False),
    ("winrt.windows.networking", "winrt-Windows.Networking>=2.0", False),
    ("winrt.system", "winrt-runtime>=2.0", False),
    ("PIL", "pillow>=10", False),
    ("tkinter", None, True),          # part of the python.org installer
]
# Windows programs the tool calls (all ship with Windows 10/11)
PROGRAMS = [("powershell.exe", True), ("pnputil.exe", True), ("DisplaySwitch.exe", True),
            ("schtasks.exe", True), ("netsh.exe", False), ("powercfg.exe", False),
            ("nvidia-smi.exe", False)] if sys.platform == "win32" else []


def _has_module(name):
    try:
        importlib.import_module(name)
        return True
    except Exception:
        return False


def _find_program(name):
    p = shutil.which(name)
    if p:
        return os.path.abspath(p)
    for d in (os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32"),
              r"C:\Program Files\NVIDIA Corporation\NVSMI"):
        c = os.path.join(d, name)
        if os.path.isfile(c):
            return c
    return None


def scan():
    """[(area, item, ok, required, detail)]"""
    rows = []
    win = sys.platform == "win32"
    rel = platform.release()
    rows.append(("system", "Windows 10/11", win and rel in ("10", "11"), True,
                 f"{platform.system()} {rel} ({platform.version()})"))
    rows.append(("system", "64-bit", platform.machine().endswith("64"), True, platform.machine()))
    rows.append(("python", "Python >= 3.9", sys.version_info >= (3, 9), True,
                 f"{sys.version.split()[0]} at {sys.executable}"))
    rows.append(("python", "isolated environment", sys.prefix != sys.base_prefix, False,
                 sys.prefix if sys.prefix != sys.base_prefix else "system Python (works, but not isolated)"))
    for mod, req, required in PACKAGES:
        rows.append(("package", req or mod, _has_module(mod), required, mod))
    if win:
        for prog, required in PROGRAMS:
            p = _find_program(prog)
            rows.append(("windows", prog, bool(p), required, p or "not found"))
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\Schedule") as k:
                rows.append(("windows", "Task Scheduler service", winreg.QueryValueEx(k, "Start")[0] in (2, 3), True,
                             "present"))
        except OSError:
            rows.append(("windows", "Task Scheduler service", False, True, "missing"))
    return rows


def missing_packages(rows=None):
    rows = rows or scan()
    return [r[1] for r in rows if r[0] == "package" and not r[2] and r[1] != "tkinter" and ">=" in r[1]]


def pip_install(reqs, log=print):
    if not reqs:
        return True
    log(f"installing: {' '.join(reqs)}")
    r = fkproc.run(nowindow.pip("install", "--disable-pip-version-check", *reqs),
                       capture_output=True, text=True)
    log(r.stdout[-800:] if r.returncode == 0 else r.stderr[-1500:])
    importlib.invalidate_caches()
    return r.returncode == 0


def print_scan(rows, log=print):
    ok_all = True
    for area, item, ok, required, detail in rows:
        mark = "OK " if ok else ("LIPSA" if required else "opt ")
        if not ok and required:
            ok_all = False
        log(f"  [{mark}] {area:<8} {item:<45} {detail}")
    return ok_all


def setup(log=print):
    """Everything a new computer needs. Returns True if the tool is ready."""
    from . import config
    log(f"HDMI Harness setup in {ROOT}")
    rows = scan()
    print_scan(rows, log)
    miss = missing_packages(rows)
    if miss:
        pip_install(miss, log)
        rows = scan()
        print_scan(rows, log)
    required_ok = all(ok for _, _, ok, req, _ in rows if req)
    if not os.path.isfile(CONFIG_PATH):
        config.save(dict(config.DEFAULTS))
        log("config.json created with defaults")
    if sys.platform != "win32":
        log("This tool drives Windows display APIs - on this OS only the offline tests/analysis run.")
        return False
    from . import install
    from .win import system
    if not system.is_admin():
        log("setup needs admin for the background agent - run START again and allow the permission")
        return False
    msg = install.install(log)
    log(msg)
    return required_ok and "installed" in msg
