"""elevate - run an admin script unattended: ONE "Yes" on the UAC prompt from the person at the keyboard, everything else logged.

An AI session runs at medium integrity and cannot (and must not) raise itself; the person clicks Yes once, whenever
they pass the computer, and the agent reads the result from a log. The script itself decides what is safe (fail
closed, own rollback); this tool only launches and waits.

  elevate.py check                         is this shell already elevated? (the right test: the BUILTIN role, not
                                           IsInRole('Administrator'), which names a group that does not exist)
  elevate.py run SCRIPT.ps1 [--log LOG]    put the UAC prompt on screen for SCRIPT (a .ps1), transcript to LOG
                                           (default: <script folder>/results/elevated-<time>.log); returns at once
  elevate.py wait LOG --marker TEXT [--timeout MIN]
                                           wait until LOG contains TEXT (exit 0) or the timeout passes (exit 3);
                                           prints the log's last --tail lines (default 40)

Windows only. On Linux use `pkexec` or `sudo` with a script you reviewed; the same wait works on any log.
An unattended caller (an AI session, a gate, a test) has no terminal: `run` then asks nobody, prints the exact command for
your own terminal and exits 4 (refused). Queue it instead: fieldkit inbox add "Run SCRIPT" WHY "python -m fieldkit.kits.elevate run SCRIPT" --kind hardline
Exit codes: 0 ok, 1 failure, 2 usage, 3 timed out, 4 refused (nobody was asked).
"""
import sys

if __name__ == "__main__" and not __package__:       # started by its path: the folder that holds `fieldkit` comes first
    sys.path[0] = __file__.replace("\\", "/").rsplit("/fieldkit/kits/", 1)[0]
from fieldkit import proc as fkproc
import argparse
import base64
import datetime as dt
import pathlib
import subprocess
import time

IS_ADMIN = ("([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent())"
            ".IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)")


def ps(command):
    if sys.platform != "win32":
        return subprocess.CompletedProcess([], 1, "", "not-this-platform: Windows only")
    return fkproc.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True)


_PS = ps


def launch_command(script, log, close=False):
    """The PowerShell line that starts SCRIPT elevated with a transcript (separate so a test can read it). The window
    stays open for the person to read, unless `close`: a harness helper closes its window when it ends (2026-10-18:
    admin windows were once left open on screen)."""
    # -EncodedCommand (base64 of UTF-16LE): no quoting layer can break, whatever the paths hold
    # (2026-10-13: nested single quotes broke the first version on its first real use)
    return "Start-Process powershell -Verb RunAs -ArgumentList " + \
        f"'-NoProfile -ExecutionPolicy Bypass {'' if close else '-NoExit '}-EncodedCommand {base64.b64encode(inner_command(script, log).encode('utf-16-le')).decode()}'"


def inner_command(script, log):
    q = lambda s: "'" + str(s).replace("'", "''") + "'"           # a PowerShell single-quoted literal
    return (f"Start-Transcript -Path {q(log)} | Out-Null; try {{ & {q(script)} }} "
            f"catch {{ Write-Host \"ERROR: $_\" }} finally {{ Write-Host 'ELEVATE: script finished'; "
            f"Stop-Transcript | Out-Null }}")


def cmd_check(a):
    r = ps(IS_ADMIN)
    elevated = r.stdout.strip() == "True"
    print("elevated" if elevated else "not elevated (medium integrity): `run` puts a UAC prompt on screen")
    return 0


def cmd_run(a):
    script = pathlib.Path(a.script).resolve()
    if script.suffix.lower() != ".ps1" or not script.is_file():
        print(f"{script}: not a .ps1 file")
        return 2
    log = pathlib.Path(a.log) if a.log else script.parent / "results" / f"elevated-{dt.datetime.now():%Y%m%d-%H%M%S}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    from fieldkit.core.adminask import REFUSED, may_ask_admin, refusal
    if not may_ask_admin():
        print(refusal("elevate", f'python -m fieldkit.kits.elevate run "{script}"'))
        return REFUSED
    r = ps(launch_command(script, log, close=getattr(a, "close", False)))
    if r.returncode:
        print(r.stderr.strip()[:500] or "the UAC prompt was refused")
        return 1
    print(f"UAC prompt on screen for {script.name}; log: {log}\nNEXT: python -m fieldkit.kits.elevate wait \"{log}\" --marker \"ELEVATE: script finished\"")
    return 0


def wait(log, marker, timeout_min, poll=10.0):
    end = time.monotonic() + timeout_min * 60
    log = pathlib.Path(log)
    while time.monotonic() < end:
        if log.is_file():
            text = log.read_bytes().decode("utf-8", "replace").replace("\x00", "")  # transcripts can be UTF-16
            if marker in text:
                return True, text
        time.sleep(poll)
    return False, ""


def cmd_wait(a):
    ok, text = wait(a.log, a.marker, a.timeout)
    if not ok:
        print(f"no '{a.marker}' in {a.log} after {a.timeout} min (was Yes clicked?)")
        return 3
    lines = [l for l in text.splitlines() if l.strip() and not l.startswith("*")]
    print("\n".join(lines[-a.tail:]))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="say whether this shell is already elevated").set_defaults(fn=cmd_check)
    p = sub.add_parser("run", help="run a script behind one administrator prompt")
    p.add_argument("script")
    p.add_argument("--log", default="")
    p.add_argument("--close", action="store_true", help="close the admin window when the script ends (harness helpers)")
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("wait", help="wait for a marker in the script's log")
    p.add_argument("log")
    p.add_argument("--marker", required=True)
    p.add_argument("--timeout", type=float, default=120)
    p.add_argument("--tail", type=int, default=40)
    p.set_defaults(fn=cmd_wait)
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):   # a transcript starts with a BOM; cp1252 consoles crashed on it (2026-10-13)
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
