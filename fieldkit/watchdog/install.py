"""Start the watchdog at login.

Linux: a systemd USER unit. No root, no sudo, and `systemctl --user` is enough.
Windows: a timer of the person's own, like the other Fieldkit timers (zero/schedule.py). It looks every 5 minutes and
starts nothing while the watchdog runs. Until 2027-01-02 this said "not on Windows": the one computer that had it was
set up by hand, so no new user ever got it.
"""
import shutil
import subprocess
from fieldkit import proc as fkproc
import sys
from pathlib import Path

UNIT_DIR = Path.home() / ".config/systemd/user"
UNIT = UNIT_DIR / "gorilla-watchdog.service"
UNIT_NAME = "gorilla-watchdog"

UNIT_BODY = """[Unit]
Description=Gorilla online watchdog: rejoin the wifi, or say so out loud
After=network.target

[Service]
Type=simple
ExecStart={python} -m fieldkit watchdog run
Restart=always
RestartSec=30

[Install]
WantedBy=default.target
"""


PLIST_DIR = Path.home() / "Library/LaunchAgents"
PLIST = PLIST_DIR / "com.gorilla.watchdog.plist"
PLIST_LABEL = "com.gorilla.watchdog"

PLIST_BODY = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.gorilla.watchdog</string>
  <key>ProgramArguments</key>
  <array>
    <string>{python}</string>
    <string>-m</string>
    <string>fieldkit</string>
    <string>watchdog</string>
    <string>run</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
</dict>
</plist>
"""


#: Windows: the timer that starts it, and starts it again when it is gone
JOB = {"task": "Fieldkit online watchdog", "unit": "fieldkit-online-watchdog", "label": PLIST_LABEL,
       "args": ["-m", "fieldkit", "watchdog", "run"], "every": 5, "limit": 0,
       "what": "fieldkit watchdog run: rejoins the Wi-Fi when the internet is gone, and says so when it cannot"}


def _windows_plan():
    from ..capture.switch import python_exe
    from ..core import settings
    from ..zero import schedule
    root = settings.state_root()
    return schedule.plan("win32", python_exe(), root, state=root / "state" / "coordination", job=JOB)


def _windows(steps, done):
    from ..zero import schedule
    bad = schedule.apply(steps, say=lambda *_: None)
    return {"platform": "windows", "status": "failed" if bad else done, "done": [JOB["task"]],
            "stop_with": "fieldkit watchdog uninstall"}


def installed(platform=None):
    """Does it start with this computer?"""
    plat = (platform or sys.platform).lower()
    if plat in ("win32", "windows"):
        from ..zero import schedule
        return schedule.scheduled(job=JOB)[0]
    return (PLIST if plat in ("darwin", "macos") else UNIT).exists()


def _run(args, timeout=60):
    try:
        r = fkproc.run(args, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def plan(platform=None, python=None):
    plat = (platform or sys.platform).lower()
    if plat in ("win32", "windows"):
        return {"platform": "windows", "status": "plan",
                "steps": [{"step": "timer", "detail": JOB["task"], "done": installed("win32")}],
                "needs_root": False, "next": "fieldkit watchdog install --apply"}
    py = python or sys.executable
    if plat in ("darwin", "macos"):
        return {"platform": "darwin", "status": "plan",
                "steps": [
                    {"step": "launchagent plist", "detail": str(PLIST), "done": PLIST.exists()},
                    {"step": "load", "detail": f"launchctl load -w {PLIST}", "done": PLIST.exists()},
                ],
                "python": py,
                "needs_root": False,
                "next": "fieldkit watchdog install --apply"}
    enabled = _run(["systemctl", "--user", "is-enabled", UNIT_NAME])[0] == 0
    return {"platform": "linux", "status": "plan",
            "steps": [
                {"step": "unit file", "detail": str(UNIT), "done": UNIT.exists()},
                {"step": "enable", "detail": f"systemctl --user enable --now {UNIT_NAME}", "done": enabled},
            ],
            "python": py,
            "needs_root": False,
            "next": "fieldkit watchdog install --apply"}


def apply(platform=None, python=None, run=None):
    plat = (platform or sys.platform).lower()
    if plat in ("win32", "windows"):
        return _windows(_windows_plan(), "running")
    r = run or _run
    py = python or sys.executable
    if plat in ("darwin", "macos"):
        PLIST_DIR.mkdir(parents=True, exist_ok=True)
        PLIST.write_text(PLIST_BODY.format(python=py), encoding="utf-8")
        rc, out = r(["launchctl", "load", "-w", str(PLIST)])
        return {"platform": "darwin",
                "status": "running" if rc == 0 else "failed",
                "done": [f"wrote {PLIST}"] + (["loaded LaunchAgent"] if rc == 0 else []),
                "why": "" if rc == 0 else out[-300:],
                "stop_with": f"launchctl unload -w {PLIST}"}
    if not shutil.which("systemctl"):
        return {"platform": "linux", "status": "blocked",
                "why": "no systemctl here; start `fieldkit watchdog run` however this system starts "
                       "user programs at login"}
    UNIT_DIR.mkdir(parents=True, exist_ok=True)
    UNIT.write_text(UNIT_BODY.format(python=py))
    done = [f"wrote {UNIT}"]
    rc, out = r(["systemctl", "--user", "daemon-reload"])
    if rc != 0:
        return {"platform": "linux", "status": "failed", "done": done, "why": out[-300:]}
    rc, out = r(["systemctl", "--user", "enable", "--now", UNIT_NAME])
    if rc != 0:
        return {"platform": "linux", "status": "failed", "done": done, "why": out[-300:]}
    done.append("enabled and started")
    # Verify the ARTEFACT: ask systemd whether it is actually running rather than
    # trusting the exit code of the command that started it.
    _rc, active = r(["systemctl", "--user", "is-active", UNIT_NAME])
    return {"platform": "linux",
            "status": "running" if active.strip() == "active" else "enabled-not-running",
            "done": done, "is_active": active.strip(),
            "stop_with": f"systemctl --user disable --now {UNIT_NAME}"}


def uninstall(platform=None, run=None):
    """Leave no trace. A tool that cannot be removed is a tool nobody will try."""
    plat = (platform or sys.platform).lower()
    if plat in ("win32", "windows"):
        from ..zero import schedule
        fkproc.run(["schtasks", "/End", "/TN", JOB["task"]], capture_output=True, text=True)
        return _windows(schedule.remove_plan("win32", job=JOB), "removed")
    r = run or _run
    if plat in ("darwin", "macos"):
        r(["launchctl", "unload", "-w", str(PLIST)])
        removed = []
        if PLIST.exists():
            PLIST.unlink()
            removed.append(str(PLIST))
        return {"platform": "darwin", "status": "removed", "removed": removed}
    r(["systemctl", "--user", "disable", "--now", UNIT_NAME])
    removed = []
    if UNIT.exists():
        UNIT.unlink()
        removed.append(str(UNIT))
    r(["systemctl", "--user", "daemon-reload"])
    return {"platform": "linux", "status": "removed", "removed": removed,
            "note": "the log and pause file in the state folder are left alone; they are a record"}


def windows_event_hook_scripts(out_dir=None, python=None):
    """Generate deterministic Windows Scheduled Task script for logon watchdog + WLAN Event 8002/4003 offline triage.

    Never touches existing Windows scheduled tasks automatically; writes a script only when `out_dir` is supplied.
    """
    py = Path(python or sys.executable)
    pyw = py.with_name("pythonw.exe") if py.name.lower() == "python.exe" and py.with_name("pythonw.exe").exists() else py
    ps_body = f"""# Offline Wi-Fi Watchdog + WLAN Event Hook registration (zero internet, zero AI model)
