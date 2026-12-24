"""No fieldkit code (Python, Rust, or Go) starts a child process except through the repo's no-console helper.

On Windows a console program started by a console-less parent (a hook, a watcher) gets its own conhost.exe; 60,000
piled up. fieldkit.proc / Rust proc helpers / Go SysProcAttr add DETACHED_PROCESS (or CREATE_NO_WINDOW for shells/shims)
when streams are redirected. A raw process start outside them fails here unless fieldkit/proc_allow.yaml lists it
with a reason."""
import subprocess
import sys
from pathlib import Path

import pytest
from fieldkit import no_console, proc

ROOT = Path(__file__).resolve().parent.parent
scan_source = no_console.scan_python_source
load_allow = no_console.load_allow
scan_tree = no_console.scan_tree


def test_no_raw_subprocess_in_fieldkit():
    new, stale = scan_tree(ROOT, load_allow(ROOT / "fieldkit" / "proc_allow.yaml"))
    assert not new, ("raw process start outside no-console helpers; route Python through fieldkit.proc, "
                     "Rust through #[cfg(windows)] creation_flags helper, Go through SysProcAttr helper, "
                     "or add KEY: REASON to fieldkit/proc_allow.yaml:\n  " + "\n  ".join(new))
    assert not stale, "stale proc_allow.yaml entries (no longer called): " + ", ".join(stale)


def test_scan_can_fail(tmp_path):
    pkg = tmp_path / "fieldkit"
    pkg.mkdir()
    (pkg / "a.py").write_text("import subprocess as sp\nfrom subprocess import Popen\nimport os\n"
                              "def f():\n    sp.run(['x'])\n    Popen(['y'])\n    os.system('z')\n    os.startfile('d')\n",
                              encoding="utf-8")
    (pkg / "proc.py").write_text("import subprocess\nsubprocess.run(['ok'])\n", encoding="utf-8")
    new, _ = scan_tree(tmp_path, {}, languages=("python",))
    assert [n.split(" ")[0] for n in new] == ["fieldkit/a.py:f:subprocess.run", "fieldkit/a.py:f:subprocess.Popen",
                                              "fieldkit/a.py:f:os.system"]
    (pkg / "b.py").write_text("import subprocess\ndef g():\n    x = subprocess.CREATE_NEW_CONSOLE\n"
                              "    y = getattr(subprocess, 'CREATE_NEW_CONSOLE', 16)\n    z = ['wt.exe', '-w', '0']\n",
                              encoding="utf-8")
    new_b = [n.split(" ")[0] for n in scan_tree(tmp_path, {}, languages=("python",))[0] if n.startswith("fieldkit/b.py")]
    assert new_b == ["fieldkit/b.py:g:CREATE_NEW_CONSOLE"] * 3
    (pkg / "b.py").write_text("import subprocess\ndef h():\n    x = getattr(subprocess, 'DETACHED_PROCESS', 0)\n"
                              "    y = 0x00000008 | 0x00000200\n    z = 8 + 0x0008\n    pipe(0x00000008)\n", encoding="utf-8")
    new_b = [n.split(" ")[0] for n in scan_tree(tmp_path, {}, languages=("python",))[0] if n.startswith("fieldkit/b.py")]
    assert new_b == ["fieldkit/b.py:h:DETACHED_PROCESS"] * 2             # by name and by number; another 8 is not it
    (pkg / "b.py").unlink()
    new, stale = scan_tree(tmp_path, {"fieldkit/a.py:f:subprocess.run": "r", "fieldkit/a.py:f:subprocess.Popen": "r",
                                      "fieldkit/a.py:f:os.system": "r", "fieldkit/gone.py:g:os.system": "r"},
                           languages=("python",))
    assert not new and stale == ["fieldkit/gone.py:g:os.system"]


def test_allow_entry_without_reason_is_ignored(tmp_path):
    f = tmp_path / "allow.yaml"
    f.write_text("allow:\n  'a.py:f:os.system': ''\n  'b.py:f:os.system': because\n", encoding="utf-8")
    assert list(load_allow(f)) == ["b.py:f:os.system"]


def test_rust_gate_catches_raw_command_and_accepts_helper(tmp_path):
    src_dir = tmp_path / "rust" / "demo" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "proc.rs").write_text(
        "const DETACHED_PROCESS: u32 = 0x0000_0008;\n"
        "const CREATE_NO_WINDOW: u32 = 0x0800_0000;\n"
        "pub fn command(p: &str) -> std::process::Command {\n"
        "    let mut c = std::process::Command::new(p);\n"
        "    #[cfg(windows)]\n"
        "    c.creation_flags(DETACHED_PROCESS);\n"
        "    c\n"
        "}\n",
        encoding="utf-8",
    )
    (src_dir / "bad.rs").write_text(
        "use std::process::Command;\n"
        "fn run_git() {\n"
        "    // Command::new(\"ignored\") in comment\n"
        "    let _ = Command::new(\"git\").output();\n"
        "}\n"
        "fn fake_helper(p: &str) -> Command { Command::new(p) }\n"
        "#[cfg(test)]\n"
        "mod tests {\n"
        "    #[test] fn ok_in_test() { let _ = super::Command::new(\"git\"); }\n"
        "}\n",
        encoding="utf-8",
    )
    new, stale = scan_tree(tmp_path, {"rust/demo/src/gone.rs:x:Command::new": "old"}, languages=("rust",))
    assert [n.split(" ")[0] for n in new] == [
        "rust/demo/src/bad.rs:run_git:Command::new",
        "rust/demo/src/bad.rs:fake_helper:Command::new",
    ]
    assert stale == ["rust/demo/src/gone.rs:x:Command::new"]


