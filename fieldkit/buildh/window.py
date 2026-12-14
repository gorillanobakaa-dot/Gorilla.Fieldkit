"""Run a build-harness command in its own window (hidden by default, never in the foreground) that outlives this session.

    fieldkit build-harness window <command> [args ...]      e.g.  window build-run firefox-157.0-truth

Born 2026-10-08 (owner: "make sure is running in screen"). A long run started from an assistant's shell is that
shell's child: it is invisible, and it dies when the session ends (2026-10-0x: Explorer restarted from the session
vanished twice overnight). This starts `python -m fieldkit build-harness <command> ...` in a new PowerShell window
created by Windows itself (WMI Win32_Process.Create), so the owner can watch it and it keeps running whatever
happens to the session, the way `screen` keeps a job on Linux. Everything it prints also goes to a log file
(state/windows/<stamp>-<command>.log) that ends with "exit <code>"; the window closes itself CLOSE_AFTER seconds later
(2026-10-19: it used to stay open with -NoExit, and finished windows piled up on the owner's desktop).
-> {"pid", "log"}.

On Linux (2026-10-10) the same command runs in a detached session of its own (setsid: no terminal, not this session's
child), with the same log ending in "exit <code>", the herald (herald.py) on that log, and systemd-inhibit holding off
idle sleep while it runs when the machine has it. Watch it with `follow`.

The machine is kept awake while the command runs (2026-10-09: a build started at 00:13 sat in its gate all night while
the laptop went to standby and sleep - 570 CPU-seconds in seven and a half hours). The window asks Windows not to
idle-sleep and not to turn the screen off (SetThreadExecutionState ES_CONTINUOUS|ES_SYSTEM_REQUIRED|
ES_DISPLAY_REQUIRED, the request a video player makes; no setting is changed): on a Modern Standby laptop the screen
going off is standby itself. The request is cleared when the command ends. A closed lid or a chosen Sleep still sleeps.

    fieldkit build-harness awake <pid>     the same request for a run already going, until that process exits
    fieldkit build-harness follow [<log>|latest] [cmd=build-run] [every=1] [timeout=S]
                                           the log's milestones as they are written; exits with the run's exit code
"""
import base64
import os
import re
import shlex
import shutil
import subprocess
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path

from . import task
from ..core import nowindow
from ..lifecycle import jobcard

FK = Path(__file__).resolve().parents[2]


def log_path(args):
    d = task.STATE.parent / "windows"
    d.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w.-]+", "_", "-".join(args[:2]))[:60] or "run"
    return d / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}.log"


def _ps_quote(s):
    # PowerShell ends a single-quoted string at a curly quote too, so those become the plain one first
    return "'" + re.sub("[\u2018\u2019\u201a\u201b]", "'", str(s)).replace("'", "''") + "'"


AWAKE_TYPE = ("Add-Type -Namespace GorillaHarness -Name Power -MemberDefinition "
              "'[DllImport(\"kernel32.dll\")] public static extern uint SetThreadExecutionState(uint esFlags);'")
# ES_CONTINUOUS|SYSTEM_REQUIRED|DISPLAY_REQUIRED: on this Modern Standby laptop the screen turning off IS standby
# (2026-10-09: with SYSTEM_REQUIRED alone it entered Modern Standby eleven times during one build, and desktop programs
# are held there), so the screen stays on while a command runs
AWAKE_ON = "[void][GorillaHarness.Power]::SetThreadExecutionState([uint32]'0x80000003')"
AWAKE_OFF = "[void][GorillaHarness.Power]::SetThreadExecutionState([uint32]'0x80000000')"    # ES_CONTINUOUS: release


HERALD = Path(__file__).parent / "herald.py"          # one herald for Windows and Linux (2026-10-10)


def spoken(args):
    """What the herald calls the run: 'the build run', 'the post install'."""
    return "the " + (args[0] if args else "run").replace("-", " ")


#: seconds a finished window stays open so its last lines can be read (the log keeps them for good)
CLOSE_AFTER = 300


