"""The one door before any administrator prompt (G19.202).

Asking Windows for administrator rights is a person's choice: a person at a real terminal, or a person's own click
(`FIELDKIT_PERSON_CLICK`, set by the Explorer action and the HDMI shortcut), never a model's, a gate's or a test's.
A process that is already elevated raises no prompt, so it passes. Every allowed prompt leaves one bounded record
(`state/admin-asks.jsonl`: time, pid, program, parent, command line) that `fieldkit who asked-admin` reads first.
"""
import json
import os
import sys
import time

MARKS = ("CI", "PYTEST_CURRENT_TEST", "FIELDKIT_SWEEP_MARK")
CLICK = "FIELDKIT_PERSON_CLICK"
KEEP = 200
REFUSED = 4  # exit code of a tool whose prompt the door refused


def is_elevated():
    try:
        import ctypes
        return sys.platform == "win32" and bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError, ImportError):
        return False


def ledger():
    if os.environ.get("FIELDKIT_ADMIN_ASKS"):
        return os.environ["FIELDKIT_ADMIN_ASKS"]
    from fieldkit.core import settings
    return str(settings.ROOT / "state" / "admin-asks.jsonl")


def _note(path=None, now=None):
    """One record per allowed prompt, the file kept to the last KEEP lines."""
    path = path or ledger()
    parent = None
    try:
        import psutil
        p = psutil.Process().parent()
        parent = p.name() if p else None
    except Exception:
        pass
    row = {"t": now or time.time(), "pid": os.getpid(), "program": os.path.basename(sys.executable),
           "parent": parent, "cmd": " ".join(sys.argv)[:400]}
    try:
        old = []
        if os.path.isfile(path) and os.path.getsize(path) < 1_000_000:
            with open(path, encoding="utf-8", errors="replace") as f:
                old = f.read().splitlines()[-(KEEP - 1):]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = "%s.%d.tmp" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("\n".join(old + [json.dumps(row)]) + "\n")
        from fieldkit.core import heldfile
        heldfile.replace_quiet(tmp, path)
    except OSError:
        pass  # a record that cannot be written never stops the person's own request


def may_ask_admin(record=True):
    if is_elevated():
        return True
    if any(os.environ.get(k) for k in MARKS):
        return False
    try:
        ok = bool(os.environ.get(CLICK) or (sys.stdin and sys.stdin.isatty()))
    except (ValueError, OSError):
        ok = False
    if ok and record:
        _note()
    return ok


def refusal(what, command):
    """Two lines: what was not asked, and the exact command for the person's own terminal."""
    return ("%s: no person at a terminal, so administrator rights were NOT asked for; nothing was started.\n"
            "NEXT: in your own terminal run: %s" % (what, command))


def declined(rc):
    """What a ShellExecute return <= 32 means: 5 = the door refused (nobody was asked), else Windows' own code."""
    return "nobody was asked (no person at a terminal): run this in your own terminal" if rc == 5 else f"UAC prompt declined or failed (code {rc})"


def shell_runas(exe, params, cwd=None):
    """ShellExecuteW "runas" behind the door; 5 (access denied, <= 32 like every refusal) when nobody was asked."""
    import ctypes
    return (may_ask_admin() and ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, cwd, 1)) or 5
