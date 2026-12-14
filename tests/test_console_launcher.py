"""A launcher naming pythonw.exe still answers in a person's window (2026-12-14: `fk review` printed nothing in
PowerShell 5.1). The Windows test builds that launcher as pip does, runs it in a real console and reads the screen."""
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit import proc as fkproc
from fieldkit.core import nowindow

ROOT = Path(__file__).resolve().parents[1]

# runs inside its own console: start the launcher as a shell does, then save what the screen shows
IN_CONSOLE = r'''
import ctypes, subprocess, sys
from ctypes import wintypes as w
launcher, out = sys.argv[1], sys.argv[2]
con = open("CONOUT$", "w")
rc = subprocess.run([launcher, "--version"], stdin=open("CONIN$"), stdout=con, stderr=con, timeout=120).returncode
class COORD(ctypes.Structure):
    _fields_ = [("X", w.SHORT), ("Y", w.SHORT)]
k = ctypes.WinDLL("kernel32")
k.CreateFileW.restype = w.HANDLE
h = w.HANDLE(k.CreateFileW("CONOUT$", 0xC0000000, 3, None, 3, 0, None))
lines = []
for y in range(40):
    buf, n = ctypes.create_unicode_buffer(400), w.DWORD()
    k.ReadConsoleOutputCharacterW(h, buf, 300, COORD(0, y), ctypes.byref(n))
    lines.append(buf.value.rstrip())
open(out, "w", encoding="utf-8").write(f"rc={rc}\n" + "\n".join(lines))
'''


@pytest.mark.skipif(sys.platform != "win32", reason="Windows launchers and consoles")
def test_pythonw_launcher_prints_in_a_real_console(tmp_path, monkeypatch):
    from pip._vendor.distlib.scripts import ScriptMaker

    maker = ScriptMaker(None, str(tmp_path))
    maker.executable = str(Path(sys.executable).with_name("pythonw.exe"))
    maker.variants = {""}
    launcher = next(p for p in maker.make("fk = fieldkit.aliases:main") if p.endswith(".exe"))
    (tmp_path / "in_console.py").write_text(IN_CONSOLE, encoding="utf-8")
    out = tmp_path / "screen.txt"
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    python = nowindow.console_python(sys.executable)
    fkproc.run([python, str(tmp_path / "in_console.py"), launcher, str(out)],
               creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=180)
    screen = out.read_text(encoding="utf-8")
    assert "rc=0" in screen and "fieldkit " in screen, screen


def test_console_python_is_the_reverse_of_windowless():
    yes = lambda p: True
    assert nowindow.console_python(r"C:\p\pythonw.exe", "win32", yes) == r"C:\p\python.exe"
    assert nowindow.console_python(r"C:\p\python.exe", "win32", yes) == r"C:\p\python.exe"
    assert nowindow.console_python("/usr/bin/python3", "linux", yes) == "/usr/bin/python3"


def test_pip_never_runs_under_pythonw(monkeypatch):
    monkeypatch.setattr(nowindow, "console_python", lambda p, *a: p.replace("pythonw", "python"))
    seen = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: seen.append(a[0]))
    fkproc.run(["pythonw.exe", "-m", "pip", "install", "x"])
    fkproc.run(["pythonw.exe", "-m", "fieldkit", "zero"])
    assert [s[0] for s in seen] == ["python.exe", "pythonw.exe"]


def test_a_hook_or_worker_is_left_without_a_window(monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    assert not nowindow.attach_terminal(argv0="C:/x/fieldkit/__main__.py")
    assert sys.stdout is None