def script(args, log, python=None):
    """The PowerShell the window runs (UTF-8 throughout; every line to the log too, as it comes; the exit code at the
    end). Not Tee-Object: in Windows PowerShell 5.1 it writes UTF-16 and has no -Encoding (2026-10-08: a build log
    nothing could grep, with the UTF-8 "exit" line appended to UTF-16 text)."""
    python = python or sys.executable
    argv = " ".join(_ps_quote(a) for a in args)
    card = jobcard.of_args(args)                  # a job says what it is, before anything else is printed
    title = card["title"] if card else "Gorilla build-harness: " + " ".join(args)[:80]
    header = [f"$log.WriteLine({_ps_quote(x)}); Write-Host {_ps_quote(x)}" for x in (card or {}).get("header", [])]
    return "\n".join([
        f"$Host.UI.RawUI.WindowTitle = {_ps_quote(title)}",
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8",
        "$env:PYTHONUNBUFFERED = '1'",
        "$env:PYTHONUTF8 = '1'",
        f"Set-Location {_ps_quote(FK)}",
        f"$log = New-Object System.IO.StreamWriter({_ps_quote(log)}, $true, (New-Object System.Text.UTF8Encoding($false)))",
        "$log.AutoFlush = $true",
        *header,
        # the herald speaks battery warnings and the result, so nobody has to watch this window (toolbox/herald)
        f"Start-Process -WindowStyle Hidden -WorkingDirectory {_ps_quote(FK)} {_ps_quote(python)} -ArgumentList "
        f"@('-m','fieldkit.buildh.herald','--name',{_ps_quote(spoken(args))},'--log',{_ps_quote(log)})",
        AWAKE_TYPE,
        AWAKE_ON,
        f"& {_ps_quote(python)} -m fieldkit build-harness {argv} 2>&1 | ForEach-Object {{ $s = \"$_\"; $log.WriteLine($s); $s }}",
        "$code = $LASTEXITCODE",
        AWAKE_OFF,
        "$log.WriteLine('exit ' + $code)",
        "$log.Close()",
        "Write-Host ''",
        f"Write-Host ('Finished with exit ' + $code + '. Log: ' + {_ps_quote(log)})",
        # the window closes itself (owner 2026-10-19: "we really need to teach you to clean after yourself"; three
        # finished runbook windows were still open the next night): the log keeps every line, the herald spoke the
        # result, and the owner gets CLOSE_AFTER seconds to read the end
        f"Write-Host 'This window closes in {CLOSE_AFTER} s (the log above keeps everything).'",
        f"Start-Sleep -Seconds {CLOSE_AFTER}",
        "exit $code",
    ])


def awake_script(pid):
    """PowerShell that keeps the machine from idle-sleeping until process `pid` exits, then releases the request."""
    return "\n".join([AWAKE_TYPE, AWAKE_ON, f"Wait-Process -Id {int(pid)} -ErrorAction SilentlyContinue", AWAKE_OFF])


DETACHED_PROCESS = 0x00000008
AWAKE_CREATE_FLAGS = DETACHED_PROCESS | nowindow.NO_WINDOW


def hold_awake(pid, run=fkproc.run, platform=None, popen=fkproc.Popen, which=shutil.which):
    """Start (through WMI, so it outlives the session) a hidden PowerShell holding the stay-awake request until `pid`
    exits -> {"pid": the holder's pid}; refuses a pid that is not running. On Linux: systemd-inhibit holding off idle
    sleep in a detached session until `pid` exits; refused where there is no systemd-inhibit (nothing would hold it)."""
    if (platform or sys.platform) != "win32":
        from .herald import _pid_alive
        if not _pid_alive(int(pid)):
            raise task.Refused(f"process {pid} is not running")
        inhibit = which("systemd-inhibit")
        if not inhibit:
            raise task.Refused("no systemd-inhibit on this machine: nothing can hold idle sleep off")
        probe = run([inhibit, "--what=idle:sleep", "--who=fieldkit", "--why=probe", "true"], capture_output=True,
                    text=True, timeout=60)
        if probe.returncode != 0:
            raise task.Refused(f"systemd-inhibit cannot hold idle sleep off here: {(probe.stderr or '').strip()[:120]}")
        p = popen([inhibit, "--what=idle:sleep", "--who=fieldkit", f"--why=build-harness run {int(pid)}", "sh", "-c",
                   f"while kill -0 {int(pid)} 2>/dev/null; do sleep 30; done"],
                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return {"pid": p.pid}
    nw = nowindow.flags(0, "win32")        # P28: the helper powershell runs leave no console host behind
    chk = run(["powershell", "-NoProfile", "-Command", f"if (Get-Process -Id {int(pid)} -ErrorAction SilentlyContinue) {{ 'yes' }}"],
              capture_output=True, text=True, timeout=60, creationflags=nw).stdout.strip()
    if chk != "yes":
        raise task.Refused(f"process {pid} is not running")
    enc = base64.b64encode(awake_script(pid).encode("utf-16-le")).decode("ascii")
    cl = f"powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -EncodedCommand {enc}"
    # P28: the holder is created DETACHED_PROCESS | CREATE_NO_WINDOW (no console, so no conhost.exe) and hidden
    ps = ("$si = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow=[uint16]0; "
          f"CreateFlags=[uint32]{AWAKE_CREATE_FLAGS}}}; "
          "$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=" + _ps_quote(cl)
          + "; ProcessStartupInformation=$si}; Write-Output ($r.ReturnValue.ToString() + ' ' + $r.ProcessId)")
    parts = run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60,
                creationflags=nw).stdout.split()
    if len(parts) != 2 or parts[0] != "0":
        raise task.Refused(f"Windows did not start the stay-awake holder ({' '.join(parts) or 'nothing'})")
    return {"pid": int(parts[1])}


