"""Install / check / uninstall the agent (elevated logon task) and the ONE Desktop shortcut."""

from fieldkit import proc as fkproc
import os
import subprocess
import sys

from . import MODULE, ROOT
from .win import system

TASK_NAME = "HDMI Harness Agent"
OLD_TASK = "TV HDMI Watchdog"
SHORTCUT_NAME = "Connect TV.lnk"   # ASCII: PowerShell 5 -Command mangles non-ANSI path characters
# Desktop files from earlier versions - the Desktop keeps only SHORTCUT_NAME
OLD_DESKTOP_FILES = ["HDMI_Harness.bat"]


def pythonw():
    w = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return w if os.path.isfile(w) else sys.executable


def desktop_dir():
    """Real Desktop (OneDrive redirection aware)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            v = winreg.QueryValueEx(k, "Desktop")[0]
        return os.path.expandvars(v)
    except OSError:
        return os.path.join(os.path.expanduser("~"), "Desktop")


def _stop_agents():
    system.ps("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | Where-Object { "
              f"$_.CommandLine -like '*-m {MODULE} agent*' -or" " $_.CommandLine -like '*Activeaza_TV.py*--watch*' } | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")


def desktop_shortcut(log=print):
    """Create the single 'Connect TV' shortcut and remove older launchers."""
    d = desktop_dir()
    for f in OLD_DESKTOP_FILES:
        p = os.path.join(d, f)
        if os.path.isfile(p):
            try:
                os.remove(p)
                log(f"removed old desktop file {f}")
            except OSError as ex:
                log(f"could not remove {f}: {ex}")
    lnk = os.path.join(d, SHORTCUT_NAME)
    ps = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}'); "
          f"$s.TargetPath = '{pythonw()}'; $s.Arguments = '-m {MODULE} connect'; "
          f"$s.WorkingDirectory = '{ROOT}'; $s.IconLocation = 'C:\\Windows\\System32\\imageres.dll,190'; "
          "$s.Description = 'Connect the laptop to the TV (HDMI, extended screen)'; $s.Save()")
    r = system.ps(ps)
    ok = r.returncode == 0 and os.path.isfile(lnk)
    log(f"desktop shortcut {'OK' if ok else 'FAILED ' + r.stderr[:200]}: {lnk}")
    return ok


def install(log=print):
    if sys.platform != "win32":
        return "not-this-platform: Windows only"
    if not system.is_admin():
        return "install needs admin"
    user = os.environ.get("USERDOMAIN", "") + "\\" + os.environ.get("USERNAME", "")
    ps = f"""
$a = New-ScheduledTaskAction -Execute '{pythonw()}' -Argument '-m {MODULE} agent' -WorkingDirectory '{ROOT}'
$t = New-ScheduledTaskTrigger -AtLogOn -User '{user}'
$p = New-ScheduledTaskPrincipal -UserId '{user}' -LogonType Interactive -RunLevel Highest
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
      -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
      -MultipleInstances IgnoreNew -StartWhenAvailable
Register-ScheduledTask -TaskName '{TASK_NAME}' -Action $a -Trigger $t -Principal $p -Settings $s -Force | Out-Null
Unregister-ScheduledTask -TaskName '{OLD_TASK}' -Confirm:$false -ErrorAction SilentlyContinue
# exit code = "is our task there?" (the line above fails harmlessly when the old task is already gone)
if (Get-ScheduledTask -TaskName '{TASK_NAME}' -ErrorAction SilentlyContinue) {{ exit 0 }} else {{ exit 1 }}
"""
    r = system.ps(ps, 60)
    if r.returncode != 0:
        msg = f"task registration failed: {r.stderr.strip()[:300]}"
        log(msg)
        return msg
    _stop_agents()
    fkproc.run(["schtasks", "/Run", "/TN", TASK_NAME], capture_output=True)
    desktop_shortcut(log)
    msg = f"agent installed + started ('{TASK_NAME}'); old watchdog removed"
    log(msg)
    return msg


def problems(ti):
    """What is wrong with an installed agent task (lessons: battery/time-limit defaults)."""
    p = []
    if not ti:
        return ["not installed"]
    if ti.get("NoStartOnBattery"):
        p.append("won't start on battery")
    if ti.get("StopOnBattery"):
        p.append("killed on battery")
    if ti.get("TimeLimit") not in ("PT0S", None, ""):
        p.append(f"time limit {ti.get('TimeLimit')}")
    if ti.get("RunLevel") != "Highest":
        p.append("not elevated")
    if MODULE not in (ti.get("Action") or "") or ROOT.lower() not in (ti.get("Action") or "").lower():
        p.append("points to another program")
    return p


def ensure_installed(log=print):
    """Called by every one-click connect: reinstall if broken, start if stopped."""
    ti = system.task_info(TASK_NAME)
    p = problems(ti)
    if p:
        log(f"agent task problems {p} -> reinstall")
        return install(log)
    if ti.get("State") != "Running":
        log(f"agent task {ti.get('State')} -> start")
        return start(log)
    lnk = os.path.join(desktop_dir(), SHORTCUT_NAME)
    if not os.path.isfile(lnk) or ROOT.lower() not in shortcut_args(lnk).lower():
        log("Desktop button missing or pointing to an old location -> recreate")
        desktop_shortcut(log)
    return "agent OK"


def shortcut_args(lnk):
    r = system.ps(f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}'); $s.TargetPath + ' ' + $s.Arguments")
    return r.stdout.strip()


def start(log=print):
    if sys.platform != "win32":
        return "not-this-platform: Windows only"
    fkproc.run(["schtasks", "/Run", "/TN", TASK_NAME], capture_output=True)
    return "agent started"


def uninstall(log=print):
    system.ps(f"Unregister-ScheduledTask -TaskName '{TASK_NAME}' -Confirm:$false -ErrorAction SilentlyContinue")
    _stop_agents()
    msg = "agent removed"
    log(msg)
    return msg
