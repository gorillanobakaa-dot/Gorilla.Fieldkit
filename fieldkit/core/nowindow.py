"""No console window flashes (open item 38, 2026-10-28).

On Windows every console program started by a process with no console of its own gets a fresh black window. Hooks run
once per tool call, so the owner saw one flash per call. Two parts:
- hooks and background workers run under pythonw.exe (`windowless`), which has no console;
- a process with no console starts every child with CREATE_NO_WINDOW (`install`, which wraps subprocess.Popen), so
  git, gh and the helpers it starts stay hidden too.
pythonw has no stdout unless the parent passes pipes: `ensure_stdio` gives a hook a real stdout (fd 1, else the null
device), so a deny printed as JSON still reaches the caller; the exit code never depended on it.
"""
import os
import subprocess
import sys
from pathlib import Path, PureWindowsPath

NO_WINDOW = 0x08000000                 # CREATE_NO_WINDOW


def windowless(python, platform=None, exists=None):
    """-> the pythonw.exe beside a python.exe on Windows when it exists, else `python` unchanged."""
    if (platform or sys.platform) != "win32":
        return python
    p = PureWindowsPath(str(python))
    if p.name.lower() != "python.exe":
        return python
    w = str(p.with_name("pythonw.exe"))
    return w if (exists or os.path.isfile)(w) else python


def console_python(python, platform=None, exists=None):
    """-> python.exe beside a pythonw.exe on Windows when it exists, else `python` unchanged. The reverse of
    `windowless`, for whatever writes a program a person types (pip writes its caller into fk.exe)."""
    if (platform or sys.platform) != "win32":
        return python
    p = PureWindowsPath(str(python))
    if p.name.lower() != "pythonw.exe":
        return python
    c = str(p.with_name("python.exe"))
    return c if (exists or os.path.isfile)(c) else python


LAUNCHERS = ("fk", "fieldkit", "pfind")     # what a person types (pyproject [project.scripts])


def pip(*args, python=None):
    """-> the argv for one pip run, always under a console interpreter: pip writes the interpreter that runs it into
    the launchers, and under pythonw.exe that left fk.exe printing nothing. Every install goes through here."""
    return [console_python(str(python or sys.executable)), "-m", "pip", *args]


def attach_terminal(argv0=None):
    """A person's `fk` / `fieldkit` whose launcher names pythonw.exe starts with no stdin, stdout or stderr, so every
    command printed nothing and returned (2026-12-14: `fk review` in PowerShell 5.1; pip run by a windowless updater
    had written the launchers). Take the terminal of the launcher that waits for us. Redirected streams stay as they
    are; a hook or worker (`pythonw -m fieldkit`) is left alone. -> True when a stream was connected."""
    name = PureWindowsPath(str(sys.argv[0] if argv0 is None else argv0)).stem.lower()
    missing = [s for s in ("stdin", "stdout", "stderr") if getattr(sys, s) is None]
    if sys.platform != "win32" or name not in LAUNCHERS or not missing:
        return False
    import ctypes
    import msvcrt
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.SetStdHandle.argtypes = [wintypes.DWORD, wintypes.HANDLE]
    if not k.AttachConsole(0xFFFFFFFF) and ctypes.get_last_error() != 5:      # 5: already attached
        return False
    done = False
    for stream in missing:
        fd, mode, std = {"stdin": (0, "r", -10), "stdout": (1, "w", -11), "stderr": (2, "w", -12)}[stream]
        try:
            opened = os.open("CONIN$" if fd == 0 else "CONOUT$", os.O_RDWR)
            if opened != fd:
                os.dup2(opened, fd)
                os.close(opened)
            k.SetStdHandle(std & 0xFFFFFFFF, msvcrt.get_osfhandle(fd))
            f = open(fd, mode, encoding="utf-8", errors="replace", closefd=False, buffering=1)
        except OSError:
            continue
        setattr(sys, stream, f)
        setattr(sys, f"__{stream}__", f)
        done = True
    if done:
        sys.executable = console_python(sys.executable)     # our own children print to the same window
    return done


def has_console(platform=None):
    """True when this process owns a console (False on pythonw, and always off Windows: nothing to hide)."""
    if (platform or sys.platform) != "win32":
        return True
    try:
        import ctypes
        return bool(ctypes.windll.kernel32.GetConsoleWindow())
    except (AttributeError, OSError):
        return True


def flags(creationflags=0, platform=None):
    """-> creationflags with CREATE_NO_WINDOW added on Windows."""
    return creationflags | NO_WINDOW if (platform or sys.platform) == "win32" else creationflags


_installed = False
# fieldkit.proc sets this when the process has a console that its children inherit: no console of their own then.
shared = False


def install(force=False, platform=None):
    """Wrap subprocess.Popen so a child of a console-less Windows process starts with CREATE_NO_WINDOW. A child that
    asked for its own console (CREATE_NEW_CONSOLE) or a detached one is left as asked. -> True when installed."""
    global _installed
    if _installed or (platform or sys.platform) != "win32" or not (force or not has_console(platform)):
        return False
    real = subprocess.Popen.__init__

    def init(self, *a, **kw):
        cf = kw.get("creationflags") or 0
        if not shared and not cf & (0x00000010 | 0x00000008):        # CREATE_NEW_CONSOLE, DETACHED_PROCESS
            kw["creationflags"] = cf | NO_WINDOW
        real(self, *a, **kw)

    subprocess.Popen.__init__ = init
    _installed = True
    return True


def ensure_stdio():
    """A pythonw process may have no stdout/stderr: use fd 1/2 when the parent gave pipes, else the null device."""
    for name, fd in (("stdout", 1), ("stderr", 2)):
        if getattr(sys, name) is None:
            try:
                os.fstat(fd)
                setattr(sys, name, os.fdopen(fd, "w", encoding="utf-8", closefd=False))
            except OSError:
                setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    if sys.stdin is None:
        sys.stdin = open(os.devnull, "r", encoding="utf-8")


def prepare():
    """What every hook / worker entry point calls first."""
    ensure_stdio()
    return install()