def read_log(path):
    """A window's log as text: UTF-8, or UTF-16 for logs written before 2026-10-08 (Tee-Object)."""
    b = Path(path).read_bytes()
    if b[:2] != b"\xff\xfe":
        return b.decode("utf-8", "replace")
    i = b.rfind(b"exit ")            # the UTF-8 "exit <code>" line Add-Content appended to Tee-Object's UTF-16
    body, tail = (b[:i], b[i:]) if i > 0 and b"\x00" not in b[i:] else (b, b"")
    return body.decode("utf-16-le", "replace").lstrip("﻿") + tail.decode("utf-8", "replace")


def visible_windows(env=None):
    """P117 (I-87, owner 2026-12-12: "somebody is flooding me with windows"): a job window is HIDDEN unless the owner
    asks to watch with FIELDKIT_JOB_WINDOWS=visible. The log and the herald carry everything the window printed."""
    return (env if env is not None else os.environ).get("FIELDKIT_JOB_WINDOWS", "").strip().lower() == "visible"


def command_line(args, log, python=None, visible=None):
    """powershell.exe with the script base64-encoded (no quoting can break it); hidden unless `visible`."""
    enc = base64.b64encode(script(args, log, python).encode("utf-16-le")).decode("ascii")
    style = "" if (visible_windows() if visible is None else visible) else " -WindowStyle Hidden"
    return f"powershell.exe -NoProfile -ExecutionPolicy Bypass{style} -EncodedCommand {enc}"


def sh_script(args, log, python=None, herald=True, which=shutil.which):
    """The shell script a Linux run gets: every line to the log as it comes, the exit code at the end, the herald on
    the log, and idle sleep held off (systemd-inhibit) while the command runs, when the machine has it."""
    python = shlex.quote(python or sys.executable)
    q = shlex.quote
    cmd = f"{python} -m fieldkit build-harness {' '.join(q(a) for a in args)}"
    inhibit = which("systemd-inhibit")
    lines = ["export PYTHONUNBUFFERED=1 PYTHONUTF8=1", f"cd {q(str(FK))} || exit 1", f"log={q(str(log))}", "wrap=()"]
    if inhibit:
        # only when it really works: without a logind to ask (a container, no system bus) the run goes on, and the log
        # says sleep is not held off (2026-10-10: a bare systemd-inhibit failed there and the command never ran)
        why = q("build-harness " + " ".join(args)[:80])
        lines.append(f"if {q(inhibit)} --what=idle:sleep --who=fieldkit --why=probe true >/dev/null 2>&1; then "
                     f"wrap=({q(inhibit)} --what=idle:sleep --who=fieldkit --why={why}); else "
                     "echo 'window: idle sleep is NOT held off (systemd-inhibit could not reach logind)' >> \"$log\"; fi")
    else:
        lines.append("echo 'window: idle sleep is NOT held off (no systemd-inhibit on this machine)' >> \"$log\"")
    cmd = '"${wrap[@]}" ' + cmd
    card = jobcard.of_args(args)                  # a job says what it is, at the top of its log
    if card:
        lines.insert(3, f"printf '%s\\n' {' '.join(q(x) for x in card['header'])} | tee -a \"$log\"")
    if herald:
        lines.append(f"{python} -m fieldkit.buildh.herald --name {q(spoken(args))} --log \"$log\" "
                     ">/dev/null 2>&1 </dev/null &")
    lines += [f"{cmd} 2>&1 | tee -a \"$log\"", "code=${PIPESTATUS[0]}", "echo \"exit $code\" >> \"$log\"",
              "exit $code"]
    return "\n".join(lines)