$ErrorActionPreference = 'Stop'
$py  = '{py}'
$pyw = '{pyw}'
$logDir = Join-Path $env:LOCALAPPDATA 'PortableNetworkHub'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

# 1. Logon daemon task (background windowless watchdog loop)
$actLoop = New-ScheduledTaskAction -Execute $pyw -Argument '-m fieldkit watchdog run'
$trgLoop = New-ScheduledTaskTrigger -AtLogOn
Register-ScheduledTask -TaskName 'GorillaOnlineWatchdog' -Action $actLoop -Trigger $trgLoop -Force | Out-Null

# 2. Instant OS Event-Log hook on WLAN-AutoConfig failure (8002) or disconnect (8003/4003)
$xml = @"
<QueryList>
  <Query Id="0" Path="Microsoft-Windows-WLAN-AutoConfig/Operational">
    <Select Path="Microsoft-Windows-WLAN-AutoConfig/Operational">*[System[(EventID=8002 or EventID=8003)]]</Select>
  </Query>
</QueryList>
"@
$diagOut = Join-Path $logDir 'last-wlan-diagnose.json'
# G19.50: a flapping link fires 8002/8003 again and again; the run is skipped when the last answer is under 10 minutes old
$gate = "if ((Test-Path -LiteralPath '$diagOut') -and ((Get-Date) - (Get-Item -LiteralPath '$diagOut').LastWriteTime).TotalMinutes -lt 10) {{ exit 0 }}; & '$py' -m fieldkit diagnose --hours 1 --json | Out-File -Encoding utf8 -LiteralPath '$diagOut'"
$cimClass = Get-CimClass -ClassName MSFT_TaskEventTrigger -Namespace Root/Microsoft/Windows/TaskScheduler
$trgEv = New-CimInstance -CimClass $cimClass -ClientOnly
$trgEv.Enabled = $true
$trgEv.Subscription = $xml
$actEv = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -Command `\"$gate`\""
Register-ScheduledTask -TaskName 'GorillaWlanOfflineDiagnose' -Action $actEv -Trigger $trgEv -Force | Out-Null
Write-Output "Registered GorillaOnlineWatchdog and GorillaWlanOfflineDiagnose -> $logDir"
"""
    script_path = None
    if out_dir:
        d = Path(out_dir)
        d.mkdir(parents=True, exist_ok=True)
        script_path = d / "register-wlan-offline-hooks.ps1"
        script_path.write_text(ps_body, encoding="utf-8")
    return {
        "ok": True,
        "script": str(script_path) if script_path else None,
        "tasks": ["GorillaOnlineWatchdog", "GorillaWlanOfflineDiagnose"],
        "events": ["Microsoft-Windows-WLAN-AutoConfig/Operational:8002", "Microsoft-Windows-WLAN-AutoConfig/Operational:8003"],
        "preview": ps_body if not script_path else f"wrote {script_path}",
    }
