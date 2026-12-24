"""`fk NAME` in a real Windows console shows the command's own output (2026-12-01: `fk inbox` printed one line only).

A pipe does not reproduce it, so powershell.exe gets a console of its own and its screen is read back."""
import shutil
import subprocess
import sys

import pytest

from fieldkit import aliases as A, completion, proc


@pytest.mark.skipif(sys.platform != "win32", reason="a Windows console")
def test_fk_exe_under_powershell_shows_the_output_of_the_command(tmp_path):
    fk = shutil.which("fk")
    assert fk, "fk.exe is not installed"
    screen, script = tmp_path / "screen.txt", tmp_path / "run.ps1"
    script.write_text(f"""Clear-Host
'q' | & '{fk}' inbox      # a piped stdin: the captured list (a real console opens the interactive inbox)
$ui = $Host.UI.RawUI
$area = New-Object System.Management.Automation.Host.Rectangle 0, 0, ($ui.BufferSize.Width - 1), $ui.CursorPosition.Y
$text = -join ($ui.GetBufferContents($area) | ForEach-Object {{ $_.Character }})
Set-Content -Path '{screen}' -Value $text -Encoding UTF8
""", encoding="utf-8-sig")
    proc.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)], timeout=180,
             creationflags=subprocess.CREATE_NEW_CONSOLE,
             startupinfo=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0))       # a real console, not shown
    text = screen.read_text(encoding="utf-8-sig")
    assert "inbox = things only you" in text and "INBOX:" in text, text


def test_our_own_streams_with_a_console_open_are_not_detached(monkeypatch):
    monkeypatch.setattr(proc.sys, "platform", "win32")
    monkeypatch.setattr(proc, "_has_console", lambda: True)
    monkeypatch.setattr(proc, "_shared_console", lambda: True)
    kw = {"stdout": sys.__stdout__, "stderr": sys.__stderr__}
    assert proc._prepare(kw, (["python"],)) == kw               # no flag, and the keyboard stays

    class Wrapped:                                           # what the pager puts in front of them
        def __init__(self, fd):
            self.fileno = lambda: fd
    monkeypatch.setattr(proc.sys, "__stdout__", Wrapped(1))
    monkeypatch.setattr(proc.sys, "__stderr__", Wrapped(2))
    assert "creationflags" not in proc._prepare({"stdout": Wrapped(1), "stderr": Wrapped(2)}, (["python"],))
    other = proc._prepare({"stdout": Wrapped(7), "stderr": Wrapped(2)}, (["python"],))
    assert other["stdin"] == proc.subprocess.DEVNULL and "creationflags" not in other


def test_tab_is_a_menu_and_every_short_name_has_its_tooltip(capsys):
    script = completion.powershell_script("py", "here")
    assert "Set-PSReadLineKeyHandler -Key Tab -Function MenuComplete" in script and "Version.Major -ge 2" in script
    assert completion.main(["--tips", "--new", "--", "fk"]) == 0
    rows = dict(line.split("\t", 1) for line in capsys.readouterr().out.splitlines())
    names = A.load()[0]
    assert all(rows[n] == " ".join(names[n]["does"].split()) for n in names)
