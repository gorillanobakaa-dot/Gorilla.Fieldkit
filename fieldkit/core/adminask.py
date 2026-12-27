"""The one door before any administrator prompt (G19.202).

Asking Windows for administrator rights is a person's choice at a real terminal: never a model's, a gate's or a test's.
"""
import os
import sys


def may_ask_admin():
    if any(os.environ.get(k) for k in ("CI", "PYTEST_CURRENT_TEST", "FIELDKIT_SWEEP_MARK")):
        return False
    try:
        return bool(sys.stdin and sys.stdin.isatty())
    except (ValueError, OSError):
        return False


def shell_runas(exe, params, cwd=None):
    """ShellExecuteW "runas" behind the door; 5 (access denied, <= 32 like every refusal) when no person is at a terminal."""
    import ctypes
    return (may_ask_admin() and ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, cwd, 1)) or 5