def test_go_gate_catches_bare_exec_and_accepts_sysproc_helper(tmp_path):
    (tmp_path / "win.go").write_text(
        "package demo\n"
        "import (\"context\"; \"os/exec\"; \"syscall\")\n"
        "func hideConsole(cmd *exec.Cmd) { cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true} }\n"
        "func goodDirect() {\n"
        "    cmd := exec.Command(\"git\", \"status\")\n"
        "    cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}\n"
        "}\n"
        "func goodHelper(ctx context.Context) {\n"
        "    cmd := exec.CommandContext(ctx, \"git\", \"status\")\n"
        "    hideConsole(cmd)\n"
        "}\n"
        "func mixed() {\n"
        "    cmd := exec.Command(\"git\", \"status\")\n"
        "    hideConsole(cmd)\n"
        "    _ = exec.Command(\"taskkill\", \"/F\").Run()\n"
        "}\n",
        encoding="utf-8",
    )
    (tmp_path / "posix_unix.go").write_text(
        "//go:build !windows\npackage demo\nimport \"os/exec\"\nfunc unixOnly() { _ = exec.Command(\"ls\").Run() }\n",
        encoding="utf-8",
    )
    (tmp_path / "win_test.go").write_text(
        "package demo\nimport \"os/exec\"\nfunc TestX() { _ = exec.Command(\"git\").Run() }\n",
        encoding="utf-8",
    )
    new, _ = scan_tree(tmp_path, {}, languages=("go",))
    assert [n.split(" ")[0] for n in new] == ["win.go:mixed:exec.Command"]


def test_an_elided_lifetime_hides_nothing():
    """`'_` was read as the start of a character literal: the scan was blind for hundreds of lines after it."""
    src = "impl Write for W<'_, T> {}\nfn later() { let c = '_'; Command::new(\"x\"); }\n"
    assert "Command::new(" in no_console._strip_comments_and_strings(src, rust=True)


def test_proc_flags(monkeypatch):
    monkeypatch.setattr(proc.sys, "platform", "win32")
    shells = ("cmd.exe", ["powershell", "-c", "x"], ["git", "status"], "tool.cmd")
    monkeypatch.setattr(proc, "_shared_console", lambda: True)
    for args in shells:                                     # a console to inherit: no flag, never detached
        kw = proc._prepare({"capture_output": True}, (args,))
        assert "creationflags" not in kw and kw["stdin"] == proc.subprocess.DEVNULL, args
    monkeypatch.setattr(proc, "_shared_console", lambda: False)
    for args in shells:                                     # none to inherit: hidden, never detached
        assert proc._prepare({"capture_output": True}, (args,))["creationflags"] == proc.CREATE_NO_WINDOW, args
        assert proc._prepare({}, (args,))["creationflags"] == proc.CREATE_NO_WINDOW, args
    for asked in (proc.CREATE_NEW_CONSOLE, proc.DETACHED_PROCESS):
        assert proc._prepare({"capture_output": True, "creationflags": asked})["creationflags"] == asked


GRANDCHILD = """
import ctypes
k, u = ctypes.windll.kernel32, ctypes.windll.user32
ids = (ctypes.c_uint32 * 64)()
n = k.GetConsoleProcessList(ids, 64)
window = k.GetConsoleWindow()
print(k.GetConsoleCP() != 0, bool(window and u.IsWindowVisible(window)), ",".join(str(i) for i in ids[:n]))
"""

# a process with no console starts launchers, and each launcher starts a console child with default flags
TOP = """
import ctypes, subprocess, sys
sys.path.insert(0, sys.argv[1])
from fieldkit import proc
launch = "import subprocess, sys; print(subprocess.run([sys.executable, '-c', sys.argv[1]], capture_output=True, text=True).stdout)"
for _ in range(5):
    r = proc.run([sys.executable, "-c", launch, sys.argv[2]], capture_output=True, text=True, timeout=60)
    print(ctypes.windll.kernel32.GetConsoleCP() != 0, proc._holder.pid, r.stdout.strip())
"""


@pytest.mark.skipif(sys.platform != "win32", reason="Windows consoles")
def test_a_grandchild_shares_one_hidden_console():
    """Fails on the code before 2026-12-07: the launcher had no console, so its child got one of its own."""
    root = str(Path(__file__).resolve().parents[1])
    r = subprocess.run([sys.executable, "-c", TOP, root, GRANDCHILD], capture_output=True, text=True, timeout=300,
                       creationflags=proc.DETACHED_PROCESS, stdin=subprocess.DEVNULL)
    lines = r.stdout.split("\n")
    rows = [line.split() for line in lines if line.strip()]
    assert r.returncode == 0 and len(rows) == 5, (r.returncode, r.stdout, r.stderr)
    for has, holder, grand_has, visible, ids in rows:
        assert (has, grand_has, visible) == ("True", "True", "False"), rows
        assert holder in ids.split(","), "the grandchild is not on the one shared console"
    assert len({row[1] for row in rows}) == 1


