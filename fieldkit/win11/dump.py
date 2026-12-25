"""Proof of why Windows Explorer crashes, kept on this computer only.

    fieldkit win11 explorer-dump            wait; when Explorer next crashes, write a full dump into state/explorer-dumps
    fieldkit win11 explorer-dump --print    show the command, start nothing

Windows Error Reporting is off here (telemetry cut) and stays off, so there is no crash record. Sysinternals ProcDump
(`sysinternals_dir` in fieldkit.local.json) watches instead: nothing is sent anywhere. The dump holds Explorer's
memory (file names, window titles), so it stays in the git-ignored state/ folder. It runs until a crash; stop it with
Ctrl+C, not from Task Manager (ending a debugger can end what it watches). The Sysinternals license is the owner's to
accept, once, on the mandate's approve screen (`fieldkit who license`): until then nothing is started.
"""
import sys
from pathlib import Path

from fieldkit import proc as fkproc

from ..core import settings


def eula_accepted():
    import winreg
    for key in (r"Software\Sysinternals\ProcDump", r"Software\Sysinternals"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                if winreg.QueryValueEx(k, "EulaAccepted")[0] == 1:
                    return True
        except OSError:
            pass
    return False


def command(exe, folder):
    return [str(exe), "-e", "-ma", "-w", "explorer.exe", str(folder)]


def run(print_only=False, out=print, platform=sys.platform, accepted=eula_accepted, runner=fkproc.run,
        tools=None, folder=None):
    if platform != "win32":
        out("not-this-platform: Windows Explorer exists only on Windows")
        return 0
    tools = tools or settings.expand(settings.local_settings().get("sysinternals_dir"), strict=False)
    exe = Path(tools) / "procdump64.exe" if tools else None
    if not exe or not exe.is_file():
        out('REFUSED: no procdump64.exe. Set "sysinternals_dir" in fieldkit.local.json to the Sysinternals folder')
        return 2
    folder = Path(folder or settings.state_root() / "state" / "explorer-dumps")
    argv = command(exe, folder)
    if print_only:
        out(" ".join(f'"{a}"' if " " in a else a for a in argv))
        return 0
    if not accepted():
        out("REFUSED: the Sysinternals license is not accepted yet. Your one yes on the mandate accepts it "
            "(the line sysinternals-license).\nNEXT: fieldkit who license")
        return 3
    folder.mkdir(parents=True, exist_ok=True)
    out(f"waiting for Explorer to crash; the dump goes to {folder} (Ctrl+C stops watching)")
    return 0 if runner(argv).returncode in (0, 1) else 1
