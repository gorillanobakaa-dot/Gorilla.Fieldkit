"""Run a command at a real terminal, type into it, and return its screen: a console of its own on Windows, a pty elsewhere.
A pipe hides what a person would see: on 2026-12-07 `fieldkit find` was an empty screen in every Windows terminal.
Each line is typed when its question stands on the screen, as a person types it: Fieldkit throws away keys pressed
before a question (fieldkit/asking.py)."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

QUIET = 1.5      # seconds the cursor stands after a prompt before the next line is typed
LONG = 30        # seconds of silence after which it is typed anyway (a question with no prompt of its own)


def _environment():
    from fieldkit.capture.cleanslate import AGENT_ENV
    return {k: v for k, v in os.environ.items() if k not in AGENT_ENV}


def screen(args, typed, timeout=180):
    """`typed` is text with \\n for Enter, typed one line per question."""
    if sys.platform == "win32":
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "screen.txt"
            hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
            subprocess.run([sys.executable, __file__, str(out), typed, *args], creationflags=subprocess.CREATE_NEW_CONSOLE,
                           startupinfo=hidden, env=_environment(), timeout=timeout, check=True)
            return out.read_text(encoding="utf-8")
    import pty
    import select
    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe(args[0], args, _environment())
    said, end = b"", time.monotonic() + timeout
    lines, last = typed.splitlines(True), time.monotonic()
    while time.monotonic() < end:
        if lines and _waits(time.monotonic() - last, said != b"" and not said.endswith(b"\n")):
            os.write(fd, lines.pop(0).encode())
            last = time.monotonic()
        if select.select([fd], [], [], 0.2)[0]:
            try:
                got = os.read(fd, 65536)
            except OSError:                                  # Linux: the other end is closed
                break
            if not got:
                break
            said, last = said + got, time.monotonic()
    else:
        os.kill(pid, 9)
    os.waitpid(pid, 0)
    return said.decode("utf-8", "replace").replace("\r\n", "\n")


def _waits(quiet, at_prompt):
    return quiet >= (QUIET if at_prompt else LONG)


def _windows_console(out, typed, args):
    import ctypes
    from ctypes import wintypes

    class Key(ctypes.Structure):
        _fields_ = [("down", wintypes.BOOL), ("repeat", wintypes.WORD), ("code", wintypes.WORD), ("scan", wintypes.WORD),
                    ("char", wintypes.WCHAR), ("state", wintypes.DWORD)]

    class Event(ctypes.Structure):
        _fields_ = [("type", wintypes.WORD), ("key", Key)]

    class Info(ctypes.Structure):
        _fields_ = [("size", wintypes._COORD), ("cursor", wintypes._COORD), ("attributes", wintypes.WORD),
                    ("window", wintypes.SMALL_RECT), ("largest", wintypes._COORD)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE]
    keyboard, display = (k.CreateFileW(name, 0xC0000000, 3, None, 3, 0, None) for name in ("CONIN$", "CONOUT$"))
    done, info = wintypes.DWORD(), Info()

    def type_line(line):
        events = [Event(1, Key(down, 1, 0x0D if c == "\n" else 0, 0, "\r" if c == "\n" else c, 0)) for c in line for down in (1, 0)]
        if not k.WriteConsoleInputW(wintypes.HANDLE(keyboard), (Event * len(events))(*events), len(events), ctypes.byref(done)):
            raise ctypes.WinError(ctypes.get_last_error())

    def cursor():
        k.GetConsoleScreenBufferInfo(wintypes.HANDLE(display), ctypes.byref(info))
        return info.cursor.X, info.cursor.Y
    lines, seen, last = typed.splitlines(True), cursor(), time.monotonic()
    child = subprocess.Popen(args)
    while child.poll() is None:
        now = cursor()
        if now != seen:
            seen, last = now, time.monotonic()
        if lines and _waits(time.monotonic() - last, now[0] > 0):
            type_line(lines.pop(0))
            last = time.monotonic()
        time.sleep(0.2)
    cursor()
    rows, text = [], ctypes.create_unicode_buffer(info.size.X + 1)
    for y in range(info.cursor.Y + 1):
        k.ReadConsoleOutputCharacterW(wintypes.HANDLE(display), text, info.size.X, wintypes._COORD(0, y), ctypes.byref(done))
        rows.append(text[:done.value].rstrip())
    Path(out).write_text("\n".join(rows), encoding="utf-8")


if __name__ == "__main__":
    _windows_console(sys.argv[1], sys.argv[2], sys.argv[3:])


def has_row(seen, number, label):
    """A menu row, in either wording: `1. Label` or `Type 1 for: Label`. Match the label, never the lead-in."""
    import re
    return re.search(rf"(?m)^\s*(?:{number}\. |Type {number} for: ){re.escape(label)}\s*$", seen) is not None