@pytest.mark.skipif(sys.platform != "win32", reason="Windows consoles")
def test_a_background_program_and_its_children_share_one_hidden_console():
    """With DETACHED_PROCESS the launcher has no console, and its child opens a window (2026-12-08)."""
    launch = "import subprocess, sys; print(subprocess.run([sys.executable, '-c', sys.argv[1]], stdout=-1, text=True).stdout)"
    p = proc.Popen([sys.executable, "-c", "import os; print(os.getpid());" + launch, GRANDCHILD], stdin=subprocess.DEVNULL,
                   stdout=subprocess.PIPE, text=True, creationflags=proc.BACKGROUND)
    me, has, visible, ids = p.communicate(timeout=120)[0].split()
    assert (has, visible) == ("True", "False") and me in ids.split(",")


CONTAINED = """
import subprocess, sys
sys.path.insert(0, sys.argv[1])
from fieldkit import proc
from fieldkit.core import contain
box = contain.Container()
p = box.popen([sys.executable, "-c", sys.argv[2]], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True)
said = p.communicate(timeout=60)[0]
box.close()
print(proc._holder.pid if proc._holder else 0, said.strip())
"""


@pytest.mark.skipif(sys.platform != "win32", reason="Windows consoles")
def test_a_contained_step_of_a_background_job_opens_no_window():
    """Fails on the code before 2026-12-24: the step got a console of its own, a window over the person's typing."""
    r = subprocess.run([sys.executable, "-c", CONTAINED, str(ROOT), GRANDCHILD], capture_output=True, text=True,
                       timeout=120, creationflags=proc.DETACHED_PROCESS, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr
    holder, has, visible, ids = r.stdout.split()
    assert (has, visible) == ("True", "False") and holder in ids.split(","), r.stdout


def test_flags_for_a_raw_start(monkeypatch):
    monkeypatch.setattr(proc, "_shared_console", lambda: True)
    assert proc.windowless_flags(4) == 4                                  # a console to inherit: nothing added
    monkeypatch.setattr(proc, "_shared_console", lambda: False)
    assert proc.windowless_flags(4) == 4 | proc.CREATE_NO_WINDOW          # none: hidden, and the caller's flag stays
    for asked in (proc.CREATE_NEW_CONSOLE, proc.DETACHED_PROCESS):
        assert proc.windowless_flags(asked) == asked


def test_proc_runs_a_child():
    r = proc.run([sys.executable, "-c", "print(7)"], capture_output=True, text=True)
    assert r.stdout.strip() == "7"
    assert proc.check_output([sys.executable, "-c", "print(8)"]).strip() == b"8"


def test_consoles_owners():
    from fieldkit.hog import consoles
    rows = [{"pid": 1, "name": "python.exe", "ppid": 0, "cmd": "python -m fieldkit.autopilot.room --hook"},
            {"pid": 2, "name": "conhost.exe", "ppid": 1, "cmd": ""},
            {"pid": 3, "name": "claude.exe", "ppid": 0, "cmd": r"claude C:\Scripts\Fieldkit\x"},
            {"pid": 4, "name": "conhost.exe", "ppid": 3, "cmd": ""},
            {"pid": 5, "name": "conhost.exe", "ppid": 99, "cmd": ""}]
    groups, mine = consoles.owners(rows)
    assert mine == [2] and groups == {"python.exe": [2], "claude.exe": [4], "dead parent": [5]}


def test_terminal_floods():
    from fieldkit.hog import consoles
    rows = [{"pid": 10, "name": "WindowsTerminal.exe", "ppid": 1, "created": 0},       # 802 dead windows
            {"pid": 11, "name": "WindowsTerminal.exe", "ppid": 1, "created": 0},       # the owner's 3 tabs
            {"pid": 12, "name": "WindowsTerminal.exe", "ppid": 1, "created": 0},       # 30 windows, a live shell
            {"pid": 13, "name": "pwsh.exe", "ppid": 12, "created": 0},
            {"pid": 14, "name": "WindowsTerminal.exe", "ppid": 1, "created": 990},     # flood, but brand new
            {"pid": 15, "name": "explorer.exe", "ppid": 1, "created": 0}]
    wins = {10: 802, 11: 3, 12: 30, 14: 40, 15: 99}
    assert consoles.terminal_windows(rows, wins) == {10: 802, 11: 3, 12: 30, 14: 40}
    assert consoles.floods(rows, wins, now=1000) == [10]
    res = {"fieldkit_owned": [], "terminal_windows": 875}
    assert consoles.failures(res) == ["875 terminal windows open (limit 19)"]
    assert consoles.failures(dict(res, terminal_windows=3)) == []