def _launch_posix(args, log, popen=fkproc.Popen, herald=True):
    bash = shutil.which("bash")
    if not bash:
        raise task.Refused("window: bash is not on this machine")
    p = popen([bash, "-c", sh_script(args, log, herald=herald)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, start_new_session=True, cwd=str(FK))
    return {"pid": p.pid, "log": str(log)}


# Owner 2026-12-13 14:20: job windows flooded the desktop and took the foreground every few seconds, so the workstation
# could not be used. A job window never takes focus. Default: no window at all (headless; watch it with
# `fk task watch ID` or its log). FIELDKIT_JOB_WINDOW=min starts it minimized without focus; nothing else shows it.
SHOW_WINDOW = {"hidden": 0, "min": 7}          # SW_HIDE, SW_SHOWMINNOACTIVE


def show_window(env=None):
    """-> the ShowWindow value for a job window: 0 (hidden, default) or 7 (minimized, no focus); never a visible one."""
    choice = ((env if env is not None else os.environ).get("FIELDKIT_JOB_WINDOW") or "hidden").strip().lower()
    return SHOW_WINDOW.get(choice, SHOW_WINDOW["hidden"])


def launch(args, run=fkproc.run, platform=None, popen=fkproc.Popen, herald=True):
    """Start the window through WMI (Windows) or a detached session (Linux) -> {"pid", "log"}; raises task.Refused when
    it was not started."""
    if not args:
        raise task.Refused("window <command> [args ...]: which build-harness command?")
    log = log_path(args)
    if (platform or sys.platform) != "win32":
        return _launch_posix(args, log, popen, herald)
    cl = command_line(args, log)
    ps = ("$si = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow=[uint16]"
          + str(show_window()) + "}; "
          "$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=" + _ps_quote(cl)
          + "; CurrentDirectory=" + _ps_quote(FK) + "; ProcessStartupInformation=$si}; "
          "Write-Output ($r.ReturnValue.ToString() + ' ' + $r.ProcessId)")
    out = run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60,
              creationflags=nowindow.flags(0, "win32")).stdout.strip()   # the window is WMI's; the helper has none
    parts = out.split()
    if len(parts) != 2 or parts[0] != "0":
        raise task.Refused(f"Windows did not start the window (Win32_Process.Create returned: {out or 'nothing'})")
    return {"pid": int(parts[1]), "log": str(log)}


# -- follow: the window's log as milestones, for a person or a watcher ------------------------------------------------
# Born 2026-10-09: the assistant's ad-hoc watchers (tail | grep | cut) went silent for 30 minutes because `cut` buffers
# when it writes to a pipe; a watcher that only matched success lines would also have stayed silent through a crash.
# This prints each milestone line as soon as it is written (flushed) and ends with the run's own exit code.
MILESTONE = re.compile(r"gate passed|GATE FAILED|pre-build \[|NOT OK|NOT PASSED|STOPPED|HALT|build attempt|build OK|"
                       r"package attempt|package OK|dist/bin sweep|BUILD-VERIFY|BUILD OK|INSTALL OK|POST-INSTALL|"
                       r"REPLAY|timings|CHECK-CHANGE|\bFAIL\b|\[FAIL\]|SKIPPED|Traceback|Error:|^exit -?\d+$", re.I)
EXIT = re.compile(r"^exit (-?\d+)$")


def latest_log(cmd=None, folder=None):
    """The newest window log, or the newest of one command (build-run, post-install, ...)."""
    d = Path(folder) if folder else task.STATE.parent / "windows"
    logs = sorted(p for p in d.glob("*.log") if not cmd or f"-{cmd}-" in p.name or p.stem.endswith(f"-{cmd}"))
    return logs[-1] if logs else None


def follow(path, say=print, poll=2.0, sleep=time.sleep, timeout=None, every=False, clock=time.time):
    """Print each milestone line (every line with every=True) of a window log as it is written. -> the run's exit code
    once its "exit N" line arrives, or None at `timeout` seconds."""
    seen, start = 0, clock()
    while True:
        p = Path(path)
        text = read_log(p) if p.is_file() else ""
        lines = text.splitlines()
        if text and not text.endswith(("\n", "\r")):
            lines = lines[:-1]                       # a line still being written waits for its end
        for l in lines[seen:]:
            s = l.strip().lstrip("\ufeff")
            if every or MILESTONE.search(s):
                say(s)
            m = EXIT.match(s)
            if m:
                return int(m.group(1))
        seen = len(lines)
        if timeout is not None and clock() - start >= timeout:
            return None
        sleep(poll)
