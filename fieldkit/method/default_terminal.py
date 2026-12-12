"""Which program opens a console window: Windows Terminal (tabs, Ctrl+click links, readable text) or the old window.

    fieldkit default-terminal status [--json]        what opens cmd.exe, PowerShell and every console program now
    fieldkit default-terminal set [wt|conhost|auto]  wt (default): Windows Terminal; conhost: the old window; auto: Windows decides
    fieldkit default-terminal undo                   puts back what was there before the first `set`

How it works (Windows 11): two values under HKCU\\Console\\%%Startup name the program that hosts a console:
DelegationConsole and DelegationTerminal. The same switch is Settings > System > For developers > Terminal, or
Windows Terminal > Settings > Startup > Default terminal application. Per user, no administrator rights. Programs
started after the change use it; open windows stay as they are.

Before the first change the old values are saved to ~/.fieldkit/default-terminal/before.json; `undo` writes them back.
`fieldkit install` and `fieldkit update` call `set wt --if-unset`: a choice the user already made is never changed.
On Linux and macOS there is nothing to switch: it reports not-this-platform and exits 0.
Exit 0 done or nothing to do, 1 the registry could not be written, 2 bad usage, 3 Windows Terminal is not installed.
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

KEY = r"Console\%%Startup"
#: Windows Terminal's published host GUIDs (stable channel) and the old console host; zeros = let Windows decide
CHOICES = {
    "wt": ("{2EACA947-7F5F-4CFA-BA87-8F7FBEEFBE69}", "{E12CFF52-A866-4C77-9A90-F570A7AA2C6B}"),
    "conhost": ("{B23D10C0-E52E-411E-9D5B-C09FDF709C7D}", "{B23D10C0-E52E-411E-9D5B-C09FDF709C7D}"),
    "auto": ("{00000000-0000-0000-0000-000000000000}", "{00000000-0000-0000-0000-000000000000}"),
}
NAMES = ("DelegationConsole", "DelegationTerminal")


def state_dir():
    return Path(os.environ.get("FIELDKIT_DEFAULT_TERMINAL_DIR") or Path.home() / ".fieldkit" / "default-terminal")


def name_of(values):
    """-> wt | conhost | auto | other, from the two GUIDs (a missing value counts as auto)."""
    pair = tuple((v or CHOICES["auto"][0]).upper() for v in values)
    return next((n for n, p in CHOICES.items() if tuple(g.upper() for g in p) == pair), "other")


class Registry:
    """The two values in HKCU; a test passes a dict instead."""

    def read(self):
        import winreg
        out = []
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
                for n in NAMES:
                    try:
                        out.append(winreg.QueryValueEx(k, n)[0])
                    except FileNotFoundError:
                        out.append(None)
        except FileNotFoundError:
            out = [None, None]
        return out

    def write(self, values):
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as k:
            for n, v in zip(NAMES, values):
                winreg.SetValueEx(k, n, 0, winreg.REG_SZ, v)


def wt_installed():
    return bool(shutil.which("wt") or shutil.which("wt.exe"))


def status(reg):
    values = reg.read()
    return {"now": name_of(values), "values": dict(zip(NAMES, values)), "windows_terminal": wt_installed()}


def set_choice(choice, reg, if_unset=False, have_wt=wt_installed):
    """-> (exit code, message). Saves the old values once before the first change."""
    if choice not in CHOICES:
        return 2, f"unknown choice {choice}: wt, conhost or auto"
    values = reg.read()
    now = name_of(values)
    if if_unset and now != "auto":
        return 0, f"left as {now}: the user chose it"
    if choice == "wt" and not have_wt():
        return 3, "Windows Terminal is not installed: winget install Microsoft.WindowsTerminal, then run this again"
    if now == choice:
        return 0, f"already {choice}"
    before = state_dir() / "before.json"
    if not before.exists():
        before.parent.mkdir(parents=True, exist_ok=True)
        before.write_text(json.dumps(dict(zip(NAMES, values))), encoding="utf-8")
    try:
        reg.write(CHOICES[choice])
    except OSError as e:
        return 1, f"could not write HKCU\\{KEY}: {e}"
    if name_of(reg.read()) != choice:                 # verify the artefact, not the call
        return 1, f"wrote HKCU\\{KEY} but it reads back as {name_of(reg.read())}"
    return 0, f"set to {choice}: new console windows open in {'Windows Terminal' if choice == 'wt' else choice}"


def undo(reg):
    before = state_dir() / "before.json"
    if not before.exists():
        return 0, "nothing to undo: no change was made by fieldkit default-terminal"
    old = json.loads(before.read_text(encoding="utf-8"))
    values = [old.get(n) or CHOICES["auto"][i] for i, n in enumerate(NAMES)]
    reg.write(values)
    before.unlink()
    return 0, f"put back: {name_of(values)}"


def main(argv=None, prog="fieldkit default-terminal", reg=None):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", nargs="?", default="status", choices=["status", "set", "undo"])
    ap.add_argument("choice", nargs="?", default="wt")
    ap.add_argument("--if-unset", action="store_true", help="set: only when Windows still decides (install, update)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if sys.platform != "win32" and reg is None:
        print(json.dumps({"status": "not-this-platform"}) if a.json else
              "not-this-platform: only Windows has a default console host to switch")
        return 0
    reg = reg or Registry()
    if a.action == "status":
        s = status(reg)
        if a.json:
            print(json.dumps(s))
        else:
            print(f"console windows open in: {s['now']}  (Windows Terminal installed: {'yes' if s['windows_terminal'] else 'no'})")
            if s["now"] != "wt":
                print("NEXT: fieldkit default-terminal set wt")
        return 0
    rc, msg = set_choice(a.choice, reg, a.if_unset) if a.action == "set" else undo(reg)
    print(json.dumps({"rc": rc, "message": msg}) if a.json else msg)
    if rc == 0 and a.action == "set" and msg.startswith("set to"):
        try:
            from . import undo as journal
            journal.record_command("setting", "you changed the default terminal to " + a.choice,
                                   [sys.executable, "-m", "fieldkit", "default-terminal", "undo"])
        except Exception:  # noqa: BLE001 - the journal never breaks the change
            pass
    if rc == 0 and a.action == "set" and not a.json:
        print("NEXT: open a new PowerShell or cmd window to see it; undo with fieldkit default-terminal undo")
    return rc


if __name__ == "__main__":
    sys.exit(main())
