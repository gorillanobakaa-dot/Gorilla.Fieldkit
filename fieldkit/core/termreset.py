"""Give a terminal back its normal input after a text-mode program (TUI) in it was stopped by PID (G14.69).

A TUI such as an agent CLI turns on mouse and focus reporting (modes 1000, 1002, 1003, 1004, 1006, 1015) and
bracketed paste (2004). Stopped by PID it never turns them off, and the shell left in that window then receives
"[I", "[O" and "[<35;x;yM" as typed text on every mouse move and Alt+Tab. Like a radio left on the wrong channel
after its operator left: someone has to turn the dial back. The stop-by-PID path records the window the program
ran in before stopping it and writes the "modes off" sequence there afterwards. It writes nothing else, and a
window it cannot reach is left as it is (the user can type `reset` / close it)."""
import os
import sys

MODES = (1000, 1002, 1003, 1004, 1005, 1006, 1015, 2004)
RESET = "".join(f"\x1b[?{m}l" for m in MODES) + "\x1b[?25h"   # modes off, cursor shown


def linux_tty_of(pid, proc="/proc"):
    """Linux/macOS: the terminal device a process writes to, or None (not a tty, gone, unreadable)."""
    if sys.platform == "win32":
        return None
    for fd in ("1", "2", "0"):
        try:
            t = os.readlink(os.path.join(proc, str(int(pid)), "fd", fd))
        except (OSError, ValueError):
            continue
        if t.startswith("/dev/pts/") or t.startswith("/dev/tty"):
            return t
    return None


def capture(pid, proc="/proc"):
    """Before the stop: where to send the reset. -> {"tty": path} | {"console_pid": pid} | {}"""
    if sys.platform == "win32":
        return {"console_pid": int(pid)}
    t = linux_tty_of(pid, proc)
    return {"tty": t} if t else {}


def _write_tty(path, opener=open):
    with opener(path, "w") as f:
        f.write(RESET)
    return True


def _write_console(pids):
    """Windows: attach to the console of the first live process of `pids` and write the reset there."""
    import ctypes
    k = ctypes.windll.kernel32
    if k.GetConsoleWindow():      # we own a console window: detaching it would cut our own children off (CI leak); reset_terminal() covers it
        return False
    for p in pids:
        k.FreeConsole()
        if not k.AttachConsole(int(p)):
            continue
        try:
            with open("CONOUT$", "w") as f:
                f.write(RESET)
            return True
        except OSError:
            continue
        finally:
            k.FreeConsole()
    return False


def restore(where, survivors=(), opener=open):
    """After the stop: write RESET to the recorded terminal. `survivors` = PIDs still in that console window
    (Windows: the parent shell). -> True when written, False when there was nothing reachable."""
    try:
        if where.get("tty"):
            return _write_tty(where["tty"], opener)
        if where.get("console_pid") is not None and sys.platform == "win32":
            return _write_console(list(survivors))
    except Exception:  # noqa: BLE001 - best effort: a window we cannot reach is left as it is
        return False
    return False
