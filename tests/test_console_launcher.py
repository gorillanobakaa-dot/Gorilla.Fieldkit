"""A launcher naming pythonw.exe still answers in a person's window (2026-12-14: `fk review` printed nothing in
PowerShell 5.1). The Windows test builds that launcher as pip does, runs it in a real console and reads the screen."""
import ast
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
               creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=180,
               startupinfo=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0))     # a real console, not shown
    screen = out.read_text(encoding="utf-8")
    assert "rc=0" in screen and "fieldkit " in screen, screen


def test_console_python_is_the_reverse_of_windowless():
    yes = lambda p: True
    assert nowindow.console_python(r"C:\p\pythonw.exe", "win32", yes) == r"C:\p\python.exe"
    assert nowindow.console_python(r"C:\p\python.exe", "win32", yes) == r"C:\p\python.exe"
    assert nowindow.console_python("/usr/bin/python3", "linux", yes) == "/usr/bin/python3"


def bare_pip_calls(source):
    """-> line numbers of argv lists that start pip with the interpreter we happen to run under."""
    lines = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) > 2:
            first, rest = ast.unparse(node.elts[0]), [getattr(e, "value", None) for e in node.elts[1:3]]
            if rest == ["-m", "pip"] and ("sys.executable" in first or "_python(" in first):
                lines.append(node.lineno)
    return lines


def test_every_pip_run_goes_through_the_one_helper():
    bad = [f"{p.relative_to(ROOT).as_posix()}:{n}" for p in sorted((ROOT / "fieldkit").rglob("*.py"))
           if p.name != "nowindow.py" for n in bare_pip_calls(p.read_text(encoding="utf-8-sig"))]
    assert not bad, f"use nowindow.pip(...): under pythonw this rewrites fk.exe so it prints nothing: {bad}"


def test_the_source_check_can_fail():
    assert bare_pip_calls('run([sys.executable, "-m", "pip", "install", "x"])') == [1]
    assert bare_pip_calls('run([_python(root), "-m", "pip", "install"])') == [1]
    assert not bare_pip_calls('run([str(venv_py), "-m", "pip", "install"])')


def test_pip_helper_names_the_console_interpreter(monkeypatch):
    monkeypatch.setattr(nowindow, "console_python", lambda p, *a: p.replace("pythonw", "python"))
    monkeypatch.setattr(sys, "executable", "pythonw.exe")
    assert nowindow.pip("install", "x") == ["python.exe", "-m", "pip", "install", "x"]


def test_a_hook_or_worker_is_left_without_a_window(monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    assert not nowindow.attach_terminal(argv0="C:/x/fieldkit/__main__.py")
    assert sys.stdout is None
