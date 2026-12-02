"""No fieldkit code (Python, Rust, or Go) starts a child process except through the repo's no-console helper.

On Windows a console program started by a console-less parent (a hook, a watcher) gets its own conhost.exe; 60,000
piled up. fieldkit.proc / Rust proc helpers / Go SysProcAttr add DETACHED_PROCESS (or CREATE_NO_WINDOW for shells/shims)
when streams are redirected. A raw process start outside them fails here unless fieldkit/proc_allow.yaml lists it
with a reason."""
import subprocess
import sys
from pathlib import Path

from fieldkit import no_console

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


def test_proc_flags(monkeypatch):
    from fieldkit import proc
    monkeypatch.setattr(proc.sys, "platform", "win32")
    assert proc._prepare({"capture_output": True})["creationflags"] & proc.DETACHED_PROCESS
    assert proc._prepare({"capture_output": True})["stdin"] is subprocess.DEVNULL
    assert proc._prepare({"stdout": 1, "stderr": 2, "stdin": 3})["stdin"] == 3
    inherit = {"check": True}
    assert proc._prepare(inherit) is inherit                       # streaming keeps its console
    assert proc._prepare({"capture_output": True, "creationflags": proc.CREATE_NEW_CONSOLE}).get("creationflags") \
        == proc.CREATE_NEW_CONSOLE                                  # asked for its own console: untouched
    for shell in (["powershell", "-c", "x"], ["C:/Windows/System32/cmd.exe", "/c", "x"], ["C:\\t\\run.bat"], "x.ps1"):
        f = proc._prepare({"capture_output": True}, (shell,))["creationflags"]
        assert f == proc.CREATE_NO_WINDOW, shell                    # a shell needs a console of its own, hidden
    assert proc._prepare({"capture_output": True, "shell": True}, ("dir",))["creationflags"] == proc.CREATE_NO_WINDOW
    assert proc._prepare({"capture_output": True}, (["git", "status"],))["creationflags"] == proc.DETACHED_PROCESS
    monkeypatch.setattr(proc.sys, "platform", "linux")
    kw = {"capture_output": True}
    assert proc._prepare(kw) is kw


def test_proc_runs_a_child():
    from fieldkit import proc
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


def test_scoop_shim_gets_a_hidden_console(tmp_path, monkeypatch):
    """`gh` is a scoop shim that starts the real gh with default flags: with no console of its own that is a flashing
    Windows Terminal window per call (owner 2026-11-23, ship ci-wait). A shim must get CREATE_NO_WINDOW."""
    import sys
    from fieldkit import proc
    if sys.platform != "win32":
        return
    (tmp_path / "tool.exe").write_bytes(b"")
    (tmp_path / "tool.shim").write_text("path = x", encoding="utf-8")
    (tmp_path / "plain.exe").write_bytes(b"")
    monkeypatch.setenv("PATH", str(tmp_path))
    assert proc._needs_console((["tool"],), {})
    assert not proc._needs_console((["plain"],), {})
