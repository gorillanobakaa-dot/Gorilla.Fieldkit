"""Elevation, PowerShell helper, power settings, scheduled-task audit, GPU inventory."""

from fieldkit import proc as fkproc
import ctypes
import json
import os
import subprocess
import sys
import time
import winreg

NO_WINDOW = 0x08000000


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_elevated(argv, gui=False, cwd=None):
    """Re-run this program elevated (console, or windowless for GUI commands). UAC
    prompts here if Windows is configured to prompt. True if the process started."""
    from fieldkit.core.adminask import shell_runas
    if gui:
        os.environ["FIELDKIT_PERSON_CLICK"] = "1"  # the Connect shortcut is a person asking (core/adminask.py)
    exe = sys.executable
    base = os.path.dirname(exe)
    exe = os.path.join(base, "pythonw.exe" if gui else "python.exe")
    if not os.path.isfile(exe):
        exe = sys.executable
    params = subprocess.list2cmdline(argv)
    ret = shell_runas(exe, params, cwd)
    return ret > 32


def ps(cmd, timeout=30):
    if sys.platform != "win32":
        return subprocess.CompletedProcess([], 1, "", "not-this-platform: Windows only")
    r = fkproc.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                       capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
    return r


def ps_json(cmd, timeout=30):
    r = ps(f"{cmd} | ConvertTo-Json -Depth 4 -Compress", timeout)
    out = r.stdout.strip()
    if not out:
        return []
    try:
        v = json.loads(out)
    except json.JSONDecodeError:
        return []
    return v if isinstance(v, list) else [v]


def uac_mode():
    k = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, k) as h:
            lua = winreg.QueryValueEx(h, "EnableLUA")[0]
            cp = winreg.QueryValueEx(h, "ConsentPromptBehaviorAdmin")[0]
    except OSError:
        return {"EnableLUA": None, "ConsentPromptBehaviorAdmin": None, "text": "unknown"}
    text = {0: "elevate silently (no UAC window)", 1: "credentials on secure desktop",
            2: "consent on secure desktop", 3: "credentials", 4: "consent",
            5: "consent for non-Windows binaries (default)"}.get(cp, str(cp))
    return {"EnableLUA": lua, "ConsentPromptBehaviorAdmin": cp, "text": text if lua else "UAC disabled"}


# ---------------------------------------------------------------- GPUs

def gpus():
    """Display adapters incl. phantom ones, with PnP problem codes."""
    rows = ps_json(
        "Get-PnpDevice -Class Display | ForEach-Object { "
        "$p = (Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName DEVPKEY_Device_ProblemCode "
        "-ErrorAction SilentlyContinue).Data; "
        "$v = (Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName DEVPKEY_Device_DriverVersion "
        "-ErrorAction SilentlyContinue).Data; "
        "[pscustomobject]@{Name=$_.FriendlyName; Status=$_.Status; Present=$_.Present; "
        "InstanceId=$_.InstanceId; Problem=$p; Driver=$v} }")
    for r in rows:
        iid = r.get("InstanceId", "")
        r["vendor"] = ("NVIDIA" if "VEN_10DE" in iid else "Intel" if "VEN_8086" in iid
                       else "AMD" if "VEN_1002" in iid else "other")
    return rows


def restart_gpu(instance_id):
    r = fkproc.run(["pnputil", "/restart-device", instance_id], capture_output=True,
                       text=True, creationflags=NO_WINDOW)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def enable_gpu(instance_id):
    r = ps(f"Enable-PnpDevice -InstanceId '{instance_id}' -Confirm:$false -ErrorAction Stop")
    return r.returncode == 0, (r.stderr or r.stdout).strip()


def nvidia_smi():
    for p in (r"C:\Windows\System32\nvidia-smi.exe",
              r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe"):
        if os.path.isfile(p):
            r = fkproc.run([p, "--query-gpu=name,driver_version,pstate,display_mode,display_active,"
                                   "temperature.gpu,power.draw", "--format=csv,noheader"],
                               capture_output=True, text=True, creationflags=NO_WINDOW)
            if r.returncode == 0 and r.stdout.strip():
                keys = ["name", "driver", "pstate", "display_mode", "display_active", "temp_c", "power_w"]
                return dict(zip(keys, [x.strip() for x in r.stdout.strip().split(",")]))
    return None


def display_events(hours=24):
    """Driver resets / display errors in the System log."""
    ms = hours * 3600 * 1000
    q = ("*[System[(Provider[@Name='Display'] or Provider[@Name='nvlddmkm'] or "
         "Provider[@Name='igfx'] or Provider[@Name='igfxn'] or Provider[@Name='amdkmdag'] or "
         "Provider[@Name='Microsoft-Windows-Kernel-Power'] and (EventID=41)) "
         f"and TimeCreated[timediff(@SystemTime) <= {ms}]]]")
    return ps_json(f"Get-WinEvent -LogName System -FilterXPath \"{q}\" -MaxEvents 50 -ErrorAction "
                   "SilentlyContinue | Select-Object @{n='Time';e={$_.TimeCreated.ToString('s')}},"
                   "ProviderName,Id,@{n='Msg';e={($_.Message -split \"`n\")[0]}}")


# ---------------------------------------------------------------- power

PCIE_SUB = "501a4d13-42af-4429-9fd1-a8218c268e20"
ASPM = "ee12f906-d277-404b-b6da-e5fa1a576df5"


def pcie_aspm():
    """PCI Express Link State Power Management (0 off, 1 moderate, 2 max) for AC/DC."""
    if sys.platform != "win32":
        return {"ac": None, "dc": None}
    r = fkproc.run(["powercfg", "/query", "SCHEME_CURRENT", PCIE_SUB, ASPM],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    ac = dc = None
    for line in r.stdout.splitlines():
        low = line.lower()
        if "current ac power setting index" in low:
            ac = int(line.split(":")[-1].strip(), 16)
        elif "current dc power setting index" in low:
            dc = int(line.split(":")[-1].strip(), 16)
    return {"ac": ac, "dc": dc}


def set_pcie_aspm_off():
    if sys.platform != "win32":
        return None
    for sw in ("/setacvalueindex", "/setdcvalueindex"):
        fkproc.run(["powercfg", sw, "SCHEME_CURRENT", PCIE_SUB, ASPM, "0"],
                       capture_output=True, creationflags=NO_WINDOW)
    fkproc.run(["powercfg", "/setactive", "SCHEME_CURRENT"], capture_output=True,
                   creationflags=NO_WINDOW)


def on_ac_power():
    class SPS(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                    ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
    s = SPS()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s))
    return s.ACLineStatus == 1


# ---------------------------------------------------------------- tasks

def task_info(name):
    # $( ) around the if: an if-statement cannot be piped into ConvertTo-Json directly
    rows = ps_json(
        f"$t = Get-ScheduledTask -TaskName '{name}' -ErrorAction SilentlyContinue; $(if ($t) {{ "
        "[pscustomobject]@{State=[string]$t.State; RunLevel=[string]$t.Principal.RunLevel; "
        "NoStartOnBattery=$t.Settings.DisallowStartIfOnBatteries; "
        "StopOnBattery=$t.Settings.StopIfGoingOnBatteries; "
        "TimeLimit=$t.Settings.ExecutionTimeLimit; RestartCount=$t.Settings.RestartCount; "
        "Action=($t.Actions | ForEach-Object { $_.Execute + ' ' + $_.Arguments }) -join '; '} })")
    return rows[0] if rows else None


def wait_until(pred, timeout, step=0.5):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(step)
    return pred()
